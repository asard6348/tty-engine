use std::sync::Arc;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

use crate::hash::Map;
use crate::shape::py_round;

const DISTANCES: usize = 1 << 16;

#[pyclass(module = "ttyengine._native", frozen)]
pub struct LightData {
    occ: Map<(i64, i64), u64>,
    thin: Map<(i64, i64), f64>,
    boxes: Vec<(f64, f64, f64, f64)>,
    ox: f64,
    oy: f64,
    aspect: f64,
    radius: f64,
    alpha: f64,
    falloff: f64,
    shadows: bool,
    shadowalpha: f64,
    selfshadow: bool,
    me: u64,
    cone: Option<f64>,
    angle: f64,
    focus: f64,
    length: f64,
    nx: f64,
    ny: f64,
    mix: f64,
    color: (f64, f64, f64),
}

#[pymethods]
impl LightData {
    #[new]
    #[allow(clippy::type_complexity)]
    fn new(
        occ: &Bound<'_, PyDict>,
        thin: &Bound<'_, PyDict>,
        boxes: Vec<(f64, f64, f64, f64)>,
        place: (f64, f64, f64),
        power: (f64, f64, f64),
        shadow: (bool, f64, bool, u64),
        beam: (Option<f64>, f64, f64, f64, f64, f64),
        tint: (f64, (f64, f64, f64)),
    ) -> PyResult<Self> {
        let mut cells = Map::default();
        for (key, value) in occ.iter() {
            cells.insert(key.extract::<(i64, i64)>()?, value.extract::<u64>()?);
        }
        let mut veils = Map::default();
        for (key, value) in thin.iter() {
            veils.insert(key.extract::<(i64, i64)>()?, value.extract::<f64>()?);
        }
        Ok(LightData {
            occ: cells,
            thin: veils,
            boxes,
            ox: place.0,
            oy: place.1,
            aspect: place.2,
            radius: power.0,
            alpha: power.1,
            falloff: power.2,
            shadows: shadow.0,
            shadowalpha: shadow.1,
            selfshadow: shadow.2,
            me: shadow.3,
            cone: beam.0,
            angle: beam.1,
            focus: beam.2,
            length: beam.3,
            nx: beam.4,
            ny: beam.5,
            mix: tint.0,
            color: tint.1,
        })
    }
}

impl LightData {
    fn foot(&self, dx: f64, dy: f64) -> (f64, f64) {
        if self.length == 0.0 {
            return (0.0, 0.0);
        }
        let half = self.length / 2.0;
        let mut s = dx * self.ny - dy * self.nx;
        if !(s < half) {
            s = half;
        }
        if !(s > -half) {
            s = -half;
        }
        (s * self.ny, -s * self.nx)
    }

    fn shadowed(&self, cx: f64, cy: f64, owner: u64, ox: f64, oy: f64) -> f64 {
        if self.occ.is_empty() {
            return 0.0;
        }
        let dx = cx - ox;
        let dy = cy - oy;
        let mut hit = false;
        let mut first = 1.0f64;
        let mut last = 0.0f64;
        let (sx0, sx1) = if dx < 0.0 { (cx - 1e-6, ox + 1e-6) } else { (ox - 1e-6, cx + 1e-6) };
        let (sy0, sy1) = if dy < 0.0 { (cy - 1e-6, oy + 1e-6) } else { (oy - 1e-6, cy + 1e-6) };
        for &(bx0, bx1, by0, by1) in &self.boxes {
            if bx1 + 1.0 < sx0 || bx0 > sx1 || by1 < sy0 || by0 - 1.0 > sy1 {
                continue;
            }
            let mut lo = 0.0f64;
            let mut hi = 1.0f64;
            if dx != 0.0 {
                let mut a = (bx0 - ox) / dx;
                let mut b = (bx1 + 1.0 - ox) / dx;
                if a > b {
                    std::mem::swap(&mut a, &mut b);
                }
                if a > lo {
                    lo = a;
                }
                if b < hi {
                    hi = b;
                }
            } else if ox < bx0 || ox > bx1 + 1.0 {
                continue;
            }
            if dy != 0.0 {
                let mut a = (by0 - 1.0 - oy) / dy;
                let mut b = (by1 - oy) / dy;
                if a > b {
                    std::mem::swap(&mut a, &mut b);
                }
                if a > lo {
                    lo = a;
                }
                if b < hi {
                    hi = b;
                }
            } else if oy < by0 - 1.0 || oy > by1 {
                continue;
            }
            if lo <= hi + 1e-9 {
                hit = true;
                if lo < first {
                    first = lo;
                }
                if hi > last {
                    last = hi;
                }
            }
        }
        if !hit {
            return 0.0;
        }
        let reach = (cx - ox).abs();
        let rise = (cy - oy).abs();
        let longest = if rise > reach { rise } else { reach };
        let n = ((longest * 2.0).ceil() as i64).max(1);
        let nf = n as f64;
        let mut crossed: Vec<(u64, f64)> = Vec::new();
        let from = ((first * nf) as i64 - 1).max(1);
        let to = ((last * nf) as i64 + 3).min(n);
        for i in from..to {
            let f = i as f64 / nf;
            let key = ((ox + dx * f).floor() as i64, (oy + dy * f).ceil() as i64);
            let who = match self.occ.get(&key) {
                Some(&who) => who,
                None => continue,
            };
            if who == self.me || !(self.selfshadow || who != owner) {
                continue;
            }
            let opacity = match self.thin.get(&key) {
                Some(&value) => value,
                None => return 1.0,
            };
            match crossed.iter_mut().find(|c| c.0 == who) {
                Some(c) => {
                    if opacity > c.1 {
                        c.1 = opacity;
                    }
                }
                None => {
                    if opacity > 0.0 {
                        crossed.push((who, opacity));
                    }
                }
            }
        }
        if crossed.is_empty() {
            return 0.0;
        }
        let mut clear = 1.0f64;
        for &(_, opacity) in &crossed {
            clear *= 1.0 - opacity;
        }
        1.0 - clear
    }
}

