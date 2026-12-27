use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyTuple};

use crate::hash::Map;

const JX: f64 = 1.3e-7;
const JY: f64 = -1.7e-7;
const TIE: f64 = 1e-9;
const DETACH: usize = 4096;

type V3 = [f64; 3];

struct Face {
    o: V3,
    es: V3,
    et: V3,
    gram: Option<[f64; 6]>,
    w: usize,
    h: usize,
    tex: Vec<i32>,
    plate: bool,
}

struct Lens {
    cx: f64,
    cy: f64,
    a: f64,
    zoom: f64,
    f: f64,
    near: f64,
    far: f64,
}

impl Lens {
    fn project(&self, p: V3) -> (f64, f64) {
        let k = if self.f != 0.0 { self.zoom * self.f / (self.f - p[2]) } else { self.zoom };
        (self.cx + p[0] * k / self.a, self.cy - p[1] * k)
    }

    fn behind(&self, z: f64) -> bool {
        self.f != 0.0 && self.f - z <= self.near
    }
}

fn distance(gram: &Option<[f64; 6]>, s: f64, t: f64) -> f64 {
    match gram {
        Some(g) => (g[0] + 2.0 * s * g[1] + 2.0 * t * g[2] + s * s * g[3] + t * t * g[4] + 2.0 * s * t * g[5]).max(0.0).sqrt(),
        None => 0.0,
    }
}

fn at(o: V3, es: V3, et: V3, s: f64, t: f64) -> V3 {
    [o[0] + s * es[0] + t * et[0], o[1] + s * es[1] + t * et[1], o[2] + s * es[2] + t * et[2]]
}

struct Buffer {
    x0: i64,
    y0: i64,
    width: i64,
    height: i64,
    z: Vec<f64>,
    index: Vec<i32>,
    dist: Vec<f64>,
}

impl Buffer {
    fn new(view: (i64, i64, i64, i64)) -> Buffer {
        let width = (view.2 - view.0).max(0);
        let height = (view.3 - view.1).max(0);
        let size = (width * height) as usize;
        Buffer { x0: view.0, y0: view.1, width, height, z: vec![0.0; size], index: vec![-1; size], dist: vec![0.0; size] }
    }

    fn put(&mut self, col: i64, row: i64, z: f64, index: i32, dist: f64) {
        let i = ((row - self.y0) * self.width + col - self.x0) as usize;
        if self.index[i] < 0 || z >= self.z[i] - TIE {
            self.z[i] = z;
            self.index[i] = index;
            self.dist[i] = dist;
        }
    }
}

fn stamp(lens: &Lens, face: &Face, buf: &Buffer, pending: &mut Map<(i64, i64), (f64, i32, f64)>, ns: usize, nt: usize) {
    for j in 0..face.h * nt {
        for i in 0..face.w * ns {
            let index = face.tex[j / nt * face.w + i / ns];
            if index < 0 {
                continue;
            }
            let (s, t) = ((i as f64 + 0.5) / ns as f64, (j as f64 + 0.5) / nt as f64);
            let p = at(face.o, face.es, face.et, s, t);
            if lens.behind(p[2]) {
                continue;
            }
            let (px, py) = lens.project(p);
            let (col, row) = (px.floor() as i64, py.floor() as i64);
            if col < buf.x0 || col >= buf.x0 + buf.width || row < buf.y0 || row >= buf.y0 + buf.height {
                continue;
            }
            let dist = distance(&face.gram, s, t);
            if lens.far != 0.0 && dist > lens.far {
                continue;
            }
            let held = pending.entry((row, col)).or_insert((p[2], index, dist));
            if p[2] >= held.0 {
                *held = (p[2], index, dist);
            }
        }
    }
}

