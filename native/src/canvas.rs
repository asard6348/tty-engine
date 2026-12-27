use pyo3::gc::{PyTraverseError, PyVisit};
use pyo3::intern;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString, PyTuple};

use crate::hash::Map;
use crate::shape::py_round;

struct Row {
    width: i64,
    runs: Vec<(i64, Vec<u64>)>,
    glass: Vec<(i64, Vec<u64>)>,
}

struct Grid {
    rows: Vec<Row>,
    glassy: bool,
}

type LitRows = Vec<(i64, i64, Vec<f64>)>;
type Lit = Vec<(i64, i64, i64, f64, LitRows)>;
type Layer = ((i64, i64, i64, i64), Option<String>, Vec<(i64, i64, u32)>, Option<u32>, Py<PyAny>, Lit);
type Veil = (u64, u64, bool);
type Warm = Map<(i64, i64), (f64, u64)>;

fn round_even(v: f64) -> i64 {
    let f = v.floor();
    let d = v - f;
    let f = f as i64;
    if d < 0.5 {
        f
    } else if d > 0.5 || f % 2 != 0 {
        f + 1
    } else {
        f
    }
}

const VEIL_LIMIT: usize = 100_000;

struct Rec {
    ax: f64,
    ay: f64,
    w: i64,
    h: i64,
    xo: i64,
    yo: i64,
    z: i64,
    handle: Option<u32>,
    rev: i64,
    px: i64,
    py: i64,
    cols: i64,
    lines: i64,
}

struct Store {
    recs: Vec<Rec>,
    order: Vec<u32>,
    order_dirty: bool,
}

fn screen(a: f64, cam: i64) -> i64 {
    ((a - cam as f64) + 0.5).floor() as i64
}

fn rect_of(x: i64, y: i64, xo: i64, yo: i64, w: i64, h: i64) -> (i64, i64, i64, i64) {
    (x + xo, y - yo, x + xo + w, y - yo + h)
}

#[pyclass(module = "ttyengine._native")]
pub struct Canvas {
    width: usize,
    height: usize,
    front: Vec<u64>,
    back: Vec<u64>,
    styles: Vec<String>,
    style_ids: Map<String, u32>,
    grids: Vec<Option<Grid>>,
    free: Vec<u32>,
    steps: Map<(u32, u32, bool), String>,
    stores: Map<u32, Store>,
    veils: Map<(u64, u64, u64), Veil>,
    halos: Map<(u64, u64, i64, i64, i64, i64, u64), u64>,
    stepper: Option<Py<PyAny>>,
    ground: Option<Py<PyAny>>,
    veil: Option<Py<PyAny>>,
    halo: Option<Py<PyAny>>,
    csi: String,
    reset: String,
}

impl Canvas {
    fn intern(&mut self, text: &str) -> u32 {
        if let Some(&id) = self.style_ids.get(text) {
            return id;
        }
        self.styles.push(text.to_string());
        let id = self.styles.len() as u32;
        self.style_ids.insert(text.to_string(), id);
        id
    }

    fn cell(&mut self, ch: &str, style: &str) -> u64 {
        let cp = ch.chars().next().map_or(32u32, |c| c as u32);
        ((self.intern(style) as u64) << 32) | cp as u64
    }

    fn transition(&mut self, py: Python<'_>, old: u32, new: u32, plain: bool) -> PyResult<String> {
        if let Some(found) = self.steps.get(&(old, new, plain)) {
            return Ok(found.clone());
        }
        let old_text: Option<&str> = if old == 0 { None } else { Some(self.styles[(old - 1) as usize].as_str()) };
        let new_text = self.styles[(new - 1) as usize].as_str();
        let stepper = self.stepper.as_ref().ok_or_else(|| PyRuntimeError::new_err("canvas was cleared"))?;
        let result: String = stepper.call1(py, (old_text, new_text, plain))?.extract(py)?;
        self.steps.insert((old, new, plain), result.clone());
        Ok(result)
    }

    fn token(&self, py: Python<'_>, scene: &Py<PyAny>, held: &mut Option<u64>) -> PyResult<u64> {
        if let Some(t) = *held {
            return Ok(t);
        }
        let ground = self.ground.as_ref().ok_or_else(|| PyRuntimeError::new_err("canvas was cleared"))?;
        let t: u64 = ground.call1(py, (scene,))?.extract(py)?;
        *held = Some(t);
        Ok(t)
    }