struct Parts {
    fa: Option<f64>,
    back: bool,
    ba: Option<f64>,
    fg: Option<(f64, f64, f64)>,
    fgtext: Option<String>,
    bg: Option<(f64, f64, f64)>,
    base: String,
    hasbg: bool,
    dark: [Option<Dark>; 2],
}

struct Dark {
    plain: String,
    level: f64,
    back: (f64, f64, f64),
    front: (f64, f64, f64),
    text: Py<PyString>,
}

#[pyclass(module = "ttyengine._native")]
pub struct Shader {
    styles: Map<String, usize>,
    plist: Vec<Parts>,
    cache: Map<usize, Arc<Parsed>>,
    distances: Map<(u64, u64), f64>,
    hypot: Py<PyAny>,
    parts: Py<PyAny>,
    csi: String,
}

impl Shader {
    fn parsed(&mut self, py: Python<'_>, pixels: &Bound<'_, PyDict>, owner: &Bound<'_, PyAny>) -> PyResult<Arc<Parsed>> {
        let key = pixels.as_ptr() as usize;
        if let Some(found) = self.cache.get(&key) {
            if found.len == pixels.len() {
                return Ok(found.clone());
            }
        }
        let mut cells = Vec::with_capacity(pixels.len());
        let mut strings: Vec<String> = Vec::new();
        let mut known: Map<usize, u32> = Map::default();
        let (mut x0, mut x1, mut y0, mut y1) = (i64::MAX, i64::MIN, i64::MAX, i64::MIN);
        for (k, value) in pixels.iter() {
            let (ci, ri): (i64, i64) = k.extract()?;
            x0 = x0.min(ci);
            x1 = x1.max(ci);
            y0 = y0.min(ri);
            y1 = y1.max(ri);
            let pair = value.downcast::<PyTuple>()?;
            let glyph = pair.get_item(0)?;
            let style = pair.get_item(1)?;
            let glyph_text = glyph.downcast::<PyString>()?.to_cow()?;
            let style_text = style.downcast::<PyString>()?.to_cow()?;
            let sid = self.learn(py, &style_text, owner)?;
            let mut id_of = |ptr: usize, text: &str| -> u32 {
                *known.entry(ptr).or_insert_with(|| {
                    strings.push(text.to_string());
                    (strings.len() - 1) as u32
                })
            };
            let gid = id_of(glyph.as_ptr() as usize, &glyph_text);
            let stid = id_of(style.as_ptr() as usize, &style_text);
            let blank = &*glyph_text == " ";
            cells.push(PCell { ci, ri, glyph: gid, style: stid, sid, plain: blank && !self.plist[sid].hasbg, blank });
        }
        let made = Arc::new(Parsed { _keep: pixels.clone().unbind(), len: pixels.len(), cells, strings, x0, x1, y0, y1 });
        if self.cache.len() >= 256 {
            self.cache.clear();
        }
        self.cache.insert(key, made.clone());
        Ok(made)
    }

