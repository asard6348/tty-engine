use std::f64::consts::PI;

const ZIGZAG: [usize; 64] = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
];
const LIMIT: usize = 1 << 26;

struct Bits<'a> {
    d: &'a [u8],
    p: usize,
    buf: u64,
    n: u32,
}

impl<'a> Bits<'a> {
    fn new(d: &'a [u8]) -> Self {
        Bits { d, p: 0, buf: 0, n: 0 }
    }

    fn fill(&mut self, k: u32) {
        while self.n < k {
            let byte = self.d.get(self.p).copied().unwrap_or(0);
            self.buf = (self.buf << 8) | u64::from(byte);
            self.p = self.p.saturating_add(1);
            self.n += 8;
        }
    }

    fn huff(&mut self, lut: &[u32]) -> Option<u32> {
        self.fill(16);
        let v = *lut.get(((self.buf >> (self.n - 16)) & 0xFFFF) as usize)?;
        if v == 0 {
            return None;
        }
        self.n -= v >> 8;
        self.buf &= (1u64 << self.n) - 1;
        Some(v & 255)
    }

    fn bits(&mut self, k: u32) -> Option<i32> {
        if k == 0 {
            return Some(0);
        }
        if k > 16 {
            return None;
        }
        self.fill(k);
        self.n -= k;
        let v = self.buf >> self.n;
        self.buf &= (1u64 << self.n) - 1;
        Some(v as i32)
    }

    fn signed(&mut self, t: u32) -> Option<i32> {
        if t == 0 {
            return None;
        }
        let v = self.bits(t)?;
        Some(if v >= 1 << (t - 1) { v } else { v - (1 << t) + 1 })
    }
}

fn lut(counts: &[u8], symbols: &[u8]) -> Option<Vec<u32>> {
    let mut out = vec![0u32; 65536];
    let mut code = 0usize;
    let mut k = 0;
    for length in 1..=16usize {
        for _ in 0..*counts.get(length - 1)? {
            let span = 1usize << (16 - length);
            let start = code.checked_mul(span)?;
            let value = ((length as u32) << 8) | u32::from(*symbols.get(k)?);
            out.get_mut(start..start.checked_add(span)?)?.fill(value);
            code += 1;
            k += 1;
        }
        code <<= 1;
    }
    Some(out)
}

struct Component {
    id: u8,
    h: usize,
    v: usize,
    tq: u8,
    bw: usize,
    bh: usize,
    pred: i32,
    coef: Vec<i16>,
}

#[derive(Clone, Copy)]
struct Scan {
    ss: usize,
    se: usize,
    ah: u8,
    al: u8,
    progressive: bool,
}

fn store(slot: &mut i16, value: i32) -> Option<()> {
    if value < i32::from(i16::MIN) || value > i32::from(i16::MAX) {
        return None;
    }
    *slot = value as i16;
    Some(())
}

fn correct(bits: &mut Bits, slot: &mut i16, p1: i32, m1: i32) -> Option<()> {
    let c = i32::from(*slot);
    if bits.bits(1)? != 0 && c & p1 == 0 {
        store(slot, if c >= 0 { c + p1 } else { c + m1 })?;
    }
    Some(())
}

fn refine(bits: &mut Bits, table: &[u32], block: &mut [i16], scan: Scan, mut eobrun: i32) -> Option<i32> {
    let p1 = 1i32 << scan.al;
    let m1 = -1i32 << scan.al;
    let mut k = scan.ss;
    if eobrun == 0 {
        while k <= scan.se {
            let rs = bits.huff(table)?;
            let mut r = (rs >> 4) as i32;
            let mut s = (rs & 15) as i32;
            if s != 0 {
                s = if bits.bits(1)? != 0 { p1 } else { m1 };
            } else if r != 15 {
                eobrun = 1 << r;
                if r != 0 {
                    eobrun += bits.bits(r as u32)?;
                }
                break;
            }
            while k <= scan.se {
                let slot = block.get_mut(*ZIGZAG.get(k)?)?;
                if *slot != 0 {
                    correct(bits, slot, p1, m1)?;
                } else {
                    r -= 1;
                    if r < 0 {
                        break;
                    }
                }
                k += 1;
            }
            if s != 0 && k <= 63 {
                store(block.get_mut(ZIGZAG[k])?, s)?;
            }
            k += 1;
        }
    }
    if eobrun > 0 {
        while k <= scan.se {
            let slot = block.get_mut(*ZIGZAG.get(k)?)?;
            if *slot != 0 {
                correct(bits, slot, p1, m1)?;
            }
            k += 1;
        }
        eobrun -= 1;
    }
    Some(eobrun)
}

