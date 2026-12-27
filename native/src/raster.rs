use pyo3::prelude::*;

use crate::hash::Map;
use crate::shape::py_round;

const SHIFT: f64 = 1.5;
const HALF: [(i64, i64); 4] = [(1, 0), (0, 1), (1, 1), (-1, 1)];
const FOUR: [(i64, i64); 4] = [(-1, 0), (1, 0), (0, -1), (0, 1)];
const AREA: i64 = 1 << 20;
const NONE: u32 = u32::MAX;

type Cell = (i64, i64);

#[pyclass(module = "ttyengine._native", frozen)]
pub struct RotateSource {
    cells: Vec<(Cell, char, u32)>,
    at: Map<Cell, usize>,
    styles: Vec<(String, bool)>,
    glyphs: Vec<Cell>,
    mixed: bool,
    backed: bool,
    reset: String,
}

#[pymethods]
impl RotateSource {
    #[new]
    fn new(cells: Vec<(i64, i64, char, u32)>, styles: Vec<(String, bool)>, reset: String) -> PyResult<Self> {
        if cells.iter().any(|c| c.3 as usize >= styles.len()) {
            return Err(pyo3::exceptions::PyValueError::new_err("unknown style"));
        }
        let mut at = Map::default();
        let mut glyphs = Vec::new();
        let mut first = None;
        let mut mixed = false;
        let mut backed = false;
        let mut found = Vec::with_capacity(cells.len());
        for (ci, ri, ch, style) in cells {
            at.insert((ci, ri), found.len());
            found.push(((ci, ri), ch, style));
            if ch != ' ' {
                glyphs.push((ci, ri));
                if *first.get_or_insert(style) != style {
                    mixed = true;
                }
            } else if styles[style as usize].1 {
                backed = true;
            }
        }
        Ok(RotateSource { cells: found, at, styles, glyphs, mixed, backed, reset })
    }
}

#[derive(Clone, Copy)]
struct Turn {
    ma: f64,
    mb: f64,
    mc: f64,
    md: f64,
    ja: f64,
    jb: f64,
    jc: f64,
    jd: f64,
    aspect: f64,
    ident: bool,
}

impl Turn {
    fn back(&self, cell: Cell, cx: f64, cy: f64) -> Cell {
        let rx = (cell.0 as f64 - cx) * self.aspect;
        let ry = cell.1 as f64 - cy;
        (
            ((rx * self.ja + ry * self.jb) / self.aspect + cx + 0.5 + 1e-7).floor() as i64,
            (rx * self.jc + ry * self.jd + cy + 0.5 + 1e-7).floor() as i64,
        )
    }
}

pub fn round6(x: f64) -> f64 {
    let scaled = x * 1e6;
    if x.abs() < 1e6 {
        let base = scaled.floor();
        let part = scaled - base;
        if (part - 0.5).abs() > 1e-3 {
            return if part > 0.5 { (base + 1.0) / 1e6 } else { base / 1e6 };
        }
        let eighth = x * 128.0;
        if eighth.fract() == 0.0 && (eighth % 2.0).abs() == 1.0 {
            return py_round(scaled) / 1e6;
        }
    }
    format!("{:.6}", x).parse().unwrap_or(x)
}

#[derive(Default)]
struct Placed {
    cells: Vec<(Cell, Cell)>,
    at: Map<Cell, usize>,
}

impl Placed {
    fn has(&self, cell: Cell) -> bool {
        self.at.contains_key(&cell)
    }

    fn put(&mut self, cell: Cell, src: Cell) {
        match self.at.get(&cell) {
            Some(&i) => self.cells[i].1 = src,
            None => {
                self.at.insert(cell, self.cells.len());
                self.cells.push((cell, src));
            }
        }
    }
}

struct Layout {
    cx: f64,
    cy: f64,
    placed: Placed,
    extra: Placed,
    min_x: i64,
    max_x: i64,
    min_y: i64,
    max_y: i64,
}

