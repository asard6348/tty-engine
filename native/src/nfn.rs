use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyString, PyTuple};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

static ENABLED: AtomicBool = AtomicBool::new(true);

macro_rules! ops {
    ($($n:ident),* $(,)?) => {
        #[derive(Clone, Copy, PartialEq)]
        #[repr(u16)]
        enum Op { $($n),* }
        const ALL: &[Op] = &[$(Op::$n),*];
        const NAMES: &[&str] = &[$(stringify!($n)),*];
    };
}

ops!(
    MOV, JMP, JT, JF, RET, FORINIT, FORNEXT,
    FADD, FSUB, FMUL, FDIV, FMOD, FFLOORDIV, FNEG, FABS, FSQRT, FFLOOR, FCEIL, FROUND, FTRUNC,
    IADD, ISUB, IMUL, IFLOORDIV, IMOD, INEG, IABS, IAND, IOR, IXOR, ISHL, ISHR, INOT,
    ITOF, ITOFX, IDIVF,
    FLT, FLE, FEQ, FNE, ILT, ILE, IEQ, INE, BEQ, BNE, NOT,
    FMIN, FMAX, IMIN, IMAX,
);

#[derive(Clone, Copy)]
struct Ins {
    op: Op,
    a: usize,
    b: usize,
    c: usize,
}

const LIM: i64 = 1 << 53;
const TOP: f64 = 9223372036854775808.0;

enum Out {
    Done(usize),
    Bail,
    Pause(usize),
}

#[inline(always)]
fn fl(x: u64) -> f64 {
    f64::from_bits(x)
}

#[inline(always)]
fn it(x: u64) -> i64 {
    x as i64
}

#[inline(always)]
fn bo(x: bool) -> u64 {
    x as u64
}

fn py_fmod(v: f64, w: f64) -> f64 {
    let mut m = v % w;
    if m != 0.0 {
        if (w < 0.0) != (m < 0.0) {
            m += w;
        }
    } else {
        m = 0.0f64.copysign(w);
    }
    m
}

fn py_floordiv(v: f64, w: f64) -> f64 {
    let mut m = v % w;
    let mut div = (v - m) / w;
    if m != 0.0 && ((w < 0.0) != (m < 0.0)) {
        m += w;
        div -= 1.0;
    }
    let _ = m;
    if div != 0.0 {
        let mut f = div.floor();
        if div - f > 0.5 {
            f += 1.0;
        }
        f
    } else {
        0.0f64.copysign(v / w)
    }
}

fn to_int(x: f64) -> Option<i64> {
    if x.is_finite() && x >= -TOP && x < TOP {
        Some(x as i64)
    } else {
        None
    }
}

struct Regs(*mut u64);

impl std::ops::Index<usize> for Regs {
    type Output = u64;

    #[inline(always)]
    fn index(&self, i: usize) -> &u64 {
        unsafe { &*self.0.add(i) }
    }
}

impl std::ops::IndexMut<usize> for Regs {
    #[inline(always)]
    fn index_mut(&mut self, i: usize) -> &mut u64 {
        unsafe { &mut *self.0.add(i) }
    }
}

