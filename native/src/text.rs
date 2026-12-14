use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

use crate::hash::Map;

fn sequence_end(b: &[u8], i: usize) -> Option<usize> {
    let n = b.len();
    if i + 1 >= n {
        return None;
    }
    match b[i + 1] {
        b'[' => {
            let mut j = i + 2;
            while j < n && (b[j].is_ascii_digit() || b[j] == b';') {
                j += 1;
            }
            if j < n && b[j].is_ascii_alphabetic() {
                Some(j + 1)
            } else {
                None
            }
        }
        b']' => {
            let mut j = i + 2;
            while j < n && b[j] != 7 {
                j += 1;
            }
            if j < n {
                j += 1;
            }
            Some(j)
        }
        b'(' | b')' => {
            if i + 2 < n && b[i + 2].is_ascii_alphanumeric() {
                Some(i + 3)
            } else {
                None
            }
        }
        c if c.is_ascii_alphanumeric() => Some(i + 2),
        _ => None,
    }
}

enum Piece<'a> {
    Text(&'a str),
    Seq(&'a str),
}

fn pieces(line: &str) -> Vec<Piece<'_>> {
    let b = line.as_bytes();
    let mut out = Vec::new();
    let mut start = 0;
    let mut i = 0;
    while i < b.len() {
        if b[i] == 0x1b {
            if let Some(end) = sequence_end(b, i) {
                if i > start {
                    out.push(Piece::Text(&line[start..i]));
                }
                out.push(Piece::Seq(&line[i..end]));
                start = end;
                i = end;
                continue;
            }
        }
        i += 1;
    }
    if start < b.len() {
        out.push(Piece::Text(&line[start..]));
    }
    out
}

fn split_lines(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let mut start = 0;
    let mut iter = text.char_indices().peekable();
    while let Some((i, c)) = iter.next() {
        let breaks = matches!(c, '\n' | '\r' | '\x0b' | '\x0c' | '\x1c' | '\x1d' | '\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}');
        if breaks {
            out.push(&text[start..i]);
            let mut next = i + c.len_utf8();
            if c == '\r' {
                if let Some(&(_, '\n')) = iter.peek() {
                    iter.next();
                    next += 1;
                }
            }
            start = next;
        }
    }
    if start < text.len() {
        out.push(&text[start..]);
    }
    out
}

#[pyfunction]
pub fn parse_pixels<'py>(py: Python<'py>, text: &Bound<'py, PyString>, reset: &str) -> PyResult<Option<Bound<'py, PyDict>>> {
    let text = match text.to_cow() {
        Ok(t) => t,
        Err(_) => return Ok(None),
    };
    let pixels = PyDict::new_bound(py);
    let mut style = String::new();
    let mut style_py = PyString::new_bound(py, "");
    for (ri, line) in split_lines(&text).into_iter().enumerate() {
        let mut ci: i64 = 0;
        for piece in pieces(line) {
            match piece {
                Piece::Seq(seq) => {
                    if seq == reset {
                        style.clear();
                    } else {
                        style.push_str(seq);
                    }
                    style_py = PyString::new_bound(py, &style);
                }
                Piece::Text(part) => {
                    let mut buf = [0u8; 4];
                    for c in part.chars() {
                        let ch = PyString::new_bound(py, c.encode_utf8(&mut buf));
                        pixels.set_item((ci, ri as i64), PyTuple::new_bound(py, [ch.into_any(), style_py.clone().into_any()]))?;
                        ci += 1;
                    }
                }
            }
        }
    }
    Ok(Some(pixels))
}

#[pyclass(module = "ttyengine._native")]
pub struct Parser {
    kinds: Map<String, (u8, String)>,
}

#[pymethods]
impl Parser {
    #[new]
    fn new() -> Self {
        Parser { kinds: Map::default() }
    }

    fn clear(&mut self) {
        self.kinds.clear();
    }

