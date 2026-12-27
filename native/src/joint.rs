use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyList, PyLong, PyString, PyTuple};
use std::f64::consts::PI;
use std::sync::atomic::{AtomicBool, Ordering};

pub static PLAIN_HYPOT: AtomicBool = AtomicBool::new(false);

enum Stop {
    Python,
    Raised(PyErr),
}

impl From<PyErr> for Stop {
    fn from(e: PyErr) -> Stop {
        Stop::Raised(e)
    }
}

type Out<T> = Result<T, Stop>;

fn num(v: &Bound<'_, PyAny>) -> Out<f64> {
    if v.is_instance_of::<PyFloat>() || v.is_instance_of::<PyLong>() {
        Ok(v.extract()?)
    } else {
        Err(Stop::Python)
    }
}

fn wrap(angle: f64) -> f64 {
    let mut m = (angle + 180.0) % 360.0;
    if m < 0.0 {
        m += 360.0;
    } else if m == 0.0 {
        m = 0.0;
    }
    m - 180.0
}

fn radians(v: f64) -> f64 {
    v * (PI / 180.0)
}

fn degrees(v: f64) -> f64 {
    v * (180.0 / PI)
}

fn square(x: f64) -> (f64, f64) {
    let hi = x * x;
    (hi, x.mul_add(x, -hi))
}

fn fast_sum(a: f64, b: f64) -> (f64, f64) {
    let hi = a + b;
    (hi, (a - hi) + b)
}

#[pyfunction]
pub fn hypot(x: f64, y: f64) -> f64 {
    let (a, b) = (x.abs(), y.abs());
    let max = if a > b { a } else { b };
    if a.is_infinite() || b.is_infinite() {
        return f64::INFINITY;
    }
    if a.is_nan() || b.is_nan() {
        return f64::NAN;
    }
    if max == 0.0 {
        return max;
    }
    if PLAIN_HYPOT.load(Ordering::Relaxed) {
        let (mut csum, mut frac) = (1.0, 0.0);
        for v in [a, b] {
            let sm = fast_sum(csum, (v / max) * (v / max));
            csum = sm.0;
            frac += sm.1;
        }
        return max * (csum - 1.0 + frac).sqrt();
    }
    let exponent = ((max.to_bits() >> 52) & 0x7ff) as i64 - 1022;
    if !(-1000..=1000).contains(&exponent) {
        return x.hypot(y);
    }
    let scale = f64::from_bits(((1023 - exponent) as u64) << 52);
    let mut csum = 1.0;
    let (mut frac1, mut frac2) = (0.0, 0.0);
    for v in [a * scale, b * scale] {
        let pr = square(v);
        let sm = fast_sum(csum, pr.0);
        csum = sm.0;
        frac1 += pr.1;
        frac2 += sm.1;
    }
    let mut h = (csum - 1.0 + (frac1 + frac2)).sqrt();
    let hi = -h * h;
    let lo = (-h).mul_add(h, -hi);
    let sm = fast_sum(csum, hi);
    csum = sm.0;
    frac1 += lo;
    frac2 += sm.1;
    let rest = csum - 1.0 + (frac1 + frac2);
    h += rest / (2.0 * h);
    h / scale
}

struct Link<'py> {
    f: Bound<'py, PyAny>,
    ft: Bound<'py, PyAny>,
    params: Bound<'py, PyDict>,
    kind: String,
    pose: (f64, f64, f64),
}