fn run(code: &[Ins], regs: &mut [u64], start: usize, mut budget: u32) -> Out {
    let mut r = Regs(regs.as_mut_ptr());
    let mut pc = start;
    macro_rules! bail {
        () => {
            return Out::Bail
        };
    }
    macro_rules! jump {
        ($t:expr) => {{
            let t = $t;
            if t <= pc {
                if budget == 0 {
                    return Out::Pause(t);
                }
                budget -= 1;
            }
            pc = t;
            continue;
        }};
    }
    while pc < code.len() {
        let Ins { op, a, b, c } = code[pc];
        match op {
            Op::MOV => r[a] = r[b],
            Op::JMP => jump!(c),
            Op::JT => {
                if r[b] != 0 {
                    jump!(c)
                }
            }
            Op::JF => {
                if r[b] == 0 {
                    jump!(c)
                }
            }
            Op::RET => return Out::Done(a),
            Op::FORINIT => {
                let start = it(r[b]) as i128;
                let stop = it(r[c]) as i128;
                let step = it(r[a + 1]) as i128;
                if step == 0 {
                    bail!();
                }
                let n: i128 = if step > 0 {
                    if start >= stop { 0 } else { (stop - start - 1) / step + 1 }
                } else if start <= stop {
                    0
                } else {
                    (start - stop - 1) / (-step) + 1
                };
                r[a] = start as i64 as u64;
                r[a + 2] = n as u64;
            }
            Op::FORNEXT => {
                if r[a + 2] == 0 {
                    jump!(c)
                }
                r[b] = r[a];
                r[a] = it(r[a]).wrapping_add(it(r[a + 1])) as u64;
                r[a + 2] -= 1;
            }
            Op::FADD => r[a] = (fl(r[b]) + fl(r[c])).to_bits(),
            Op::FSUB => r[a] = (fl(r[b]) - fl(r[c])).to_bits(),
            Op::FMUL => r[a] = (fl(r[b]) * fl(r[c])).to_bits(),
            Op::FDIV => {
                let d = fl(r[c]);
                if d == 0.0 {
                    bail!();
                }
                r[a] = (fl(r[b]) / d).to_bits();
            }
            Op::FMOD => {
                let d = fl(r[c]);
                if d == 0.0 {
                    bail!();
                }
                r[a] = py_fmod(fl(r[b]), d).to_bits();
            }
            Op::FFLOORDIV => {
                let d = fl(r[c]);
                if d == 0.0 {
                    bail!();
                }
                r[a] = py_floordiv(fl(r[b]), d).to_bits();
            }
            Op::FNEG => r[a] = (-fl(r[b])).to_bits(),
            Op::FABS => r[a] = fl(r[b]).abs().to_bits(),
            Op::FSQRT => {
                let x = fl(r[b]);
                if x < 0.0 {
                    bail!();
                }
                r[a] = x.sqrt().to_bits();
            }
            Op::FFLOOR => match to_int(fl(r[b]).floor()) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::FCEIL => match to_int(fl(r[b]).ceil()) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::FROUND => {
                let x = fl(r[b]);
                if !x.is_finite() {
                    bail!();
                }
                let mut v = x.round();
                if (x - v).abs() == 0.5 {
                    v = 2.0 * (x / 2.0).round();
                }
                match to_int(v) {
                    Some(v) => r[a] = v as u64,
                    None => bail!(),
                }
            }
            Op::FTRUNC => match to_int(fl(r[b]).trunc()) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::IADD => match it(r[b]).checked_add(it(r[c])) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::ISUB => match it(r[b]).checked_sub(it(r[c])) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::IMUL => match it(r[b]).checked_mul(it(r[c])) {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::IFLOORDIV => {
                let (x, y) = (it(r[b]), it(r[c]));
                if y == 0 || (x == i64::MIN && y == -1) {
                    bail!();
                }
                let mut q = x / y;
                if x % y != 0 && ((x < 0) != (y < 0)) {
                    q -= 1;
                }
                r[a] = q as u64;
            }
            Op::IMOD => {
                let (x, y) = (it(r[b]), it(r[c]));
                if y == 0 {
                    bail!();
                }
                let mut m = x.wrapping_rem(y);
                if m != 0 && ((m < 0) != (y < 0)) {
                    m += y;
                }
                r[a] = m as u64;
            }
            Op::INEG => match it(r[b]).checked_neg() {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::IABS => match it(r[b]).checked_abs() {
                Some(v) => r[a] = v as u64,
                None => bail!(),
            },
            Op::IAND => r[a] = r[b] & r[c],
            Op::IOR => r[a] = r[b] | r[c],
            Op::IXOR => r[a] = r[b] ^ r[c],
            Op::INOT => r[a] = !r[b],
            Op::ISHL => {
                let (x, s) = (it(r[b]), it(r[c]));
                if s < 0 || s >= 64 {
                    bail!();
                }
                let v = x << s;
                if (v >> s) != x {
                    bail!();
                }
                r[a] = v as u64;
            }
            Op::ISHR => {
                let (x, s) = (it(r[b]), it(r[c]));
                if s < 0 {
                    bail!();
                }
                r[a] = if s >= 64 { if x < 0 { -1i64 as u64 } else { 0 } } else { (x >> s) as u64 };
            }
            Op::ITOF => r[a] = (it(r[b]) as f64).to_bits(),
            Op::ITOFX => {
                let x = it(r[b]);
                if x > LIM || x < -LIM {
                    bail!();
                }
                r[a] = (x as f64).to_bits();
            }
            Op::IDIVF => {
                let (x, y) = (it(r[b]), it(r[c]));
                if y == 0 || x > LIM || x < -LIM || y > LIM || y < -LIM {
                    bail!();
                }
                r[a] = (x as f64 / y as f64).to_bits();
            }
            Op::FLT => r[a] = bo(fl(r[b]) < fl(r[c])),
            Op::FLE => r[a] = bo(fl(r[b]) <= fl(r[c])),
            Op::FEQ => r[a] = bo(fl(r[b]) == fl(r[c])),
            Op::FNE => r[a] = bo(fl(r[b]) != fl(r[c])),
            Op::ILT => r[a] = bo(it(r[b]) < it(r[c])),
            Op::ILE => r[a] = bo(it(r[b]) <= it(r[c])),
            Op::IEQ | Op::BEQ => r[a] = bo(r[b] == r[c]),
            Op::INE | Op::BNE => r[a] = bo(r[b] != r[c]),
            Op::NOT => r[a] = bo(r[b] == 0),
            Op::FMIN => r[a] = if fl(r[c]) < fl(r[b]) { r[c] } else { r[b] },
            Op::FMAX => r[a] = if fl(r[c]) > fl(r[b]) { r[c] } else { r[b] },
            Op::IMIN => r[a] = if it(r[c]) < it(r[b]) { r[c] } else { r[b] },
            Op::IMAX => r[a] = if it(r[c]) > it(r[b]) { r[c] } else { r[b] },
        }
        pc += 1;
    }
    bail!()
}

#[pyclass(module = "ttyengine._native", frozen)]
pub struct NativeFn {
    code: Vec<Ins>,
    init: Vec<u64>,
    params: Vec<(usize, u8)>,
    rets: Vec<u8>,
    guards: Vec<(Py<PyDict>, Py<PyString>, PyObject)>,
    fallback: PyObject,
    name: Py<PyString>,
    qualname: Py<PyString>,
    module: PyObject,
    doc: PyObject,
    pure: bool,
    stateless: bool,
    calls: AtomicU64,
    fallbacks: AtomicU64,
}

impl NativeFn {
    #[allow(unused_unsafe)]
    fn load(&self, args: &Bound<'_, PyTuple>, regs: &mut [u64]) -> bool {
        if args.len() != self.params.len() {
            return false;
        }
        for (arg, &(reg, kind)) in args.iter().zip(self.params.iter()) {
            let ptr = unsafe { (*arg.as_ptr()).ob_type };
            match kind {
                b'f' => {
                    if ptr != unsafe { std::ptr::addr_of_mut!(pyo3::ffi::PyFloat_Type) } {
                        return false;
                    }
                    regs[reg] = unsafe { pyo3::ffi::PyFloat_AsDouble(arg.as_ptr()) }.to_bits();
                }
                b'i' => {
                    if ptr != unsafe { std::ptr::addr_of_mut!(pyo3::ffi::PyLong_Type) } {
                        return false;
                    }
                    match arg.extract::<i64>() {
                        Ok(v) => regs[reg] = v as u64,
                        Err(_) => return false,
                    }
                }
                _ => {
                    if ptr != unsafe { std::ptr::addr_of_mut!(pyo3::ffi::PyBool_Type) } {
                        return false;
                    }
                    regs[reg] = bo(arg.as_ptr() == unsafe { pyo3::ffi::Py_True() });
                }
            }
        }
        true
    }

    fn guarded(&self, py: Python<'_>) -> bool {
        for (dict, name, value) in &self.guards {
            match dict.bind(py).get_item(name.bind(py)) {
                Ok(Some(found)) if found.as_ptr() == value.as_ptr() => {}
                _ => return false,
            }
        }
        true
    }

    fn pack(&self, py: Python<'_>, regs: &[u64], base: usize) -> PyObject {
        let one = |k: u8, x: u64| -> PyObject {
            match k {
                b'f' => PyFloat::new_bound(py, fl(x)).into_any().unbind(),
                b'i' => it(x).into_py(py),
                _ => PyBool::new_bound(py, x != 0).to_owned().into_any().unbind(),
            }
        };
        if self.rets.len() == 1 {
            return one(self.rets[0], regs[base]);
        }
        let items: Vec<PyObject> = self.rets.iter().enumerate().map(|(i, &k)| one(k, regs[base + i])).collect();
        PyTuple::new_bound(py, items).into_any().unbind()
    }
}

#[pymethods]
impl NativeFn {
    #[pyo3(signature = (*args, **kwargs))]
    fn __call__(&self, py: Python<'_>, args: &Bound<'_, PyTuple>, kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<PyObject> {
        self.calls.fetch_add(1, Ordering::Relaxed);
        if kwargs.is_none() && ENABLED.load(Ordering::Relaxed) {
            let mut small = [0u64; 48];
            let mut big;
            let regs: &mut [u64] = if self.init.len() <= small.len() {
                small[..self.init.len()].copy_from_slice(&self.init);
                &mut small[..self.init.len()]
            } else {
                big = self.init.clone();
                &mut big[..]
            };
            if self.load(args, regs) && self.guarded(py) {
                let mut pc = 0usize;
                let mut first = true;
                loop {
                    let out = if first {
                        run(&self.code, regs, pc, 2048)
                    } else {
                        py.allow_threads(|| run(&self.code, regs, pc, 1 << 22))
                    };
                    match out {
                        Out::Done(base) => return Ok(self.pack(py, regs, base)),
                        Out::Bail => break,
                        Out::Pause(next) => {
                            pc = next;
                            first = false;
                            py.check_signals()?;
                        }
                    }
                }
            }
        }
        self.fallbacks.fetch_add(1, Ordering::Relaxed);
        self.fallback.call_bound(py, args, kwargs)
    }

    #[getter]
    fn _pure(&self) -> bool {
        self.pure
    }

    #[getter]
    fn _stateless(&self) -> bool {
        self.stateless
    }

    #[getter]
    fn compiled(&self) -> bool {
        true
    }

    #[getter]
    fn calls(&self) -> u64 {
        self.calls.load(Ordering::Relaxed)
    }

    #[getter]
    fn fallbacks(&self) -> u64 {
        self.fallbacks.load(Ordering::Relaxed)
    }

    #[getter]
    fn __wrapped__(&self, py: Python<'_>) -> PyObject {
        self.fallback.clone_ref(py)
    }

    #[getter]
    fn __name__(&self, py: Python<'_>) -> Py<PyString> {
        self.name.clone_ref(py)
    }

    #[getter]
    fn __qualname__(&self, py: Python<'_>) -> Py<PyString> {
        self.qualname.clone_ref(py)
    }

    #[getter]
    fn __module__(&self, py: Python<'_>) -> PyObject {
        self.module.clone_ref(py)
    }

    #[getter]
    fn __doc__(&self, py: Python<'_>) -> PyObject {
        self.doc.clone_ref(py)
    }

    fn __repr__(&self, py: Python<'_>) -> String {
        format!("<native function {}>", self.qualname.bind(py).to_string_lossy())
    }
}

#[pyfunction]
pub fn nfn_ops() -> Vec<&'static str> {
    NAMES.to_vec()
}

#[pyfunction]
pub fn nfn_enable(on: bool) {
    ENABLED.store(on, Ordering::Relaxed);
}

#[pyfunction]
#[pyo3(signature = (code, init, params, rets, guards, fallback, name, qualname, module, doc, pure=false, stateless=false))]
#[allow(clippy::too_many_arguments)]
pub fn nfn_build(
    py: Python<'_>,
    code: Vec<(usize, usize, usize, usize)>,
    init: Vec<u64>,
    params: Vec<(usize, String)>,
    rets: String,
    guards: Vec<(Py<PyDict>, Py<PyString>, PyObject)>,
    fallback: PyObject,
    name: Py<PyString>,
    qualname: Py<PyString>,
    module: PyObject,
    doc: PyObject,
    pure: bool,
    stateless: bool,
) -> PyResult<NativeFn> {
    let n = init.len();
    let rets: Vec<u8> = rets.into_bytes();
    if rets.is_empty() || rets.iter().any(|k| !matches!(k, b'f' | b'i' | b'b')) {
        return Err(PyValueError::new_err("bad return type"));
    }
    let mut ins = Vec::with_capacity(code.len());
    for (op, a, b, c) in code {
        if op >= ALL.len() {
            return Err(PyValueError::new_err("bad opcode"));
        }
        ins.push(Ins { op: ALL[op], a, b, c });
    }
    for i in &ins {
        let (ra, rb, rc, jump): (Option<usize>, Option<usize>, Option<usize>, Option<usize>) = match i.op {
            Op::JMP => (None, None, None, Some(i.c)),
            Op::JT | Op::JF => (None, Some(i.b), None, Some(i.c)),
            Op::RET => (None, None, None, None),
            Op::FORINIT => (Some(i.a + 2), Some(i.b), Some(i.c), None),
            Op::FORNEXT => (Some(i.a + 2), Some(i.b), None, Some(i.c)),
            Op::MOV | Op::FNEG | Op::FABS | Op::FSQRT | Op::FFLOOR | Op::FCEIL | Op::FROUND | Op::FTRUNC
            | Op::INEG | Op::IABS | Op::INOT | Op::ITOF | Op::ITOFX | Op::NOT => (Some(i.a), Some(i.b), None, None),
            _ => (Some(i.a), Some(i.b), Some(i.c), None),
        };
        for r in [ra, rb, rc].into_iter().flatten() {
            if r >= n {
                return Err(PyValueError::new_err("bad register"));
            }
        }
        if let Some(j) = jump {
            if j > ins.len() {
                return Err(PyValueError::new_err("bad jump"));
            }
        }
        if i.op == Op::RET && (i.b != rets.len() || i.a + i.b > n) {
            return Err(PyValueError::new_err("bad return"));
        }
    }
    let params: Vec<(usize, u8)> = params
        .into_iter()
        .map(|(r, k)| (r, k.as_bytes()[0]))
        .collect();
    if params.iter().any(|&(r, k)| r >= n || !matches!(k, b'f' | b'i' | b'b')) {
        return Err(PyValueError::new_err("bad parameter"));
    }
    let _ = py;
    Ok(NativeFn {
        code: ins,
        init,
        params,
        rets,
        guards,
        fallback,
        name,
        qualname,
        module,
        doc,
        pure: pure || stateless,
        stateless,
        calls: AtomicU64::new(0),
        fallbacks: AtomicU64::new(0),
    })
}