type Table<'a> = Option<&'a [u32]>;

#[allow(clippy::too_many_arguments)]
fn decode_block(
    bits: &mut Bits,
    block: &mut [i16],
    state: &mut i32,
    pred: &mut i32,
    dc: Table,
    ac: Table,
    scan: Scan,
) -> Option<()> {
    if !scan.progressive {
        let t = bits.huff(dc?)?;
        if t != 0 {
            *pred = pred.checked_add(bits.signed(t)?)?;
        }
        store(&mut block[0], *pred)?;
        let ac = ac?;
        let mut k = 1usize;
        while k < 64 {
            let rs = bits.huff(ac)?;
            let r = (rs >> 4) as usize;
            let s = rs & 15;
            if s == 0 {
                if r != 15 {
                    break;
                }
                k += 16;
                continue;
            }
            k += r;
            if k > 63 {
                break;
            }
            let value = bits.signed(s)?;
            store(&mut block[ZIGZAG[k]], value)?;
            k += 1;
        }
        return Some(());
    }
    if scan.ss == 0 {
        if scan.ah == 0 {
            let t = bits.huff(dc?)?;
            if t != 0 {
                *pred = pred.checked_add(bits.signed(t)?)?;
            }
            store(&mut block[0], pred.checked_mul(1 << scan.al)?)?;
        } else if bits.bits(1)? != 0 {
            let value = i32::from(block[0]) | (1 << scan.al);
            store(&mut block[0], value)?;
        }
        return Some(());
    }
    if scan.ah != 0 {
        *state = refine(bits, ac?, block, scan, *state)?;
        return Some(());
    }
    if *state > 0 {
        *state -= 1;
        return Some(());
    }
    let mut k = scan.ss;
    while k <= scan.se {
        let rs = bits.huff(ac?)?;
        let r = (rs >> 4) as usize;
        let s = rs & 15;
        if s == 0 {
            if r < 15 {
                *state = (1 << r) - 1;
                if r != 0 {
                    *state += bits.bits(r as u32)?;
                }
                break;
            }
            k += 16;
            continue;
        }
        k += r;
        if k > 63 {
            break;
        }
        let value = bits.signed(s)?.checked_mul(1 << scan.al)?;
        store(&mut block[ZIGZAG[k]], value)?;
        k += 1;
    }
    Some(())
}

struct Frame {
    w: usize,
    h: usize,
    hmax: usize,
    vmax: usize,
    mcux: usize,
    mcuy: usize,
}

fn segments(entropy: &[u8]) -> Vec<Vec<u8>> {
    let mut out = vec![Vec::new()];
    let mut i = 0;
    while i < entropy.len() {
        let byte = entropy[i];
        let next = entropy.get(i + 1).copied();
        match next {
            Some(0xD0..=0xD7) if byte == 0xFF => {
                out.push(Vec::new());
                i += 2;
            }
            _ => {
                if let Some(last) = out.last_mut() {
                    last.push(byte);
                }
                i += if byte == 0xFF && next == Some(0) { 2 } else { 1 };
            }
        }
    }
    out
}