    #[allow(clippy::too_many_arguments)]
    fn tinted(&mut self, py: Python<'_>, scene: &Py<PyAny>, token: u64, at: usize, red: i64, green: i64, blue: i64, level: i64, share: Option<f64>) -> PyResult<()> {
        let cell = self.back[at];
        let key = (token, cell, red, green, blue, level, share.map_or(u64::MAX, f64::to_bits));
        let made = match self.halos.get(&key) {
            Some(&m) => m,
            None => {
                let style = self.styles[((cell >> 32) - 1) as usize].as_str();
                let halo = self.halo.as_ref().ok_or_else(|| PyRuntimeError::new_err("canvas was cleared"))?;
                let found: Option<String> = halo.call1(py, (scene, style, red, green, blue, level, share))?.extract(py)?;
                let m = match found {
                    Some(new_style) => {
                        let ch = char::from_u32((cell & 0xffff_ffff) as u32).unwrap_or(' ').to_string();
                        self.cell(&ch, &new_style)
                    }
                    None => 0,
                };
                if self.halos.len() >= VEIL_LIMIT {
                    self.halos.clear();
                }
                self.halos.insert(key, m);
                m
            }
        };
        if made != 0 {
            self.back[at] = made;
        }
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn shine(&mut self, py: Python<'_>, scene: &Py<PyAny>, token: &mut Option<u64>, spans: &[Option<(i64, i64)>], lit: &Lit, warm: Option<&Warm>) -> PyResult<()> {
        let width = self.width;
        type Rows = Map<i64, (Vec<f64>, i64, i64)>;
        let mut groups: Vec<((i64, i64, i64, u64), f64, Rows)> = Vec::new();
        for (red, green, blue, mix, rows) in lit {
            let key = (*red, *green, *blue, mix.to_bits());
            let slot = match groups.iter().position(|g| g.0 == key) {
                Some(i) => i,
                None => {
                    groups.push((key, *mix, Rows::default()));
                    groups.len() - 1
                }
            };
            let grows = &mut groups[slot].2;
            for (y, x, amounts) in rows {
                let span = match spans.get(*y as usize).copied().flatten() {
                    Some(s) if *y >= 0 => s,
                    _ => continue,
                };
                let lo = if span.0 - x > 0 { span.0 - x } else { 0 };
                let hi = if span.1 - x < amounts.len() as i64 { span.1 - x } else { amounts.len() as i64 };
                if lo >= hi {
                    continue;
                }
                let start = x + lo;
                let stop = start + (hi - lo);
                let entry = grows.entry(*y).or_insert_with(|| (vec![0.0; width], start, stop));
                if start < entry.1 {
                    entry.1 = start;
                }
                if stop > entry.2 {
                    entry.2 = stop;
                }
                for (k, amount) in amounts[lo as usize..hi as usize].iter().enumerate() {
                    entry.0[(start as usize) + k] += *amount;
                }
            }
        }
        let mut ys: Vec<i64> = groups.iter().flat_map(|g| g.2.keys().copied()).collect();
        ys.sort_unstable();
        ys.dedup();
        for y in ys {
            let line = y as usize * width;
            let entries: Vec<(&(i64, i64, i64, u64), f64, &(Vec<f64>, i64, i64))> =
                groups.iter().filter_map(|g| g.2.get(&y).map(|e| (&g.0, g.1, e))).collect();
            let first = entries.iter().map(|e| e.2 .1).min().unwrap();
            let last = entries.iter().map(|e| e.2 .2).max().unwrap();
            let mut jobs: Vec<(usize, i64, i64, i64, i64)> = Vec::new();
            if entries.len() == 1 {
                let (key, mix, (row, _, _)) = entries[0];
                for x in first..last {
                    let total = row[x as usize];
                    if total <= 0.0 {
                        continue;
                    }
                    let capped = if total < 1.0 { total } else { 1.0 };
                    jobs.push((x as usize, key.0, key.1, key.2, (mix * capped * 256.0 + 0.5) as i64));
                }
            } else {
                for x in first..last {
                    let (mut total, mut mixsum, mut red, mut green, mut blue) = (0.0f64, 0.0f64, 0.0f64, 0.0f64, 0.0f64);
                    for (key, mix, (row, a, b)) in &entries {
                        if *a <= x && x < *b {
                            let amount = row[x as usize];
                            if amount > 0.0 {
                                total += amount;
                                mixsum += amount * mix;
                                red += amount * key.0 as f64;
                                green += amount * key.1 as f64;
                                blue += amount * key.2 as f64;
                            }
                        }
                    }
                    if total <= 0.0 {
                        continue;
                    }
                    let capped = if total < 1.0 { total } else { 1.0 };
                    jobs.push((
                        x as usize,
                        round_even(red / total),
                        round_even(green / total),
                        round_even(blue / total),
                        (mixsum / total * capped * 256.0 + 0.5) as i64,
                    ));
                }
            }
            for (x, red, green, blue, level) in jobs {
                let at = line + x;
                let share = warm.and_then(|w| w.get(&(y, x as i64))).and_then(|e| if e.1 == self.back[at] { Some(e.0) } else { None });
                let t = self.token(py, scene, token)?;
                self.tinted(py, scene, t, at, red, green, blue, level, share)?;
            }
        }
        Ok(())
    }

    fn veiled(&mut self, py: Python<'_>, scene: &Py<PyAny>, token: u64, under: u64, glass: u64) -> PyResult<Veil> {
        if let Some(&found) = self.veils.get(&(token, under, glass)) {
            return Ok(found);
        }
        let (made, share): (Option<(String, String)>, Option<f64>) = {
            let veil = self.veil.as_ref().ok_or_else(|| PyRuntimeError::new_err("canvas was cleared"))?;
            let under_char = char::from_u32((under & 0xffff_ffff) as u32).unwrap_or(' ').to_string();
            let glass_char = char::from_u32((glass & 0xffff_ffff) as u32).unwrap_or(' ').to_string();
            let under_style = self.styles[((under >> 32) - 1) as usize].as_str();
            let active = self.styles[((glass >> 32) - 1) as usize].as_str();
            veil.call1(py, (scene, under_char, under_style, glass_char, active))?.extract(py)?
        };
        let found = (made.map_or(0, |(ch, style)| self.cell(&ch, &style)), share.map_or(0, f64::to_bits), share.is_some());
        if self.veils.len() >= VEIL_LIMIT {
            self.veils.clear();
        }
        self.veils.insert((token, under, glass), found);
        Ok(found)
    }

    #[allow(clippy::too_many_arguments)]
    fn paint(
        &mut self,
        py: Python<'_>,
        grids: &[Option<Grid>],
        layers: Vec<Layer>,
        spans: &[Option<(i64, i64)>],
        top: i64,
        bottom: i64,
        right: i64,
    ) -> PyResult<()> {
        let width = self.width;
        for (view, bg, mut sprites, world, scene, lit) in layers {
            let (vx0, vy0, vx1, vy1) = view;
            let mut token: Option<u64> = None;
            let mut warm = Warm::default();
            if let Some(world) = world {
                if let Some(store) = self.stores.get_mut(&world) {
                    if store.order_dirty {
                        let mut idx: Vec<u32> = (0..store.recs.len() as u32).filter(|&i| store.recs[i as usize].handle.is_some()).collect();
                        idx.sort_by_key(|&i| (store.recs[i as usize].z, i));
                        store.order = idx;
                        store.order_dirty = false;
                    }
                    for &i in &store.order {
                        let rec = &store.recs[i as usize];
                        sprites.push((rec.px + rec.xo, rec.py - rec.yo, rec.handle.unwrap()));
                    }
                }
            }
            if let Some(bg) = bg {
                let cell = self.cell(" ", &bg);
                let lo_y = if vy0 > top { vy0 } else { top };
                let hi_y = if vy1 < bottom { vy1 } else { bottom };
                for y in lo_y..hi_y {
                    if let Some(span) = spans[y as usize] {
                        let a = if vx0 > span.0 { vx0 } else { span.0 };
                        let b = if vx1 < span.1 { vx1 } else { span.1 };
                        for x in a..b {
                            self.back[y as usize * width + x as usize] = cell;
                        }
                    }
                }
            }
            if !lit.is_empty() && sprites.iter().any(|s| grids.get(s.2 as usize).and_then(|g| g.as_ref()).map_or(false, |g| g.glassy)) {
                self.shine(py, &scene, &mut token, spans, &lit, None)?;
            }
            for (x, y, handle) in sprites {
                let grid = match grids.get(handle as usize).and_then(|g| g.as_ref()) {
                    Some(g) => g,
                    None => continue,
                };
                if y >= bottom || y + grid.rows.len() as i64 <= top || x >= right {
                    continue;
                }
                for (i, row) in grid.rows.iter().enumerate() {
                    let ry = y + i as i64;
                    if ry < vy0 || ry >= vy1 {
                        continue;
                    }
                    let span = match spans[ry as usize] {
                        Some(s) => s,
                        None => continue,
                    };
                    let mut a = span.0;
                    if vx0 > a {
                        a = vx0;
                    }
                    if x > a {
                        a = x;
                    }
                    let mut b = span.1;
                    if vx1 < b {
                        b = vx1;
                    }
                    let edge = x + row.width;
                    if edge < b {
                        b = edge;
                    }
                    if a >= b {
                        continue;
                    }
                    let line = ry as usize * width;
                    for (offset, cells) in &row.runs {
                        let start = x + offset;
                        let s = if start > a { start } else { a };
                        let end = start + cells.len() as i64;
                        let e = if end < b { end } else { b };
                        if s < e {
                            let from = (s - start) as usize;
                            let to = (e - start) as usize;
                            self.back[line + s as usize..line + e as usize].copy_from_slice(&cells[from..to]);
                        }
                    }
                    for (offset, cells) in &row.glass {
                        let start = x + offset;
                        let s = if start > a { start } else { a };
                        let end = start + cells.len() as i64;
                        let e = if end < b { end } else { b };
                        if s >= e {
                            continue;
                        }
                        let t = self.token(py, &scene, &mut token)?;
                        for xx in s..e {
                            let at = line + xx as usize;
                            let (made, bits, shared) = self.veiled(py, &scene, t, self.back[at], cells[(xx - start) as usize])?;
                            if made != 0 {
                                self.back[at] = made;
                                if shared {
                                    warm.insert((ry, xx), (f64::from_bits(bits), made));
                                }
                            }
                        }
                    }
                }
            }
            if !lit.is_empty() {
                self.shine(py, &scene, &mut token, spans, &lit, Some(&warm))?;
            }
        }
        Ok(())
    }
}

#[pymethods]
impl Canvas {
    #[new]
    fn new(stepper: Py<PyAny>, ground: Py<PyAny>, veil: Py<PyAny>, halo: Py<PyAny>, csi: String, reset: String) -> Self {
        Canvas {
            width: 0,
            height: 0,
            front: Vec::new(),
            back: Vec::new(),
            styles: Vec::new(),
            style_ids: Map::default(),
            grids: Vec::new(),
            free: Vec::new(),
            steps: Map::default(),
            stores: Map::default(),
            veils: Map::default(),
            stepper: Some(stepper),
            ground: Some(ground),
            veil: Some(veil),
            halo: Some(halo),
            halos: Map::default(),
            csi,
            reset,
        }
    }

    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        visit.call(&self.stepper)?;
        visit.call(&self.ground)?;
        visit.call(&self.veil)?;
        visit.call(&self.halo)
    }