    #[allow(clippy::too_many_arguments)]
    fn parse<'py>(
        &mut self,
        py: Python<'py>,
        text: &Bound<'py, PyString>,
        bg: &str,
        spaces: bool,
        reset_a: &str,
        reset_b: &str,
        csi: &str,
        styler: &Bound<'py, PyAny>,
    ) -> PyResult<Option<Bound<'py, PyList>>> {
        let text = match text.to_cow() {
            Ok(t) => t,
            Err(_) => return Ok(None),
        };
        if self.kinds.len() > 4096 {
            self.kinds.clear();
        }
        let rows = PyList::empty_bound(py);
        for row in text.split('\n') {
            let mut active = String::new();
            let mut total: usize = 0;
            let mut runs: Vec<Bound<'py, PyAny>> = Vec::new();
            let mut glass: Vec<Bound<'py, PyAny>> = Vec::new();
            let mut cur: Option<(u8, usize, Vec<Bound<'py, PyAny>>)> = None;
            let mut flush = |cur: &mut Option<(u8, usize, Vec<Bound<'py, PyAny>>)>| {
                if let Some((w, at, items)) = cur.take() {
                    let at_obj = at.into_py(py).into_bound(py);
                    let list = PyList::new_bound(py, items);
                    let pair = PyTuple::new_bound(py, [at_obj, list.into_any()]);
                    if w == 2 {
                        runs.push(pair.into_any());
                    } else {
                        glass.push(pair.into_any());
                    }
                }
            };
            for piece in pieces(row) {
                match piece {
                    Piece::Seq(seq) => {
                        if seq == reset_a || seq == reset_b {
                            active.clear();
                        } else if seq.starts_with(csi) && seq.ends_with('m') {
                            active.push_str(seq);
                        }
                    }
                    Piece::Text(part) => {
                        if !self.kinds.contains_key(active.as_str()) {
                            let found: (u8, String) = styler.call1((active.as_str(),))?.extract()?;
                            self.kinds.insert(active.clone(), found);
                        }
                        let (shape, stripped) = &self.kinds[active.as_str()];
                        let shape = *shape;
                        let style_py = if shape == 2 {
                            PyString::new_bound(py, &active)
                        } else {
                            let mut s = String::with_capacity(bg.len() + stripped.len());
                            s.push_str(bg);
                            s.push_str(stripped);
                            PyString::new_bound(py, &s)
                        };
                        let mut buf = [0u8; 4];
                        for c in part.chars() {
                            if !spaces && c == ' ' {
                                flush(&mut cur);
                                total += 1;
                                continue;
                            }
                            let ch = PyString::new_bound(py, c.encode_utf8(&mut buf)).into_any();
                            let (w, cell) = if shape == 2 {
                                (3u8, PyTuple::new_bound(py, [ch, style_py.clone().into_any(), true.into_py(py).into_bound(py)]))
                            } else {
                                (2u8, PyTuple::new_bound(py, [ch, style_py.clone().into_any()]))
                            };
                            let item: Bound<'py, PyAny> = if w == 3 {
                                let t = cell.as_borrowed();
                                PyTuple::new_bound(py, [t.get_item(0)?, t.get_item(1)?]).into_any()
                            } else {
                                cell.into_any()
                            };
                            match &mut cur {
                                Some((cw, _, items)) if *cw == w => items.push(item),
                                _ => {
                                    flush(&mut cur);
                                    cur = Some((w, total, vec![item]));
                                }
                            }
                            total += 1;
                        }
                    }
                }
            }
            flush(&mut cur);
            let runs = PyList::new_bound(py, runs);
            let glass = PyList::new_bound(py, glass);
            rows.append(PyTuple::new_bound(py, [total.into_py(py).into_bound(py), runs.into_any(), glass.into_any()]))?;
        }
        Ok(Some(rows))
    }
}

#[pyfunction]
pub fn restyle(py: Python<'_>, text: &Bound<'_, PyString>, styled: &Bound<'_, PyAny>, reset: &str) -> PyResult<Option<String>> {
    let text = match text.to_cow() {
        Ok(t) => t,
        Err(_) => return Ok(None),
    };
    let mut styles: Vec<String> = vec![String::new()];
    let mut ids: Map<String, usize> = Map::default();
    ids.insert(String::new(), 0);
    let mut current = 0usize;
    let mut rows: Vec<Vec<(&str, usize)>> = Vec::new();
    let mut working = String::new();
    for line in split_lines(&text) {
        let mut cells: Vec<(&str, usize)> = Vec::new();
        for piece in pieces(line) {
            match piece {
                Piece::Seq(seq) => {
                    if seq == reset {
                        working.clear();
                    } else {
                        working.push_str(seq);
                    }
                    current = match ids.get(working.as_str()) {
                        Some(&id) => id,
                        None => {
                            styles.push(working.clone());
                            ids.insert(working.clone(), styles.len() - 1);
                            styles.len() - 1
                        }
                    };
                }
                Piece::Text(part) => {
                    for (at, c) in part.char_indices() {
                        cells.push((&part[at..at + c.len_utf8()], current));
                    }
                }
            }
        }
        rows.push(cells);
    }
    let mut made: Vec<Option<String>> = vec![None; styles.len()];
    let mut out = String::new();
    for (r, cells) in rows.iter().enumerate() {
        if r > 0 {
            out.push('\n');
        }
        let last = cells.iter().rposition(|(c, _)| *c != " ");
        let mut prev: Option<(bool, usize)> = None;
        let mut prev_text = String::new();
        for (ci, (ch, id)) in cells.iter().enumerate() {
            let restyled = last.map_or(false, |l| ci <= l);
            let key = (restyled, *id);
            if prev != Some(key) {
                let shown: &str = if restyled {
                    if made[*id].is_none() {
                        made[*id] = Some(styled.call1((styles[*id].as_str(),))?.extract()?);
                    }
                    made[*id].as_deref().unwrap()
                } else {
                    styles[*id].as_str()
                };
                if shown != prev_text.as_str() {
                    if !prev_text.is_empty() {
                        out.push_str(reset);
                    }
                    out.push_str(shown);
                    prev_text = shown.to_string();
                }
                prev = Some(key);
            }
            out.push_str(ch);
        }
        if !prev_text.is_empty() {
            out.push_str(reset);
        }
    }
    let _ = py;
    Ok(Some(out))
}