impl<'py> Link<'py> {
    fn read(edge: &Bound<'py, PyAny>) -> Out<Link<'py>> {
        let py = edge.py();
        let pose = edge.getattr(intern!(py, "pose"))?;
        let pose = pose.downcast::<PyTuple>().map_err(|_| Stop::Python)?;
        let pose = (num(&pose.get_item(0)?)?, num(&pose.get_item(1)?)?, num(&pose.get_item(2)?)?);
        let f = edge.getattr(intern!(py, "follower"))?;
        let ft = f.getattr(intern!(py, "t"))?;
        let params = f.getattr(intern!(py, "_params"))?.downcast_into::<PyDict>().map_err(|_| Stop::Python)?;
        let mut link = Link { f, ft, params, kind: String::new(), pose };
        link.kind = link.param("kind")?.extract().map_err(|_| Stop::Python)?;
        Ok(link)
    }

    fn param(&self, name: &str) -> Out<Bound<'py, PyAny>> {
        match self.params.get_item(name)? {
            Some(v) => Ok(v),
            None => Ok(self.f.getattr(name)?),
        }
    }

    fn anchor(t: &Bound<'py, PyAny>, xoffset: &Bound<'py, PyAny>, yoffset: &Bound<'py, PyAny>) -> Out<(f64, f64)> {
        let py = t.py();
        let extent = t.call_method0(intern!(py, "extent"))?;
        let (cx, cy) = (num(&extent.get_item(0)?)?, num(&extent.get_item(1)?)?);
        let aspect = num(&t.getattr(intern!(py, "aspect"))?)?;
        let r = radians(num(&t.getattr(intern!(py, "rotation"))?)?);
        let u = num(xoffset)? * aspect;
        let v = num(yoffset)?;
        if aspect == 0.0 {
            return Err(Stop::Python);
        }
        Ok((cx + (u * r.cos() + v * r.sin()) / aspect, cy + (-u * r.sin() + v * r.cos())))
    }

    fn geometry(&self, origin: &Bound<'py, PyAny>) -> Out<(f64, f64, f64, f64, f64, f64, f64, f64)> {
        let py = origin.py();
        let aspect = num(&self.ft.getattr(intern!(py, "aspect"))?)?;
        let ot = origin.getattr(intern!(py, "t"))?;
        let (ax, ay) = Link::anchor(&ot, &self.param("xoffset")?, &self.param("yoffset")?)?;
        let (px, py_) = (self.param("pinx")?, self.param("piny")?);
        let (cx, cy) = if px.is_truthy()? || py_.is_truthy()? {
            Link::anchor(&self.ft, &px, &py_)?
        } else {
            let extent = self.ft.call_method0(intern!(py, "extent"))?;
            (num(&extent.get_item(0)?)?, num(&extent.get_item(1)?)?)
        };
        let dx = (cx - ax) * aspect;
        let dy = cy - ay;
        Ok((aspect, ax, ay, cx, cy, dx, dy, hypot(dx, dy)))
    }