    fn __clear__(&mut self) {
        self.stepper = None;
        self.ground = None;
        self.veil = None;
        self.halo = None;
    }

    fn clear_cache(&mut self) {
        self.steps.clear();
        self.veils.clear();
        self.halos.clear();
    }

    fn compile(&mut self, grid: &Bound<'_, PyAny>) -> PyResult<u32> {
        let mut rows = Vec::new();
        for row in grid.iter()? {
            let row = row?;
            let tuple = row.downcast::<PyTuple>()?;
            let width: i64 = tuple.get_item(0)?.extract()?;
            let runs = tuple.get_item(1)?;
            let mut glass = Vec::new();
            for run in tuple.get_item(2)?.iter()? {
                let run = run?;
                let pair = run.downcast::<PyTuple>()?;
                let offset: i64 = pair.get_item(0)?.extract()?;
                let cells = pair.get_item(1)?;
                let mut ids = Vec::with_capacity(cells.len()?);
                for cell in cells.iter()? {
                    let cell = cell?;
                    let parts = cell.downcast::<PyTuple>()?;
                    let ch = parts.get_item(0)?;
                    let active = parts.get_item(1)?;
                    let ch = ch.downcast::<PyString>()?.to_cow()?;
                    let active = active.downcast::<PyString>()?.to_cow()?;
                    ids.push(self.cell(&ch, &active));
                }
                glass.push((offset, ids));
            }
            let mut compiled = Vec::new();
            for run in runs.iter()? {
                let run = run?;
                let pair = run.downcast::<PyTuple>()?;
                let offset: i64 = pair.get_item(0)?.extract()?;
                let cells = pair.get_item(1)?;
                let mut ids = Vec::with_capacity(cells.len()?);
                for cell in cells.iter()? {
                    let cell = cell?;
                    let parts = cell.downcast::<PyTuple>()?;
                    let ch = parts.get_item(0)?;
                    let style = parts.get_item(1)?;
                    let ch = ch.downcast::<PyString>()?.to_cow()?;
                    let style = style.downcast::<PyString>()?.to_cow()?;
                    ids.push(self.cell(&ch, &style));
                }
                compiled.push((offset, ids));
            }
            rows.push(Row { width, runs: compiled, glass });
        }
        let glassy = rows.iter().any(|r| !r.glass.is_empty());
        let grid = Grid { rows, glassy };
        let handle = match self.free.pop() {
            Some(h) => {
                self.grids[h as usize] = Some(grid);
                h
            }
            None => {
                self.grids.push(Some(grid));
                (self.grids.len() - 1) as u32
            }
        };
        Ok(handle)
    }