fn layout(source: &RotateSource, turn: &Turn) -> Option<Layout> {
    let glyphs = &source.glyphs;
    if glyphs.is_empty() {
        return None;
    }
    let aspect = turn.aspect;
    let count = glyphs.len() as f64;
    let cx = glyphs.iter().map(|p| p.0).sum::<i64>() as f64 / count;
    let cy = glyphs.iter().map(|p| p.1).sum::<i64>() as f64 / count;
    let mut placed = Placed::default();
    let mut extra = Placed::default();
    if turn.ident {
        for &p in glyphs {
            placed.put(p, p);
        }
        return Some(Layout {
            cx,
            cy,
            min_x: source.cells.iter().map(|c| (c.0).0).min()?,
            max_x: source.cells.iter().map(|c| (c.0).0).max()?,
            min_y: glyphs.iter().map(|p| p.1).min()?,
            max_y: glyphs.iter().map(|p| p.1).max()?,
            placed,
            extra,
        });
    }

    let mut spots: Vec<(f64, i64, i64, f64, f64, i64, i64)> = glyphs
        .iter()
        .map(|&(ci, ri)| {
            let u = (ci as f64 - cx) * aspect;
            let v = ri as f64 - cy;
            let fx = cx + (u * turn.ma + v * turn.mb) / aspect;
            let fy = cy + (u * turn.mc + v * turn.md);
            let gx = (fx + 0.5 + 1e-7).floor() as i64;
            let gy = (fy + 0.5 + 1e-7).floor() as i64;
            let wide = (fx - gx as f64) * aspect;
            let tall = fy - gy as f64;
            (((wide * wide + tall * tall) * 1e9).round() / 1e9, ri, ci, fx, fy, gx, gy)
        })
        .collect();
    spots.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)).then(a.2.cmp(&b.2)));

    let mut loose = Vec::new();
    for (index, spot) in spots.iter().enumerate() {
        let cell = (spot.5, spot.6);
        if placed.has(cell) {
            loose.push(index);
        } else {
            placed.put(cell, (spot.2, spot.1));
        }
    }
    let limit = SHIFT * SHIFT + 1e-9;
    for index in loose {
        let (_, ri, ci, fx, fy, gx, gy) = spots[index];
        let mut reach_x = 2i64;
        let mut reach_y = 1i64;
        let mut best: Option<(f64, i64, i64)> = None;
        while best.is_none() && reach_y <= 2 {
            for ny in gy - reach_y..=gy + reach_y {
                for nx in gx - reach_x..=gx + reach_x {
                    if placed.has((nx, ny)) || extra.has((nx, ny)) {
                        continue;
                    }
                    let wide = (nx as f64 - fx) * aspect;
                    let tall = ny as f64 - fy;
                    let base = wide * wide + tall * tall - 0.02 * (nx as f64 - fx) * aspect;
                    if let Some(found) = best {
                        if round6(base) > found.0 {
                            continue;
                        }
                    }
                    let hit = source.at.contains_key(&turn.back((nx, ny), cx, cy));
                    let cost = base + if hit { 0.0 } else { 1.0 };
                    let key = (round6(cost), ny, -nx);
                    let better = match best {
                        None => true,
                        Some(found) => key.0 < found.0 || (key.0 == found.0 && (key.1, key.2) < (found.1, found.2)),
                    };
                    if better {
                        best = Some(key);
                    }
                }
            }
            reach_x *= 2;
            reach_y *= 2;
        }
        let best = match best {
            Some(best) => best,
            None => continue,
        };
        let px = -best.2;
        let py = best.1;
        let wide = (px as f64 - fx) * aspect;
        let tall = py as f64 - fy;
        if wide * wide + tall * tall > limit {
            let rx = (px as f64 - cx) * aspect;
            let ry = py as f64 - cy;
            let sx = (rx * turn.ja + ry * turn.jb) / aspect + cx;
            let sy = rx * turn.jc + ry * turn.jd + cy;
            let mx = (sx + 0.5 + 1e-7).floor() as i64;
            let my = (sy + 0.5 + 1e-7).floor() as i64;
            let mut nearest: Option<(f64, i64, i64)> = None;
            for oy in -1..=1 {
                for ox in -1..=1 {
                    let at = (mx + ox, my + oy);
                    match source.at.get(&at) {
                        Some(&i) if source.cells[i].1 != ' ' => {}
                        _ => continue,
                    }
                    let wide = (at.0 as f64 - sx) * aspect;
                    let tall = at.1 as f64 - sy;
                    let gap = wide * wide + tall * tall;
                    let closer = match nearest {
                        None => true,
                        Some(n) => gap < n.0 || (gap == n.0 && (at.0, at.1) < (n.1, n.2)),
                    };
                    if gap <= limit && closer {
                        nearest = Some((gap, at.0, at.1));
                    }
                }
            }
            if let Some(n) = nearest {
                extra.put((px, py), (n.1, n.2));
            }
            continue;
        }
        placed.put((px, py), (ci, ri));
    }

    let wanted: Map<Cell, Cell> = placed.cells.iter().map(|&(cell, src)| (src, cell)).collect();
    for &(_, key) in &placed.cells {
        let a = wanted[&key];
        for &(dx, dy) in &HALF {
            let b = match wanted.get(&(key.0 + dx, key.1 + dy)) {
                Some(&b) => b,
                None => continue,
            };
            let ex = b.0 - a.0;
            let ey = b.1 - a.1;
            if (-1..=1).contains(&ex) && (-1..=1).contains(&ey) {
                continue;
            }
            let steps = ex.abs().max(ey.abs());
            for k in 1..steps {
                let f = k as f64 / steps as f64;
                let cell = (
                    (a.0 as f64 + ex as f64 * f + 0.5 + 1e-7).floor() as i64,
                    (a.1 as f64 + ey as f64 * f + 0.5 + 1e-7).floor() as i64,
                );
                if !placed.has(cell) && !extra.has(cell) {
                    extra.put(cell, if f < 0.5 { key } else { (key.0 + dx, key.1 + dy) });
                }
            }
        }
    }

    let mut order: Map<Cell, usize> = Map::default();
    for &(cell, _) in placed.cells.iter().chain(extra.cells.iter()) {
        let next = order.len();
        order.entry(cell).or_insert(next);
    }
    let mut holes: Vec<((usize, usize), i64, i64)> = Vec::new();
    for &(cell, _) in placed.cells.iter().chain(extra.cells.iter()) {
        let (x, y) = (cell.0 + 1, cell.1);
        if order.contains_key(&(x, y)) || !FOUR.iter().all(|&(dx, dy)| order.contains_key(&(x - dx, y - dy))) {
            continue;
        }
        let mut first = (usize::MAX, usize::MAX);
        for (k, &(dx, dy)) in FOUR.iter().enumerate() {
            first = first.min((order[&(x - dx, y - dy)], k));
        }
        holes.push((first, x, y));
    }
    holes.sort_unstable();
    for (_, nx, ny) in holes {
        let src = turn.back((nx, ny), cx, cy);
        if let Some(&i) = source.at.get(&src) {
            if source.cells[i].1 != ' ' {
                extra.put((nx, ny), src);
            }
        }
    }

    let mut min_x = placed.cells.iter().map(|c| (c.0).0).min()?;
    let mut max_x = placed.cells.iter().map(|c| (c.0).0).max()?;
    let mut min_y = placed.cells.iter().map(|c| (c.0).1).min()?;
    let mut max_y = placed.cells.iter().map(|c| (c.0).1).max()?;
    for &(cell, _) in &extra.cells {
        min_x = min_x.min(cell.0);
        max_x = max_x.max(cell.0);
        min_y = min_y.min(cell.1);
        max_y = max_y.max(cell.1);
    }
    for &((ci, ri), ch, _) in &source.cells {
        if ch != ' ' {
            continue;
        }
        let gx = (cx + (((ci as f64 - cx) * aspect) * turn.ma + (ri as f64 - cy) * turn.mb) / aspect + 0.5 + 1e-7).floor() as i64;
        min_x = min_x.min(gx);
        max_x = max_x.max(gx);
    }
    Some(Layout { cx, cy, placed, extra, min_x, max_x, min_y, max_y })
}