fn clip(corners: &[V3], limit: f64) -> Vec<V3> {
    let mut out = Vec::with_capacity(6);
    for i in 0..corners.len() {
        let a = corners[i];
        let b = corners[(i + 1) % corners.len()];
        let ina = a[2] < limit;
        if ina {
            out.push(a);
        }
        if ina != (b[2] < limit) {
            let k = (limit - a[2]) / (b[2] - a[2]);
            out.push([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, limit]);
        }
    }
    out
}

fn draw(lens: &Lens, face: &Face, buf: &mut Buffer) {
    let (o, es, et) = (face.o, face.es, face.et);
    let (w, h) = (face.w as f64, face.h as f64);
    let mut corners = vec![o, at(o, es, et, w, 0.0), at(o, es, et, w, h), at(o, es, et, 0.0, h)];
    if lens.f != 0.0 {
        corners = clip(&corners, lens.f - lens.near);
    }
    if corners.is_empty() {
        return;
    }
    let (mut min_x, mut max_x, mut min_y, mut max_y) = (f64::INFINITY, f64::NEG_INFINITY, f64::INFINITY, f64::NEG_INFINITY);
    for p in &corners {
        let (x, y) = lens.project(*p);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_y = min_y.min(y);
        max_y = max_y.max(y);
    }
    let lo_c = buf.x0.max((min_x - 0.5).floor() as i64);
    let hi_c = (buf.x0 + buf.width).min(((max_x - 0.499).floor() as i64).saturating_add(1));
    let lo_r = buf.y0.max((min_y - 0.5).floor() as i64);
    let hi_r = (buf.y0 + buf.height).min(((max_y - 0.499).floor() as i64).saturating_add(1));
    let f = lens.f;
    for row in lo_r..hi_r {
        let uy = (lens.cy - (row as f64 + 0.5 + JY)) / lens.zoom;
        for col in lo_c..hi_c {
            let ux = (col as f64 + 0.5 + JX - lens.cx) * lens.a / lens.zoom;
            let (a11, a12, a21, a22, b1, b2) = if f != 0.0 {
                (
                    f * es[0] + ux * es[2],
                    f * et[0] + ux * et[2],
                    f * es[1] + uy * es[2],
                    f * et[1] + uy * et[2],
                    ux * (f - o[2]) - f * o[0],
                    uy * (f - o[2]) - f * o[1],
                )
            } else {
                (es[0], et[0], es[1], et[1], ux - o[0], uy - o[1])
            };
            let det = a11 * a22 - a12 * a21;
            if det > -1e-12 && det < 1e-12 {
                continue;
            }
            let s = (b1 * a22 - a12 * b2) / det;
            if !(s >= 0.0 && s < w) {
                continue;
            }
            let t = (a11 * b2 - b1 * a21) / det;
            if !(t >= 0.0 && t < h) {
                continue;
            }
            let index = face.tex[t as usize * face.w + s as usize];
            if index < 0 {
                continue;
            }
            let z = o[2] + s * es[2] + t * et[2];
            if lens.behind(z) {
                continue;
            }
            let dist = distance(&face.gram, s, t);
            if lens.far != 0.0 && dist > lens.far {
                continue;
            }
            buf.put(col, row, z, index, dist);
        }
    }
}

fn samples(a: (f64, f64), b: (f64, f64)) -> usize {
    ((b.0 - a.0).abs().max((b.1 - a.1).abs()) - 1e-6).ceil().max(1.0).min(4.0) as usize
}

fn minified(lens: &Lens, face: &Face) -> Option<(usize, usize)> {
    let mid = at(face.o, face.es, face.et, face.w as f64 / 2.0, face.h as f64 / 2.0);
    let du = [mid[0] + face.es[0], mid[1] + face.es[1], mid[2] + face.es[2]];
    let dv = [mid[0] + face.et[0], mid[1] + face.et[1], mid[2] + face.et[2]];
    if lens.behind(mid[2]) || lens.behind(du[2]) || lens.behind(dv[2]) {
        return None;
    }
    let m = lens.project(mid);
    let u = lens.project(du);
    let v = lens.project(dv);
    if ((u.0 - m.0) * (v.1 - m.1) - (u.1 - m.1) * (v.0 - m.0)).abs() < 1.0 - 1e-6 {
        Some((samples(m, u), samples(m, v)))
    } else {
        None
    }
}