    fn store_build(&mut self, world: u32, recs: Vec<(f64, f64, i64, i64, i64, i64, i64, Option<u32>, i64, i64, i64, (i64, i64))>) {
        let recs: Vec<Rec> = recs
            .into_iter()
            .map(|(ax, ay, w, h, xo, yo, z, handle, rev, px, py, (cols, lines))| Rec { ax, ay, w, h, xo, yo, z, handle, rev, px, py, cols, lines })
            .collect();
        self.stores.insert(world, Store { recs, order: Vec::new(), order_dirty: true });
    }

    fn store_remap(&mut self, world: u32, sources: Vec<i64>) -> Option<Vec<(i64, i64, i64, i64)>> {
        let store = self.stores.get_mut(&world)?;
        let mut old: Vec<Option<Rec>> = std::mem::take(&mut store.recs).into_iter().map(Some).collect();
        store.recs = sources
            .into_iter()
            .map(|source| {
                usize::try_from(source).ok().and_then(|i| old.get_mut(i).and_then(Option::take)).unwrap_or(Rec {
                    ax: 0.0, ay: 0.0, w: 0, h: 0, xo: 0, yo: 0, z: 0, handle: None, rev: -1, px: 0, py: 0, cols: -1, lines: 0,
                })
            })
            .collect();
        store.order_dirty = true;
        Some(old.into_iter().flatten().filter(|r| r.handle.is_some()).map(|r| rect_of(r.px, r.py, r.xo, r.yo, r.w, r.h)).collect())
    }

