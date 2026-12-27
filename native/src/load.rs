use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::hash::Map;

#[pyfunction]
pub fn voxelize(py: Python<'_>, corners: Vec<f64>, steps: Vec<u32>) -> Vec<((i64, i64, i64), usize)> {
    py.allow_threads(|| {
        let mut found: Vec<((i64, i64, i64), usize)> = Vec::new();
        let mut seen: Map<(i64, i64, i64), usize> = Map::default();
        for (face, (p, &count)) in corners.chunks_exact(9).zip(steps.iter()).enumerate() {
            let total = count as f64;
            for u in 0..=count {
                for v in 0..=(count - u) {
                    let (s, t) = (u as f64 / total, v as f64 / total);
                    let at = |n: usize| (p[n] + (p[3 + n] - p[n]) * s + (p[6 + n] - p[n]) * t + 0.5).floor() as i64;
                    let key = (at(0), at(1), at(2));
                    let slot = *seen.entry(key).or_insert_with(|| {
                        found.push((key, face));
                        found.len() - 1
                    });
                    found[slot].1 = face;
                }
            }
        }
        found
    })
}

#[pyfunction]
pub fn image_sums(py: Python<'_>, pixels: &Bound<'_, PyBytes>, iw: usize, y0: usize, y1: usize, width: usize) -> Vec<(u64, u64, u64, u64)> {
    let data = pixels.as_bytes();
    py.allow_threads(|| {
        (0..width)
            .map(|cx| {
                let x0 = cx * iw / width;
                let x1 = ((cx + 1) * iw / width).max(x0 + 1);
                let mut sum = (0u64, 0u64, 0u64, 0u64);
                for y in y0..y1 {
                    for px in data[(y * iw + x0) * 4..(y * iw + x1) * 4].chunks_exact(4) {
                        let a = px[3] as u64;
                        sum.0 += px[0] as u64 * a;
                        sum.1 += px[1] as u64 * a;
                        sum.2 += px[2] as u64 * a;
                        sum.3 += a;
                    }
                }
                sum
            })
            .collect()
    })
}
