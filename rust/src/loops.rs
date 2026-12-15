use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::cell::Cell;

#[inline]
fn cross(o: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 {
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
}

// The caller owns the output and holds the GIL for the life of both buffer views.
#[pyfunction]
pub(crate) fn triangulate_cap(
    py: Python<'_>,
    points: PyBuffer<f64>,
    result: PyBuffer<i64>,
) -> PyResult<u8> {
    let shape = points.shape();
    if shape.len() != 2 || shape[1] != 2 || shape[0] < 4 || result.shape() != [shape[0] - 2, 3] {
        return Err(PyValueError::new_err(
            "expected a cap and its triangle buffer",
        ));
    }
    let source = points
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("cap input must be contiguous"))?;
    let output = result
        .as_mut_slice(py)
        .ok_or_else(|| PyValueError::new_err("cap output must be writable and contiguous"))?;
    let poly: Vec<[f64; 2]> = source
        .chunks_exact(2)
        .map(|p| [p[0].get(), p[1].get()])
        .collect();
    // Preserve NumPy's warnings and non-finite comparisons for arbitrary inputs.
    if poly
        .iter()
        .flatten()
        .any(|v| !v.is_finite() || v.abs() > 1e150)
    {
        return Ok(2);
    }
    let mut indices: Vec<_> = (0..poly.len()).collect();
    for triangle in output.chunks_exact(3) {
        if indices.len() == 3 {
            store_triangle(triangle, [indices[0], indices[1], indices[2]]);
            break;
        }
        let len = indices.len();
        let Some((position, ear)) = (0..len).find_map(|k| {
            let corners = [
                indices[(k + len - 1) % len],
                indices[k],
                indices[(k + 1) % len],
            ];
            let [a, b, c] = corners.map(|index| poly[index]);
            if cross(a, b, c) <= 1e-15 {
                return None;
            }
            let occupied = indices.iter().any(|&j| {
                !corners.contains(&j)
                    && cross(a, b, poly[j]) >= 0.0
                    && cross(b, c, poly[j]) >= 0.0
                    && cross(c, a, poly[j]) >= 0.0
            });
            (!occupied).then_some((k, corners))
        }) else {
            return Ok(1);
        };
        store_triangle(triangle, ear);
        indices.remove(position);
    }
    Ok(0)
}

fn store_triangle(output: &[Cell<i64>], indices: [usize; 3]) {
    for (target, index) in output.iter().zip(indices) {
        target.set(index as i64);
    }
}

#[pyfunction]
pub(crate) fn flush_candidate_pairs(
    py: Python<'_>,
    boxes: PyBuffer<f64>,
    tolerance: f64,
) -> PyResult<Vec<[usize; 2]>> {
    let shape = boxes.shape();
    if shape.len() != 2 || shape[1] != 6 {
        return Err(PyValueError::new_err("expected bounds of shape (n, 6)"));
    }
    let source = boxes
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("part bounds must be contiguous"))?;
    let mut pairs = Vec::new();
    let bounds: Vec<[f64; 6]> = source
        .chunks_exact(6)
        .map(|b| std::array::from_fn(|i| b[i].get()))
        .collect();
    for (a, lo_hi_a) in bounds.iter().enumerate() {
        for (b, lo_hi_b) in bounds.iter().enumerate().skip(a + 1) {
            if lo_hi_b[0] > lo_hi_a[3] + tolerance {
                break;
            }
            if lo_hi_b[1] > lo_hi_a[4] + tolerance
                || lo_hi_a[1] > lo_hi_b[4] + tolerance
                || lo_hi_b[2] > lo_hi_a[5] + tolerance
                || lo_hi_a[2] > lo_hi_b[5] + tolerance
            {
                continue;
            }
            pairs.push([a, b]);
        }
    }
    Ok(pairs)
}