fn decode_scan(
    entropy: &[u8],
    sel: &[(usize, Table, Table)],
    scan: Scan,
    comps: &mut [Component],
    frame: &Frame,
    restart: usize,
) -> Option<()> {
    let segments = segments(entropy);
    let mut cols = 0;
    let total = if sel.len() == 1 {
        let c = comps.get(sel[0].0)?;
        let cw = (frame.w * c.h + frame.hmax - 1) / frame.hmax;
        let ch = (frame.h * c.v + frame.vmax - 1) / frame.vmax;
        cols = (cw + 7) / 8;
        cols * ((ch + 7) / 8)
    } else {
        frame.mcux * frame.mcuy
    };
    let mut state = 0;
    let mut seg = 0;
    let mut bits = Bits::new(&segments[0]);
    for &(c, _, _) in sel {
        comps.get_mut(c)?.pred = 0;
    }
    for m in 0..total {
        if restart != 0 && m != 0 && m % restart == 0 {
            seg += 1;
            bits = Bits::new(segments.get(seg).map(Vec::as_slice).unwrap_or(&[]));
            state = 0;
            for &(c, _, _) in sel {
                comps.get_mut(c)?.pred = 0;
            }
        }
        if sel.len() == 1 {
            let (c, dc, ac) = sel[0];
            let c = comps.get_mut(c)?;
            let base = (m / cols * c.bw + m % cols) * 64;
            let block = c.coef.get_mut(base..base + 64)?;
            decode_block(&mut bits, block, &mut state, &mut c.pred, dc, ac, scan)?;
        } else {
            let (my, mx) = (m / frame.mcux, m % frame.mcux);
            for &(c, dc, ac) in sel {
                let c = comps.get_mut(c)?;
                for v in 0..c.v {
                    for h in 0..c.h {
                        let base = ((my * c.v + v) * c.bw + mx * c.h + h) * 64;
                        let block = c.coef.get_mut(base..base + 64)?;
                        decode_block(&mut bits, block, &mut state, &mut c.pred, dc, ac, scan)?;
                    }
                }
            }
        }
    }
    Some(())
}

fn plane(c: &Component, q: &[i32; 64]) -> Vec<u8> {
    let mut idct = [[0.0f64; 8]; 8];
    for (x, row) in idct.iter_mut().enumerate() {
        for (u, value) in row.iter_mut().enumerate() {
            let scale = if u == 0 { 1.0 / 2.0f64.sqrt() } else { 1.0 };
            *value = scale / 2.0 * (((2 * x + 1) * u) as f64 * PI / 16.0).cos();
        }
    }
    let pw = c.bw * 8;
    let mut out = vec![0u8; pw * c.bh * 8];
    for by in 0..c.bh {
        for bx in 0..c.bw {
            let base = (by * c.bw + bx) * 64;
            let blk = &c.coef[base..base + 64];
            let mut o = by * 8 * pw + bx * 8;
            if blk[1..].iter().all(|&a| a == 0) {
                let flat = (f64::from(i32::from(blk[0]).wrapping_mul(q[0])) / 8.0 + 128.5) as i64;
                let value = flat.clamp(0, 255) as u8;
                for _ in 0..8 {
                    out[o..o + 8].fill(value);
                    o += pw;
                }
                continue;
            }
            let mut acc = [0.0f64; 64];
            for v in 0..8 {
                let mut r = [0i32; 8];
                for u in 0..8 {
                    r[u] = i32::from(blk[v * 8 + u]).wrapping_mul(q[v * 8 + u]);
                }
                if r.iter().all(|&a| a == 0) {
                    continue;
                }
                let mut row = [0.0f64; 8];
                for u in 0..8 {
                    if r[u] != 0 {
                        let f = f64::from(r[u]);
                        for x in 0..8 {
                            row[x] += idct[x][u] * f;
                        }
                    }
                }
                for y in 0..8 {
                    for x in 0..8 {
                        acc[y * 8 + x] += idct[y][v] * row[x];
                    }
                }
            }
            for y in 0..8 {
                for x in 0..8 {
                    out[o + x] = ((acc[y * 8 + x] + 128.5) as i64).clamp(0, 255) as u8;
                }
                o += pw;
            }
        }
    }
    out
}

fn clip(value: i32) -> u8 {
    value.clamp(0, 255) as u8
}

