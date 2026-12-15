//! Verify meshoptimizer's triangle stream and build the first-use remap for every vertex channel.
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashMap;

const CACHE: usize = 16;
const INVALID: &str = "expected a permutation of oriented triangles";

// The local Node runtime hosts upstream WebAssembly. Embed the binding in the wheel.
// PyO3 uses the host's subprocess supervision to drain both pipes and reap a timed-out worker.
const DRIVER: &str = include_str!("../../src/greenware/levels/meshopt.mjs");

#[pyfunction]
pub(crate) fn meshopt_run(
    py: Python<'_>,
    node: &str,
    request: &Bound<'_, pyo3::types::PyBytes>,
    env: &Bound<'_, pyo3::types::PyDict>,
) -> PyResult<Py<pyo3::types::PyBytes>> {
    let process = py.import("subprocess")?;
    let options = pyo3::types::PyDict::new(py);
    options.set_item("input", request)?;
    options.set_item("env", env)?;
    options.set_item("stdout", process.getattr("PIPE")?)?;
    options.set_item("stderr", process.getattr("DEVNULL")?)?;
    options.set_item("timeout", 90)?;
    if cfg!(windows) {
        options.set_item("creationflags", process.getattr("CREATE_NO_WINDOW")?)?;
    }
    let command = [node, "--input-type=module", "--eval", DRIVER];
    let worker = process.getattr("run")?.call((command,), Some(&options))?;
    if worker.getattr("returncode")?.extract::<i32>()? != 0 {
        return Ok(pyo3::types::PyBytes::new(py, &[]).unbind());
    }
    Ok(worker.getattr("stdout")?.extract()?)
}

fn misses(indices: &[u32]) -> u32 {
    let mut cache = Vec::with_capacity(CACHE);
    let mut count = 0;
    for &id in indices {
        if let Some(pos) = cache.iter().position(|&v| v == id) {
            cache.remove(pos);
        } else {
            count += 1;
            if cache.len() == CACHE {
                cache.remove(0);
            }
        }
        cache.push(id);
    }
    count
}

#[pyfunction]
pub(crate) fn meshopt_order(
    py: Python<'_>,
    before: PyBuffer<u32>,
    candidate: PyBuffer<u32>,
) -> PyResult<Vec<u32>> {
    if before.shape().len() != 2
        || before.shape()[1] != 3
        || candidate.shape() != before.shape()
        || before.item_count() > u32::MAX as usize
    {
        return Err(PyValueError::new_err(INVALID));
    }
    let source = before.to_vec(py)?;
    let ordered = candidate.to_vec(py)?;
    // Duplicates count. In particular, a reversed triangle is not a cache optimization.
    let mut counts = HashMap::new();
    for tri in source.chunks_exact(3) {
        *counts.entry(tri).or_insert(0u32) += 1;
    }
    for tri in ordered.chunks_exact(3) {
        match counts.get_mut(tri) {
            Some(n) if *n > 0 => *n -= 1,
            _ => return Err(PyValueError::new_err(INVALID)),
        }
    }
    drop(counts);

    let (plain, improved) = (misses(&source), misses(&ordered));
    let mut result = vec![plain, improved, 0];
    let mut slots = HashMap::new();
    let mut stream = Vec::with_capacity(source.len());
    let chosen = if improved <= plain { ordered } else { source };
    for id in chosen {
        let slot = slots.entry(id).or_insert_with(|| {
            result.push(id);
            let slot = result[2];
            result[2] += 1;
            slot
        });
        stream.push(*slot);
    }
    result.append(&mut stream);
    Ok(result)
}
