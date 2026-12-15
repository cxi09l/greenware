use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

mod cover;
mod loops;
mod order;

#[pyfunction]
fn reverse_winding(py: Python<'_>, indices: PyBuffer<u32>, result: PyBuffer<u32>) -> PyResult<()> {
    let shape = indices.shape();
    if shape.len() != 2 || shape[1] != 3 || shape != result.shape() {
        return Err(PyValueError::new_err(
            "expected matching triangle buffers of shape (n, 3)",
        ));
    }
    let source = indices
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("triangle input must be contiguous"))?;
    let output = result
        .as_mut_slice(py)
        .ok_or_else(|| PyValueError::new_err("triangle output must be writable and contiguous"))?;

    // No Python calls during these buffer reads/writes, and keep the GIL while borrowing them.
    for (input, target) in source.chunks_exact(3).zip(output.chunks_exact(3)) {
        let [a, b, c] = [input[0].get(), input[1].get(), input[2].get()];
        target[0].set(a);
        target[1].set(c);
        target[2].set(b);
    }
    Ok(())
}

#[pymodule(gil_used = true)]
fn _native_core(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(reverse_winding, module)?)?;
    module.add_function(wrap_pyfunction!(cover::grid_counts, module)?)?;
    module.add_function(wrap_pyfunction!(loops::triangulate_cap, module)?)?;
    module.add_function(wrap_pyfunction!(loops::flush_candidate_pairs, module)?)?;
    module.add_function(wrap_pyfunction!(order::meshopt_order, module)?)?;
    module.add_function(wrap_pyfunction!(order::meshopt_run, module)?)?;
    Ok(())
}
