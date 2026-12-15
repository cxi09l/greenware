//! Sample projected triangles for the calibration search only. Keep the
//! reference's exact order of operations at half-cell boundaries.
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

#[derive(Clone, Copy)]
struct Axis {
    origin: f64,
    step: f64,
    count: usize,
}

impl Axis {
    /// Half-open range of cells whose centres are inside the closed interval.
    fn cells(self, left: f64, right: f64) -> std::ops::Range<usize> {
        let first = ((left - self.origin) / self.step - 0.5).ceil();
        let last = ((right - self.origin) / self.step - 0.5).floor();
        (first.max(0.) as usize)..((last.min((self.count - 1) as f64) + 1.) as usize)
    }
}

fn scan(faces: Vec<[f64; 6]>, x: Axis, y: Axis) -> Option<Vec<i64>> {
    let mut rows = vec![Vec::<(u32, u32)>::new(); y.count];
    // Large views keep the existing Python path. This is a bound on scratch
    // space for this optimization, never a budget for the asset.
    let mut remaining = 1usize << 22;
    for [ax, ay, bx, by, cx, cy] in faces {
        if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) == 0. {
            continue;
        }
        let range = y.cells(ay.min(by).min(cy), ay.max(by).max(cy));
        remaining = remaining.checked_sub(range.len())?;
        for row in range {
            let centre = y.origin + (row as f64 + 0.5) * y.step;
            let (mut left, mut right) = (f64::INFINITY, f64::NEG_INFINITY);
            for (u, v, p, q) in [(ax, ay, bx, by), (bx, by, cx, cy), (cx, cy, ax, ay)] {
                // Horizontal edges are covered at both ends by the other two.
                if v == q || centre < v.min(q) || centre > v.max(q) {
                    continue;
                }
                let at = u + (centre - v) * (p - u) / (q - v);
                left = left.min(at);
                right = right.max(at);
            }
            if left <= right {
                let cols = x.cells(left, right);
                if !cols.is_empty() {
                    rows[row].push((cols.start as u32, cols.end as u32));
                }
            }
        }
    }
    let mut counts = Vec::with_capacity(rows.len());
    for mut runs in rows {
        runs.sort_unstable();
        let (mut total, mut reach) = (0, 0);
        for (start, end) in runs {
            total += end.saturating_sub(start.max(reach));
            reach = reach.max(end);
        }
        counts.push(i64::from(total));
    }
    Some(counts)
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub(crate) fn grid_counts(
    py: Python<'_>,
    triangles: PyBuffer<f64>,
    x0: f64,
    nx: usize,
    hx: f64,
    y0: f64,
    ny: usize,
    hy: f64,
    output: PyBuffer<i64>,
) -> PyResult<bool> {
    let shape = triangles.shape();
    if shape.len() != 3 || shape[1..] != [3, 2] || output.shape() != [ny] {
        return Err(PyValueError::new_err(
            "expected (n, 3, 2) faces and one count per row",
        ));
    }
    if nx == 0
        || ny == 0
        || !(hx > 0. && hy > 0.)
        || ![x0, y0, hx, hy].iter().all(|v| v.is_finite())
    {
        return Err(PyValueError::new_err(
            "expected a finite grid with positive steps and sizes",
        ));
    }
    if output.readonly() || !output.is_c_contiguous() {
        return Err(PyValueError::new_err(
            "row counts must be writable and contiguous",
        ));
    }
    if shape[0] > 1 << 20
        || nx > 1 << 30
        || ny > 1 << 18
        || [x0, y0, hx, hy].iter().any(|v| v.abs() > 1.0e8)
        || hx.min(hy) < 1.0e-8
    {
        return Ok(false);
    }
    // No Python buffer is borrowed across detach. Copy just the projected
    // coordinates, and leave the destination untouched on a fallback.
    let mut faces = Vec::with_capacity(shape[0]);
    let data = triangles
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("triangle input must be contiguous"))?;
    for row in data.chunks_exact(6) {
        let face: [f64; 6] = std::array::from_fn(|i| row[i].get());
        if !face.iter().all(|v| v.abs() <= 1.0e8) {
            return Ok(false);
        }
        faces.push(face);
    }
    let x = Axis {
        origin: x0,
        step: hx,
        count: nx,
    };
    let y = Axis {
        origin: y0,
        step: hy,
        count: ny,
    };
    let Some(counts) = py.detach(move || scan(faces, x, y)) else {
        return Ok(false);
    };
    let dest = output
        .as_mut_slice(py)
        .ok_or_else(|| PyValueError::new_err("row counts must be writable and contiguous"))?;
    for (cell, count) in dest.iter().zip(counts) {
        cell.set(count);
    }
    Ok(true)
}