    fn level(&mut self, py: Python<'_>, light: &LightData, dx: f64, dy: f64) -> PyResult<f64> {
        let (qx, qy) = light.foot(dx, dy);
        let dx = dx - qx;
        let dy = dy - qy;
        let far = light.radius * (1.0 + 1e-9);
        if dx.abs() > far || dy.abs() > far {
            return Ok(0.0);
        }
        let dist = self.distance(py, dx, dy)?;
        if dist >= light.radius {
            return Ok(0.0);
        }
        let mut amount = light.alpha * (1.0 - dist / light.radius).powf(light.falloff);
        if dist > 0.5 {
            if let Some(cone) = light.cone {
                let degrees = dx.atan2(dy) / (std::f64::consts::PI / 180.0);
                let mut turn = (degrees - light.angle + 180.0) % 360.0;
                if turn < 0.0 {
                    turn += 360.0;
                }
                let diff = (turn - 180.0).abs();
                let half = cone / 2.0;
                if diff >= half {
                    return Ok(0.0);
                }
                let edge = (half - diff) / (cone * 0.1);
                amount *= if edge < 1.0 { edge } else { 1.0 };
            }
            if light.focus != 0.0 {
                let ahead = (dx * light.nx + dy * light.ny) / dist;
                amount *= 1.0 - light.focus + light.focus * if ahead > 0.0 { ahead } else { 0.0 };
            }
        }
        Ok(if 0.0 > amount { 0.0 } else { amount })
    }

    fn contribution(&mut self, py: Python<'_>, light: &LightData, cx: f64, cy: f64, owner: u64) -> PyResult<f64> {
        let dx = (cx - light.ox) * light.aspect;
        let dy = cy - light.oy;
        let mut amount = self.level(py, light, dx, dy)?;
        if amount <= 0.0 {
            return Ok(0.0);
        }
        if light.shadows {
            let (mut ox, mut oy) = (light.ox, light.oy);
            if light.length != 0.0 {
                let (qx, qy) = light.foot(dx, dy);
                ox += qx / light.aspect;
                oy += qy;
            }
            let blocked = light.shadowed(cx, cy, owner, ox, oy);
            if blocked != 0.0 {
                amount *= 1.0 - light.shadowalpha * blocked;
            }
        }
        Ok(amount)
    }

    fn learn(&mut self, py: Python<'_>, style: &str, owner: &Bound<'_, PyAny>) -> PyResult<usize> {
        if let Some(&found) = self.styles.get(style) {
            return Ok(found);
        }
        type Row = (Option<f64>, bool, Option<f64>, Option<(f64, f64, f64)>, Option<String>, Option<(f64, f64, f64)>, String, bool);
        let (fa, back, ba, fg, fgtext, bg, base, hasbg): Row = self.parts.bind(py).call1((style, owner))?.extract()?;
        if self.plist.len() >= 8192 {
            self.styles.clear();
            self.plist.clear();
            self.cache.clear();
        }
        self.plist.push(Parts { fa, back, ba, fg, fgtext, bg, base, hasbg, dark: [None, None] });
        self.styles.insert(style.to_string(), self.plist.len() - 1);
        Ok(self.plist.len() - 1)
    }
}

fn blend(base: (f64, f64, f64), back: (f64, f64, f64), level: f64, tint: Option<(f64, f64, f64)>, amount: f64) -> (i64, i64, i64) {
    let channel = |b: f64, g: f64, t: Option<f64>| {
        let mut out = g + (b - g) * level;
        if let Some(t) = t {
            out += (t - out) * amount;
        }
        (py_round(out) as i64).clamp(0, 255)
    };
    (
        channel(base.0, back.0, tint.map(|t| t.0)),
        channel(base.1, back.1, tint.map(|t| t.1)),
        channel(base.2, back.2, tint.map(|t| t.2)),
    )
}

fn unbake(baked: (f64, f64, f64), reference: (f64, f64, f64), alpha: f64) -> (f64, f64, f64) {
    if alpha <= 0.0 {
        return baked;
    }
    (
        (baked.0 - reference.0 * (1.0 - alpha)) / alpha,
        (baked.1 - reference.1 * (1.0 - alpha)) / alpha,
        (baked.2 - reference.2 * (1.0 - alpha)) / alpha,
    )
}