    fn store_drop(&mut self, world: u32) {
        self.stores.remove(&world);
    }

    fn store_poll(&self, world: u32, tfs: &Bound<'_, PyList>) -> PyResult<Option<Vec<usize>>> {
        let store = match self.stores.get(&world) {
            Some(s) => s,
            None => return Ok(None),
        };
        if tfs.len() != store.recs.len() {
            return Ok(None);
        }
        let mut changed = Vec::new();
        for (i, t) in tfs.iter().enumerate() {
            let rev: i64 = t.getattr(intern!(t.py(), "_rev"))?.extract()?;
            if rev != store.recs[i].rev {
                changed.push(i);
            }
        }
        Ok(Some(changed))
    }

    fn store_shift(&mut self, world: u32, camx: i64, camy: i64, xoff: i64, yoff: i64) -> Vec<(i64, i64, i64, i64)> {
        let mut rects = Vec::new();
        if let Some(store) = self.stores.get_mut(&world) {
            for rec in store.recs.iter_mut() {
                if rec.handle.is_none() {
                    continue;
                }
                let nx = screen(rec.ax, camx);
                let ny = -screen(rec.ay, camy);
                if nx == rec.px && ny == rec.py && xoff == rec.xo && yoff == rec.yo {
                    continue;
                }
                rects.push(rect_of(rec.px, rec.py, rec.xo, rec.yo, rec.w, rec.h));
                rects.push(rect_of(nx, ny, xoff, yoff, rec.w, rec.h));
                rec.px = nx;
                rec.py = ny;
                rec.xo = xoff;
                rec.yo = yoff;
            }
        }
        rects
    }