pub fn decode(data: &[u8]) -> Option<(usize, usize, Vec<u8>)> {
    let mut qts: [Option<[i32; 64]>; 16] = [None; 16];
    let mut dcs: [Option<Vec<u32>>; 16] = Default::default();
    let mut acs: [Option<Vec<u32>>; 16] = Default::default();
    let mut frame: Option<Frame> = None;
    let mut comps: Vec<Component> = Vec::new();
    let mut restart = 0;
    let mut progressive = false;
    let mut adobe = None;
    let mut pos = 2;
    while pos + 4 <= data.len() {
        if data[pos] != 0xFF {
            pos += 1;
            continue;
        }
        let marker = data[pos + 1];
        if marker == 0xFF {
            pos += 1;
            continue;
        }
        if matches!(marker, 0xD8 | 0x01 | 0xD0..=0xD7) {
            pos += 2;
            continue;
        }
        if marker == 0xD9 {
            break;
        }
        let length = usize::from(u16::from_be_bytes([data[pos + 2], data[pos + 3]]));
        let start = pos + 4;
        let end = (pos + 2 + length).min(data.len());
        let seg: &[u8] = if end > start { &data[start..end] } else { &[] };
        pos += 2 + length;
        match marker {
            0xDB => {
                let mut i = 0;
                while i < seg.len() {
                    let (pq, tq) = (seg[i] >> 4, usize::from(seg[i] & 15));
                    i += 1;
                    let size = if pq != 0 { 128 } else { 64 };
                    let vals = seg.get(i..i + size)?;
                    i += size;
                    let mut q = [0i32; 64];
                    for k in 0..64 {
                        q[ZIGZAG[k]] = if pq != 0 {
                            i32::from(u16::from_be_bytes([vals[2 * k], vals[2 * k + 1]]))
                        } else {
                            i32::from(vals[k])
                        };
                    }
                    qts[tq] = Some(q);
                }
            }
            0xC4 => {
                let mut i = 0;
                while i < seg.len() {
                    let (tc, th) = (seg[i] >> 4, usize::from(seg[i] & 15));
                    let counts = seg.get(i + 1..i + 17)?;
                    let n: usize = counts.iter().map(|&c| usize::from(c)).sum();
                    let table = lut(counts, seg.get(i + 17..i + 17 + n)?)?;
                    if tc != 0 {
                        acs[th] = Some(table);
                    } else {
                        dcs[th] = Some(table);
                    }
                    i += 17 + n;
                }
            }
            0xC0..=0xC2 => {
                progressive = marker == 0xC2;
                let head = seg.get(..6)?;
                if head[0] != 8 {
                    return None;
                }
                let h = usize::from(u16::from_be_bytes([head[1], head[2]]));
                let w = usize::from(u16::from_be_bytes([head[3], head[4]]));
                let n = usize::from(head[5]);
                if (n != 1 && n != 3) || w == 0 || h == 0 || w * h > LIMIT {
                    return None;
                }
                comps = Vec::new();
                for k in 0..n {
                    let part = seg.get(6 + k * 3..9 + k * 3)?;
                    let (ch, cv) = (usize::from(part[1] >> 4), usize::from(part[1] & 15));
                    if !(1..=4).contains(&ch) || !(1..=4).contains(&cv) {
                        return None;
                    }
                    comps.push(Component { id: part[0], h: ch, v: cv, tq: part[2], bw: 0, bh: 0, pred: 0, coef: Vec::new() });
                }
                let hmax = comps.iter().map(|c| c.h).max()?;
                let vmax = comps.iter().map(|c| c.v).max()?;
                let mcux = (w + 8 * hmax - 1) / (8 * hmax);
                let mcuy = (h + 8 * vmax - 1) / (8 * vmax);
                for c in &mut comps {
                    c.bw = mcux * c.h;
                    c.bh = mcuy * c.v;
                    let size = c.bw * c.bh * 64;
                    if size > 2 * LIMIT {
                        return None;
                    }
                    c.coef = vec![0; size];
                }
                frame = Some(Frame { w, h, hmax, vmax, mcux, mcuy });
            }
            0xC3 | 0xC5 | 0xC6 | 0xC7 | 0xC9 | 0xCA | 0xCB | 0xCD | 0xCE | 0xCF => return None,
            0xDD => {
                let part = seg.get(..2)?;
                restart = usize::from(u16::from_be_bytes([part[0], part[1]]));
            }
            0xEE if seg.starts_with(b"Adobe") => adobe = Some(*seg.get(11)?),
            0xDA => {
                let frame = frame.as_ref()?;
                let ns = usize::from(*seg.first()?);
                let mut sel: Vec<(usize, Table, Table)> = Vec::new();
                for k in 0..ns {
                    let part = seg.get(1 + k * 2..3 + k * 2)?;
                    let c = comps.iter().position(|c| c.id == part[0])?;
                    let dc = dcs.get(usize::from(part[1] >> 4)).and_then(|t| t.as_deref());
                    let ac = acs[usize::from(part[1] & 15)].as_deref();
                    sel.push((c, dc, ac));
                }
                let tail = seg.get(1 + ns * 2..4 + ns * 2)?;
                let scan = Scan {
                    ss: usize::from(tail[0]),
                    se: usize::from(tail[1]),
                    ah: tail[2] >> 4,
                    al: tail[2] & 15,
                    progressive,
                };
                if sel.is_empty() || (progressive && (scan.ss > 63 || scan.se > 63)) {
                    return None;
                }
                let mut stop = pos;
                loop {
                    match (data.get(stop), data.get(stop + 1)) {
                        (Some(0xFF), Some(0x01..=0xCF | 0xD8..=0xFE)) => break,
                        (Some(_), Some(_)) => stop += 1,
                        _ => {
                            stop = data.len();
                            break;
                        }
                    }
                }
                let entropy = data.get(pos..stop).unwrap_or(&[]);
                decode_scan(entropy, &sel, scan, &mut comps, frame, restart)?;
                pos = stop;
            }
            _ => {}
        }
    }
    let frame = frame?;
    let (w, h) = (frame.w, frame.h);
    let mut planes = Vec::new();
    for c in &mut comps {
        let q = (*qts.get(usize::from(c.tq))?)?;
        let pixels = plane(c, &q);
        let xmap: Vec<usize> = (0..w).map(|x| x * c.h / frame.hmax).collect();
        planes.push((pixels, c.bw * 8, xmap, c.v));
        c.coef = Vec::new();
    }
    let rgb = comps.len() == 3 && (adobe == Some(0) || comps.iter().map(|c| c.id).eq([82u8, 71, 66].iter().copied()));
    let cr_r: Vec<i32> = (0..256).map(|i| (1.402 * f64::from(i - 128)).round() as i32).collect();
    let cb_b: Vec<i32> = (0..256).map(|i| (1.772 * f64::from(i - 128)).round() as i32).collect();
    let cr_g: Vec<f64> = (0..256).map(|i| -0.714136 * f64::from(i - 128)).collect();
    let cb_g: Vec<f64> = (0..256).map(|i| -0.344136 * f64::from(i - 128)).collect();
    let mut out = vec![255u8; w * h * 4];
    for (y, line) in out.chunks_exact_mut(w * 4).enumerate() {
        let rows: Vec<(&[u8], &[usize])> = planes
            .iter()
            .map(|(pixels, pw, xmap, v)| {
                let o = y * v / frame.vmax * pw;
                (&pixels[o..o + pw], xmap.as_slice())
            })
            .collect();
        for (x, pixel) in line.chunks_exact_mut(4).enumerate() {
            let at = |n: usize| rows[n].0[rows[n].1[x]];
            if rows.len() == 1 {
                pixel[..3].fill(at(0));
            } else if rgb {
                pixel[0] = at(0);
                pixel[1] = at(1);
                pixel[2] = at(2);
            } else {
                let (yy, cb, cr) = (i32::from(at(0)), usize::from(at(1)), usize::from(at(2)));
                pixel[0] = clip(yy + cr_r[cr]);
                pixel[1] = clip((f64::from(yy) + cb_g[cb] + cr_g[cr] + 0.5) as i32);
                pixel[2] = clip(yy + cb_b[cb]);
            }
        }
    }
    Some((w, h, out))
}