fn render(source: &RotateSource, lay: &Layout, turn: &Turn) -> Option<String> {
    let width = lay.max_x - lay.min_x + 1;
    let height = lay.max_y - lay.min_y + 1;
    if width <= 0 || height <= 0 {
        return Some(String::new());
    }
    if width.checked_mul(height)? > AREA {
        return None;
    }
    let mut grid = vec![NONE; (width * height) as usize];
    let slot = |cell: Cell| ((cell.1 - lay.min_y) * width + cell.0 - lay.min_x) as usize;
    let resample = !turn.ident && source.mixed;
    for &(cell, src) in lay.placed.cells.iter().chain(lay.extra.cells.iter()) {
        let mut chosen = *source.at.get(&src)?;
        if resample {
            if let Some(&near) = source.at.get(&turn.back(cell, lay.cx, lay.cy)) {
                if source.cells[near].1 == source.cells[chosen].1 {
                    chosen = near;
                }
            }
        }
        grid[slot(cell)] = chosen as u32;
    }
    if source.backed {
        for ny in lay.min_y..=lay.max_y {
            for nx in lay.min_x..=lay.max_x {
                if grid[slot((nx, ny))] != NONE {
                    continue;
                }
                if let Some(&i) = source.at.get(&turn.back((nx, ny), lay.cx, lay.cy)) {
                    let (_, ch, style) = source.cells[i];
                    if ch == ' ' && source.styles[style as usize].1 {
                        grid[slot((nx, ny))] = i as u32;
                    }
                }
            }
        }
    }
    let mut out = String::with_capacity((width * height + height) as usize);
    for (number, row) in grid.chunks(width as usize).enumerate() {
        if number > 0 {
            out.push('\n');
        }
        let mut previous = "";
        for &held in row {
            if held == NONE {
                if !previous.is_empty() {
                    out.push_str(&source.reset);
                    previous = "";
                }
                out.push(' ');
                continue;
            }
            let (_, ch, style) = source.cells[held as usize];
            let style = source.styles[style as usize].0.as_str();
            if style != previous {
                if !previous.is_empty() {
                    out.push_str(&source.reset);
                }
                out.push_str(style);
                previous = style;
            }
            out.push(ch);
        }
        if !previous.is_empty() {
            out.push_str(&source.reset);
        }
    }
    Some(out)
}