    fn store_lit(&self, world: u32, boxes: Vec<(f64, f64, f64, f64)>) -> Vec<usize> {
        let mut found = Vec::new();
        if let Some(store) = self.stores.get(&world) {
            for (i, rec) in store.recs.iter().enumerate() {
                if rec.cols < 0 {
                    continue;
                }
                let left = py_round(rec.ax);
                let top = py_round(rec.ay);
                let right = left + rec.cols as f64;
                let bottom = top - rec.lines as f64;
                if boxes.iter().any(|&(x0, x1, y0, y1)| !(right < x0 || left > x1 || top < y0 || bottom > y1)) {
                    found.push(i);
                }
            }
        }
        found
    }

    fn store_get(&self, world: u32, index: usize) -> Option<(i64, i64, i64, i64)> {
        self.stores.get(&world).and_then(|s| s.recs.get(index)).map(|r| (r.px, r.py, r.xo, r.yo))
    }

    #[pyo3(signature = (world, index, ax, ay, w, h, xo, yo, z, handle, rev, px, py, cols, lines))]
    #[allow(clippy::too_many_arguments)]
    fn store_update(&mut self, world: u32, index: usize, ax: f64, ay: f64, w: i64, h: i64, xo: i64, yo: i64, z: i64, handle: Option<u32>, rev: i64, px: i64, py: i64, cols: i64, lines: i64) {
        if let Some(store) = self.stores.get_mut(&world) {
            if let Some(rec) = store.recs.get_mut(index) {
                if rec.z != z || rec.handle.is_some() != handle.is_some() {
                    store.order_dirty = true;
                }
                *rec = Rec { ax, ay, w, h, xo, yo, z, handle, rev, px, py, cols, lines };
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn store_move<'py>(
        &mut self,
        py: Python<'py>,
        world: u32,
        index: usize,
        t: &Bound<'py, PyAny>,
        state: &Bound<'py, PyList>,
        camx: i64,
        camy: i64,
        xoff: i64,
        yoff: i64,
        bgcolor: &Bound<'py, PyAny>,
    ) -> PyResult<Option<Vec<(i64, i64, i64, i64)>>> {
        let store = match self.stores.get_mut(&world) {
            Some(s) => s,
            None => return Ok(None),
        };
        let rec = match store.recs.get_mut(index) {
            Some(r) => r,
            None => return Ok(None),
        };
        if rec.handle.is_none() || state.len() < 6 {
            return Ok(None);
        }
        if !t.getattr(intern!(py, "show"))?.is_truthy()? {
            return Ok(None);
        }
        if !t.getattr(intern!(py, "_styled_for"))?.is_none() {
            return Ok(None);
        }
        let text = t.getattr(intern!(py, "vtext"))?;
        if !text.is_truthy()? {
            return Ok(None);
        }
        let prev = match state.get_item(0)?.downcast_into::<PyTuple>() {
            Ok(v) if v.len() == 5 => v,
            _ => return Ok(None),
        };
        let ptext = prev.get_item(2)?;
        if !ptext.is(&text) && !ptext.eq(&text)? {
            return Ok(None);
        }
        let key = match state.get_item(1)?.downcast_into::<PyTuple>() {
            Ok(v) if v.len() == 3 => v,
            _ => return Ok(None),
        };
        let k0 = key.get_item(0)?;
        if !k0.is(&text) && !k0.eq(&text)? {
            return Ok(None);
        }
        if !key.get_item(1)?.eq(t.getattr(intern!(py, "spaces"))?)? {
            return Ok(None);
        }
        if !key.get_item(2)?.eq(bgcolor)? {
            return Ok(None);
        }
        if t.getattr(intern!(py, "z"))?.ne(state.get_item(5)?)? {
            return Ok(None);
        }
        let width: i64 = state.get_item(3)?.extract()?;
        let lines = state.get_item(2)?.len()? as i64;
        if width != rec.w || lines != rec.h {
            return Ok(None);
        }
        let pos = t.getattr(intern!(py, "_p"))?.downcast_into::<PyList>()?;
        if pos.len() < 2 {
            return Ok(None);
        }
        let p0: f64 = pos.get_item(0)?.extract()?;
        let p1: f64 = pos.get_item(1)?.extract()?;
        let vx: f64 = t.getattr(intern!(py, "vx"))?.extract()?;
        let vy: f64 = t.getattr(intern!(py, "vy"))?.extract()?;
        let limit = 1.0e15;
        if !(p0.abs() < limit && p1.abs() < limit && vx.abs() < limit && vy.abs() < limit) {
            return Ok(None);
        }
        let ax = p0 + vx;
        let ay = p1 + vy;
        let rev_obj = t.getattr(intern!(py, "_rev"))?;
        let rev: i64 = rev_obj.extract()?;
        let nx = screen(ax, camx);
        let ny = -screen(ay, camy);
        let mut rects = Vec::new();
        if rec.px != nx || rec.py != ny || rec.xo != xoff || rec.yo != yoff {
            rects.push(rect_of(rec.px, rec.py, rec.xo, rec.yo, rec.w, rec.h));
            rects.push(rect_of(nx, ny, xoff, yoff, rec.w, rec.h));
        }
        let current = PyTuple::new_bound(py, [nx.into_py(py), ny.into_py(py), text.unbind(), xoff.into_py(py), yoff.into_py(py)]);
        state.set_item(0, current)?;
        state.set_item(4, rev_obj)?;
        rec.ax = ax;
        rec.ay = ay;
        rec.xo = xoff;
        rec.yo = yoff;
        rec.rev = rev;
        rec.px = nx;
        rec.py = ny;
        rec.cols = -1;
        rec.lines = 0;
        Ok(Some(rects))
    }

    fn store_dump(&self, world: u32) -> Vec<(i64, i64, i64, i64)> {
        match self.stores.get(&world) {
            Some(s) => s.recs.iter().map(|r| (r.px, r.py, r.xo, r.yo)).collect(),
            None => Vec::new(),
        }
    }

    fn drop_grid(&mut self, handle: u32) {
        if let Some(slot) = self.grids.get_mut(handle as usize) {
            if slot.take().is_some() {
                self.free.push(handle);
            }
        }
    }

    fn load_front(&mut self, rows: Vec<Vec<Option<(String, String)>>>, width: usize, height: usize) {
        self.width = width;
        self.height = height;
        self.front = vec![0u64; width * height];
        self.back = vec![0u64; width * height];
        for (y, row) in rows.iter().enumerate().take(height) {
            for (x, cell) in row.iter().enumerate().take(width) {
                if let Some((ch, style)) = cell {
                    let id = self.cell(ch, style);
                    self.front[y * width + x] = id;
                }
            }
        }
    }

    fn dump_front<'py>(&self, py: Python<'py>) -> Bound<'py, PyList> {
        let mut made: Map<u64, Py<PyTuple>> = Map::default();
        let outer = PyList::empty_bound(py);
        for y in 0..self.height {
            let row = PyList::empty_bound(py);
            for x in 0..self.width {
                let id = self.front[y * self.width + x];
                if id == 0 {
                    let _ = row.append(py.None());
                    continue;
                }
                let tuple = made.entry(id).or_insert_with(|| {
                    let ch = char::from_u32((id & 0xffff_ffff) as u32).unwrap_or(' ');
                    let style = &self.styles[((id >> 32) - 1) as usize];
                    PyTuple::new_bound(
                        py,
                        [
                            PyString::new_bound(py, &ch.to_string()).into_any().unbind(),
                            PyString::new_bound(py, style).into_any().unbind(),
                        ],
                    )
                    .unbind()
                });
                let _ = row.append(tuple.clone_ref(py));
            }
            let _ = outer.append(row);
        }
        outer
    }