fn rebake(reference: (f64, f64, f64), source: (i64, i64, i64), alpha: f64) -> (i64, i64, i64) {
    let channel = |r: f64, v: i64| (py_round(r * (1.0 - alpha) + v as f64 * alpha) as i64).clamp(0, 255);
    (channel(reference.0, source.0), channel(reference.1, source.1), channel(reference.2, source.2))
}

struct PCell {
    ci: i64,
    ri: i64,
    glyph: u32,
    style: u32,
    sid: usize,
    plain: bool,
    blank: bool,
}

struct Parsed {
    _keep: Py<PyDict>,
    len: usize,
    cells: Vec<PCell>,
    strings: Vec<String>,
    x0: i64,
    x1: i64,
    y0: i64,
    y1: i64,
}

struct Table {
    offset: u32,
    strings: Vec<String>,
    known: Map<usize, u32>,
}

impl Table {
    fn id(&mut self, ptr: usize, text: &str) -> u32 {
        if let Some(&id) = self.known.get(&ptr) {
            return id;
        }
        let id = self.offset + self.strings.len() as u32;
        self.strings.push(text.to_string());
        self.known.insert(ptr, id);
        id
    }

    fn push(&mut self, text: String) -> u32 {
        self.strings.push(text);
        self.offset + (self.strings.len() - 1) as u32
    }
}

fn emit_rows(grid: &[(u32, u32)], base: &[String], extra: &[String], width: usize, height: usize, reset: &str) -> String {
    let at = |id: u32| -> &str {
        let id = id as usize;
        if id < base.len() { base[id].as_str() } else { extra[id - base.len()].as_str() }
    };
    let mut out = String::new();
    for r in 0..height {
        if r > 0 {
            out.push('\n');
        }
        let mut prev: &str = "";
        for c in 0..width {
            let (ch, style) = grid[r * width + c];
            if ch != u32::MAX {
                let style = at(style);
                if style != prev {
                    if !prev.is_empty() {
                        out.push_str(reset);
                    }
                    out.push_str(style);
                    prev = style;
                }
                out.push_str(at(ch));
            } else {
                if !prev.is_empty() {
                    out.push_str(reset);
                    prev = "";
                }
                out.push(' ');
            }
        }
        if !prev.is_empty() {
            out.push_str(reset);
        }
    }
    out
}

#[pymethods]
impl Shader {
    #[new]
    fn new(hypot: Py<PyAny>, parts: Py<PyAny>, csi: String) -> Self {
        Shader { styles: Map::default(), plist: Vec::new(), cache: Map::default(), distances: Map::default(), hypot, parts, csi }
    }

    fn distance(&mut self, py: Python<'_>, dx: f64, dy: f64) -> PyResult<f64> {
        let key = (dx.to_bits(), dy.to_bits());
        if let Some(&found) = self.distances.get(&key) {
            return Ok(found);
        }
        let found: f64 = self.hypot.bind(py).call1((dx, dy))?.extract()?;
        if self.distances.len() >= DISTANCES {
            self.distances.clear();
        }
        self.distances.insert(key, found);
        Ok(found)
    }