const DETACH: usize = 512;

#[pyfunction]
#[allow(clippy::type_complexity)]
pub fn rotate_rows(
    plain: &Bound<'_, RotateSource>,
    shown: &Bound<'_, RotateSource>,
    matrix: (f64, f64, f64, f64, f64, f64, f64, f64),
    aspect: f64,
    ident: bool,
) -> Option<(String, String, f64, f64, i64, i64)> {
    let (ma, mb, mc, md, ja, jb, jc, jd) = matrix;
    let turn = Turn { ma, mb, mc, md, ja, jb, jc, jd, aspect, ident };
    let py = plain.py();
    let plain = plain.get();
    let shown = shown.get();
    if plain.cells.len() < DETACH {
        turned(plain, shown, &turn)
    } else {
        py.allow_threads(|| turned(plain, shown, &turn))
    }
}

#[allow(clippy::type_complexity)]
fn turned(plain: &RotateSource, shown: &RotateSource, turn: &Turn) -> Option<(String, String, f64, f64, i64, i64)> {
    let base = layout(plain, turn)?;
    let text = render(plain, &base, turn)?;
    let seen = if shown.glyphs == plain.glyphs {
        render(shown, &base, turn)?
    } else {
        match layout(shown, turn) {
            Some(other) => render(shown, &other, turn)?,
            None => String::new(),
        }
    };
    Some((seen, text, base.cx, base.cy, base.min_x, base.min_y))
}

#[pyfunction]
pub fn round_places(x: f64) -> f64 {
    round6(x)
}