    #[pyo3(signature = (rects, layers, regx, regy, base_style, plain))]
    fn compose(
        &mut self,
        py: Python<'_>,
        rects: Vec<(i64, i64, i64, i64)>,
        layers: Vec<Layer>,
        regx: i64,
        regy: i64,
        base_style: String,
        plain: bool,
    ) -> PyResult<String> {
        let (w, h) = (self.width as i64, self.height as i64);
        let mut spans: Vec<Option<(i64, i64)>> = vec![None; self.height];
        for (mut x0, mut y0, mut x1, mut y1) in rects {
            if x0 < 0 {
                x0 = 0;
            }
            if y0 < 0 {
                y0 = 0;
            }
            if x1 > w {
                x1 = w;
            }
            if y1 > h {
                y1 = h;
            }
            if x0 >= x1 || y0 >= y1 {
                continue;
            }
            for y in y0..y1 {
                let slot = &mut spans[y as usize];
                match slot {
                    None => *slot = Some((x0, x1)),
                    Some(s) => {
                        if x0 < s.0 {
                            s.0 = x0;
                        }
                        if x1 > s.1 {
                            s.1 = x1;
                        }
                    }
                }
            }
        }
        let top = match spans.iter().position(|s| s.is_some()) {
            Some(t) => t as i64,
            None => return Ok(String::new()),
        };
        let bottom = spans.iter().rposition(|s| s.is_some()).unwrap() as i64 + 1;
        let right = spans.iter().flatten().map(|s| s.1).max().unwrap();
        let base = self.cell(" ", &base_style);
        let width = self.width;
        for y in top..bottom {
            if let Some((lo, hi)) = spans[y as usize] {
                for x in lo..hi {
                    self.back[y as usize * width + x as usize] = base;
                }
            }
        }
        let grids = std::mem::take(&mut self.grids);
        let painted = self.paint(py, &grids, layers, &spans, top, bottom, right);
        self.grids = grids;
        painted?;
        let width = self.width;
        let mut out = String::new();
        let mut style: u32 = 0;
        for y in top..bottom {
            let (lo, hi) = match spans[y as usize] {
                Some(s) => s,
                None => continue,
            };
            let line = y as usize * width;
            let (lo_u, hi_u) = (lo as usize, hi as usize);
            let mut changed = false;
            for x in lo_u..hi_u {
                if self.back[line + x] != self.front[line + x] {
                    changed = true;
                    break;
                }
            }
            if !changed {
                continue;
            }
            let n = hi_u - lo_u;
            let mut i = 0usize;
            while i < n {
                if self.back[line + lo_u + i] == self.front[line + lo_u + i] {
                    i += 1;
                    continue;
                }
                let start = i;
                let mut end = i + 1;
                let mut gap = 0usize;
                let mut j = end;
                while j < n {
                    if self.back[line + lo_u + j] != self.front[line + lo_u + j] {
                        end = j + 1;
                        gap = 0;
                    } else {
                        gap += 1;
                        if gap > 3 {
                            break;
                        }
                    }
                    j += 1;
                }
                out.push_str(&self.csi);
                out.push_str(&format!("{};{}H", regy + y + 1, regx + lo + start as i64 + 1));
                let mut k = start;
                while k < end {
                    let cell = self.back[line + lo_u + k];
                    let cell_style = (cell >> 32) as u32;
                    if cell_style != style {
                        let piece = self.transition(py, style, cell_style, plain)?;
                        out.push_str(&piece);
                        style = cell_style;
                    }
                    out.push(char::from_u32((cell & 0xffff_ffff) as u32).unwrap_or(' '));
                    k += 1;
                }
                for k in start..end {
                    self.front[line + lo_u + k] = self.back[line + lo_u + k];
                }
                i = end;
            }
        }
        if out.is_empty() {
            return Ok(out);
        }
        out.push_str(&self.reset);
        Ok(out)
    }
}