    fn band(value: &Bound<'py, PyAny>, keep: f64) -> Out<(f64, f64)> {
        let one = |v: &Bound<'py, PyAny>| -> Out<f64> {
            if v.is_instance_of::<PyString>() {
                if v.extract::<String>()? == "keep" {
                    Ok(keep)
                } else {
                    Err(Stop::Python)
                }
            } else {
                num(v)
            }
        };
        let (low, high) = if value.is_instance_of::<PyString>() || value.is_instance_of::<PyFloat>() || value.is_instance_of::<PyLong>() {
            let v = one(value)?;
            (v, v)
        } else if value.is_instance_of::<PyTuple>() || value.is_instance_of::<PyList>() {
            let mut found: Option<(f64, f64)> = None;
            for item in value.iter()? {
                let v = one(&item?)?;
                found = Some(match found {
                    Some((l, h)) => (l.min(v), h.max(v)),
                    None => (v, v),
                });
            }
            found.ok_or(Stop::Python)?
        } else {
            return Err(Stop::Python);
        };
        if low < 0.0 {
            return Err(Stop::Python);
        }
        Ok((low, high))
    }

    fn arc(value: &Bound<'py, PyAny>) -> Out<Option<(f64, f64)>> {
        if value.is_none() {
            return Ok(None);
        }
        let mut found: Option<(f64, f64)> = None;
        for item in value.iter()? {
            let v = num(&item?)?;
            found = Some(match found {
                Some((l, h)) => (l.min(v), h.max(v)),
                None => (v, v),
            });
        }
        let (low, high) = found.ok_or(Stop::Python)?;
        if high - low >= 360.0 {
            return Ok(None);
        }
        Ok(Some(((low + high) / 2.0, (high - low) / 2.0)))
    }

    fn error(&self, origin: &Bound<'py, PyAny>, motor: bool) -> Out<(f64, f64, f64)> {
        let py = origin.py();
        let (aspect, ax, ay, cx, cy, dx, dy, dist) = self.geometry(origin)?;
        if aspect == 0.0 {
            return Err(Stop::Python);
        }
        let rotation = num(&origin.getattr(intern!(py, "t"))?.getattr(intern!(py, "rotation"))?)?;
        let none = (0.0, 0.0, 0.0);
        if self.kind == "slider" {
            let heading = radians(rotation + num(&self.param("axis")?)?);
            let (ux, uy) = (heading.sin(), heading.cos());
            let vel = if motor { num(&self.param("vel")?)? } else { 0.0 };
            let mut target = dx * ux + dy * uy + vel;
            let slide = self.param("slide")?;
            if !slide.is_none() {
                let low = num(&slide.get_item(0)?)?;
                let high = num(&slide.get_item(1)?)?;
                target = target.max(low).min(high);
            }
            let ex = ax + target * ux / aspect - cx;
            let ey = ay + target * uy - cy;
            let miss = hypot(ex * aspect, ey);
            return Ok(if miss < 1e-9 { none } else { (ex, ey, miss) });
        }
        if self.kind == "fixed" {
            let heading = radians(rotation + self.pose.1);
            let ex = ax + self.pose.0 * heading.sin() / aspect - cx;
            let ey = ay + self.pose.0 * heading.cos() - cy;
            let miss = hypot(ex * aspect, ey);
            return Ok(if miss < 1e-9 { none } else { (ex, ey, miss) });
        }
        let (low, high) = Link::band(&self.param("radius")?, self.pose.0)?;
        let arc = Link::arc(&self.param("range")?)?;
        let rest = self.param("rest")?;
        let base = if rest.is_none() {
            0.0
        } else if rest.is_instance_of::<PyString>() {
            if rest.extract::<String>()? != "keep" {
                return Err(Stop::Python);
            }
            self.pose.1
        } else {
            num(&rest)?
        };
        let mid = match arc {
            Some(a) => a.0 + base,
            None => base,
        };
        let rel = if dist < 1e-9 { mid } else { wrap(degrees(dx.atan2(dy)) - rotation) };
        let vel = if motor { num(&self.param("vel")?)? } else { 0.0 };
        let mut target_rel = rel + vel;
        if let Some(a) = arc {
            let off = wrap(target_rel - mid);
            if off.abs() > a.1 {
                target_rel = mid + a.1.copysign(off);
            }
        }
        let target_dist = dist.max(low).min(high);
        if (target_dist - dist).abs() < 1e-9 && wrap(target_rel - rel).abs() < 1e-9 {
            return Ok((0.0, 0.0, dist));
        }
        let heading = radians(rotation + target_rel);
        let ex = ax + target_dist * heading.sin() / aspect - cx;
        let ey = ay + target_dist * heading.cos() - cy;
        if hypot(ex * aspect, ey) < 1e-9 {
            return Ok((0.0, 0.0, dist));
        }
        Ok((ex, ey, dist))
    }

    fn spin(&self, origin: &Bound<'py, PyAny>) -> Out<Option<f64>> {
        let py = origin.py();
        if self.kind == "ball" {
            return Ok(None);
        }
        let rotation = num(&origin.getattr(intern!(py, "t"))?.getattr(intern!(py, "rotation"))?)?;
        if self.kind == "hinge" {
            let (_, _, _, _, _, dx, dy, dist) = self.geometry(origin)?;
            let rel = if dist > 1e-9 { wrap(degrees(dx.atan2(dy)) - rotation) } else { self.pose.1 };
            return Ok(Some(rotation + self.pose.2 + wrap(rel - self.pose.1)));
        }
        Ok(Some(rotation + self.pose.2))
    }
}