    #[allow(clippy::too_many_arguments)]
    fn shade(
        &mut self,
        py: Python<'_>,
        pixels: &Bound<'_, PyDict>,
        owner: &Bound<'_, PyAny>,
        ox: f64,
        oy: f64,
        id: u64,
        lights: &Bound<'_, PyList>,
        ambient: f64,
        back: &Bound<'_, PyAny>,
        front: &Bound<'_, PyAny>,
        reset: &str,
    ) -> PyResult<PyObject> {
        let (back, front) = match (back.extract::<(f64, f64, f64)>(), front.extract::<(f64, f64, f64)>()) {
            (Ok(back), Ok(front)) => (back, front),
            _ => return Ok(py.None()),
        };
        let held: Vec<Py<LightData>> = lights.extract()?;
        let parsed = self.parsed(py, pixels, owner)?;
        let (x0, x1, y0, y1) = (parsed.x0, parsed.x1, parsed.y0, parsed.y1);
        let left = ox + x0 as f64;
        let right = ox + x1 as f64 + 1.0;
        let top = oy - y0 as f64;
        let bottom = oy - y1 as f64 - 1.0;
        let lights: Vec<&LightData> = held
            .iter()
            .map(|l| l.get())
            .filter(|l| {
                let span = l.radius + l.length / 2.0;
                let reach = span / l.aspect + 1.0;
                !(right < l.ox - reach || left > l.ox + reach || top < l.oy - span - 1.0 || bottom > l.oy + span + 1.0)
            })
            .collect();
        if lights.is_empty() && ambient >= 1.0 {
            return Ok(false.into_py(py));
        }
        let width = (x1 - x0 + 1) as usize;
        let height = (y1 - y0 + 1) as usize;
        if width.checked_mul(height).map_or(true, |n| n > 50_000_000) {
            return Ok(py.None());
        }
        let mut grid: Vec<(u32, u32)> = vec![(u32::MAX, 0); width * height];
        let mut table = Table { offset: parsed.strings.len() as u32, strings: Vec::new(), known: Map::default() };
        let mut changed = false;
        for cell in &parsed.cells {
            let (ci, ri) = (cell.ci, cell.ri);
            let blank = cell.blank;
            let slot = (ri - y0) as usize * width + (ci - x0) as usize;
            let glyph_id = cell.glyph;
            if cell.plain {
                grid[slot] = (glyph_id, cell.style);
                continue;
            }
            let parts = &self.plist[cell.sid];
            if parts.fa.map_or(false, |a| !a.is_finite()) || parts.ba.map_or(false, |a| !a.is_finite()) {
                return Ok(py.None());
            }
            let cx = ox + ci as f64 + 0.5;
            let cy = oy - ri as f64 - 0.5;
            let (mut total, mut mixsum) = (0.0f64, 0.0f64);
            let (mut red, mut green, mut blue) = (0.0f64, 0.0f64, 0.0f64);
            for light in &lights {
                let c = self.contribution(py, light, cx, cy, id)?;
                if c > 0.0 {
                    total += c;
                    mixsum += c * light.mix;
                    red += c * light.color.0;
                    green += c * light.color.1;
                    blue += c * light.color.2;
                }
            }
            let sum = ambient + total;
            let level = if sum < 1.0 { sum } else { 1.0 };
            if level >= 1.0 && total <= 0.0 {
                grid[slot] = (glyph_id, cell.style);
                continue;
            }
            let (tint, amount) = if total > 0.0 {
                let capped = if total < 1.0 { total } else { 1.0 };
                (Some((red / total, green / total, blue / total)), (mixsum / total) * capped)
            } else {
                (None, 0.0)
            };
            let parts = &self.plist[cell.sid];
            let unlit = total <= 0.0;
            if unlit {
                if let Some(d) = &parts.dark[blank as usize] {
                    if d.level == level && d.back == back && d.front == front {
                        grid[slot] = (glyph_id, table.id(d.text.as_ptr() as usize, &d.plain));
                        changed = true;
                        continue;
                    }
                }
            }
            let mut out = parts.base.clone();
            let mut bgnew = back;
            if let Some(bg) = parts.bg {
                let made = match parts.ba {
                    Some(a) => {
                        let source = blend(unbake(bg, back, a), back, level, tint, amount);
                        rebake(back, source, a)
                    }
                    None => blend(bg, back, level, tint, amount),
                };
                bgnew = (made.0 as f64, made.1 as f64, made.2 as f64);
                out.push_str(&format!("{}48;2;{};{};{}m", self.csi, made.0, made.1, made.2));
            }
            if !blank {
                let fg = parts.fg.unwrap_or(front);
                let (r, g, b) = match parts.fa {
                    Some(a) => {
                        let (old, new) = if parts.back || parts.bg.is_none() { (back, back) } else { (parts.bg.unwrap(), bgnew) };
                        let source = blend(unbake(fg, old, a), back, level, tint, amount);
                        rebake(new, source, a)
                    }
                    None => blend(fg, back, level, tint, amount),
                };
                out.push_str(&format!("{}38;2;{};{};{}m", self.csi, r, g, b));
            } else if let Some(text) = &parts.fgtext {
                out.push_str(text);
            }
            let text = PyString::new_bound(py, &out);
            if unlit {
                self.plist[cell.sid].dark[blank as usize] = Some(Dark { plain: out.clone(), level, back, front, text: text.clone().unbind() });
            }
            grid[slot] = (glyph_id, table.push(out));
            changed = true;
        }
        if !changed {
            return Ok(false.into_py(py));
        }
        Ok(emit_rows(&grid, &parsed.strings, &table.strings, width, height, reset).into_py(py))
    }
}
