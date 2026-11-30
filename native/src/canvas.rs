use pyo3::prelude::*;
use pyo3::types::{PyList, PyString, PyTuple};

use crate::hash::Map;

struct Row {
    width: i64,
    runs: Vec<(i64, Vec<u64>)>,
}

struct Grid {
    rows: Vec<Row>,
}

type Layer = ((i64, i64, i64, i64), Option<String>, Vec<(i64, i64, u32)>);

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
    stepper: Py<PyAny>,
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
        let result: String = self.stepper.call1(py, (old_text, new_text, plain))?.extract(py)?;
        self.steps.insert((old, new, plain), result.clone());
        Ok(result)
    }
}

#[pymethods]
impl Canvas {
    #[new]
    fn new(stepper: Py<PyAny>, csi: String, reset: String) -> Self {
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
            stepper,
            csi,
            reset,
        }
    }

    fn clear_cache(&mut self) {
        self.steps.clear();
    }

    fn compile(&mut self, grid: &Bound<'_, PyAny>) -> PyResult<(u32, bool)> {
        let mut rows = Vec::new();
        let mut glass_any = false;
        for row in grid.iter()? {
            let row = row?;
            let tuple = row.downcast::<PyTuple>()?;
            let width: i64 = tuple.get_item(0)?.extract()?;
            let runs = tuple.get_item(1)?;
            if tuple.get_item(2)?.len()? > 0 {
                glass_any = true;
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
            rows.push(Row { width, runs: compiled });
        }
        let grid = Grid { rows };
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
        Ok((handle, glass_any))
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
        for (view, bg, sprites) in layers {
            let (vx0, vy0, vx1, vy1) = view;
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
            for (x, y, handle) in sprites {
                let grid = match self.grids.get(handle as usize).and_then(|g| g.as_ref()) {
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
                }
            }
        }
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