fn orient<'py>(edge: &Bound<'py, PyAny>) -> Out<bool> {
    let py = edge.py();
    let link = Link::read(edge)?;
    let origin = edge.getattr(intern!(py, "origin"))?;
    let angle = match link.spin(&origin)? {
        Some(a) => a,
        None => return Ok(false),
    };
    let comp = &link.f;
    let obj = comp.getattr(intern!(py, "obj"))?;
    let turn = wrap(angle - num(&link.ft.getattr(intern!(py, "rotation"))?)?);
    let spun = comp.getattr(intern!(py, "_spun"))?;
    let step = if spun.is_none() { 0.0 } else { wrap(angle - num(&spun)?) };
    let p = obj.getattr(intern!(py, "physics")).ok().filter(|p| !p.is_none());
    let mass = match &p {
        Some(p) if p.getattr(intern!(py, "dynamic"))?.is_truthy()? => Some(num(&p.getattr(intern!(py, "mass"))?)?),
        _ => None,
    };
    comp.setattr(intern!(py, "_spun"), PyFloat::new_bound(py, angle))?;
    if let (Some(p), Some(mass)) = (&p, mass) {
        let physical = link.param("physical")?.is_truthy()?;
        let want = if physical && step.abs() <= num(&p.getattr(intern!(py, "rprecision"))?)? * 4.0 {
            (step * mass).to_object(py)
        } else {
            0i64.to_object(py)
        };
        if p.getattr(intern!(py, "avel"))?.ne(&want)? {
            p.setattr(intern!(py, "avel"), want)?;
        }
    }
    if turn.abs() < 1e-6 {
        return Ok(false);
    }
    comp.call_method1(intern!(py, "_turn"), (angle,))?;
    Ok(true)
}

fn fix<'py>(comp: &Bound<'py, PyAny>, edge: &Bound<'py, PyAny>, near: &Bound<'py, PyAny>, far: &Bound<'py, PyAny>, motor: bool, strict: bool) -> Out<bool> {
    let py = comp.py();
    let link = Link::read(edge)?;
    let origin = edge.getattr(intern!(py, "origin"))?;
    let (ex, ey, dist) = link.error(&origin, motor)?;
    if strict {
        let durability = link.param("durability")?;
        if durability.is_truthy()? && dist > num(&durability)? {
            comp.call_method1(intern!(py, "_break"), (edge,))?;
            return Ok(false);
        }
    }
    let mut moved = false;
    if ex != 0.0 || ey != 0.0 {
        moved = comp.call_method1(intern!(py, "_shift"), (edge, near, far, ex, ey))?.is_truthy()?;
    }
    match orient(edge) {
        Ok(turned) => moved |= turned,
        Err(Stop::Python) => moved |= link.f.call_method1(intern!(py, "_orient"), (edge,))?.is_truthy()?,
        Err(e) => return Err(e),
    }
    Ok(moved)
}

#[pyfunction]
pub fn joint_fix<'py>(
    py: Python<'py>,
    comp: &Bound<'py, PyAny>,
    edge: &Bound<'py, PyAny>,
    near: &Bound<'py, PyAny>,
    far: &Bound<'py, PyAny>,
    motor: bool,
    strict: bool,
) -> PyResult<PyObject> {
    match fix(comp, edge, near, far, motor, strict) {
        Ok(v) => Ok(PyBool::new_bound(py, v).to_object(py)),
        Err(Stop::Python) => Ok(py.None()),
        Err(Stop::Raised(e)) => Err(e),
    }
}