fn read(item: &Bound<'_, PyAny>) -> PyResult<Face> {
    let t = item.downcast::<PyTuple>()?;
    let o: V3 = t.get_item(0)?.extract::<(f64, f64, f64)>().map(|v| [v.0, v.1, v.2])?;
    let es: V3 = t.get_item(1)?.extract::<(f64, f64, f64)>().map(|v| [v.0, v.1, v.2])?;
    let et: V3 = t.get_item(2)?.extract::<(f64, f64, f64)>().map(|v| [v.0, v.1, v.2])?;
    let gram = t.get_item(3)?;
    let gram = if gram.is_none() {
        None
    } else {
        let g = gram.extract::<(f64, f64, f64, f64, f64, f64)>()?;
        Some([g.0, g.1, g.2, g.3, g.4, g.5])
    };
    let w: usize = t.get_item(4)?.extract()?;
    let h: usize = t.get_item(5)?.extract()?;
    let raw = t.get_item(7)?;
    let raw = raw.downcast::<PyBytes>()?.as_bytes();
    let tex: Vec<i32> = raw.chunks_exact(4).map(|b| i32::from_ne_bytes([b[0], b[1], b[2], b[3]])).collect();
    if Some(tex.len()) != w.checked_mul(h) {
        return Err(pyo3::exceptions::PyValueError::new_err("face texture does not match its size"));
    }
    let plate: bool = t.get_item(8)?.extract()?;
    Ok(Face { o, es, et, gram, w, h, tex, plate })
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn raster_voxels(
    faces: &Bound<'_, PyList>,
    cx: f64,
    cy: f64,
    a: f64,
    zoom: f64,
    f: f64,
    near: f64,
    far: f64,
    view: (i64, i64, i64, i64),
) -> PyResult<Vec<(i64, i64, f64, i32, f64)>> {
    let lens = Lens { cx, cy, a, zoom, f, near, far };
    let py = faces.py();
    let faces: Vec<Face> = faces.iter().map(|item| read(&item)).collect::<PyResult<_>>()?;
    let texels: usize = faces.iter().map(|face| face.tex.len()).sum();
    if texels < DETACH {
        Ok(paint(&lens, &faces, view))
    } else {
        Ok(py.allow_threads(|| paint(&lens, &faces, view)))
    }
}

fn paint(lens: &Lens, faces: &[Face], view: (i64, i64, i64, i64)) -> Vec<(i64, i64, f64, i32, f64)> {
    let mut buf = Buffer::new(view);
    let mut pending: Map<(i64, i64), (f64, i32, f64)> = Map::default();
    for face in faces {
        draw(lens, face, &mut buf);
        if face.plate {
            if let Some((ns, nt)) = minified(lens, face) {
                stamp(lens, face, &buf, &mut pending, ns, nt);
            }
        }
    }
    if pending.is_empty() && buf.index.iter().all(|&i| i < 0) {
        for face in faces {
            stamp(lens, face, &buf, &mut pending, 1, 1);
        }
    }
    let mut out = Vec::new();
    for ((row, col), (z, index, dist)) in pending {
        let i = ((row - buf.y0) * buf.width + col - buf.x0) as usize;
        if buf.index[i] < 0 {
            buf.z[i] = z;
            buf.index[i] = index;
            buf.dist[i] = dist;
        }
    }
    for (i, &index) in buf.index.iter().enumerate() {
        if index >= 0 {
            let i64i = i as i64;
            out.push((buf.y0 + i64i / buf.width, buf.x0 + i64i % buf.width, buf.z[i], index, buf.dist[i]));
        }
    }
    out
}
