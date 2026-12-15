# Curved UV charts on Apple silicon

The optional unwrap extra uses xatlas. A prebuilt xatlas 0.0.11 wheel on Apple silicon
can place seams differently from Windows and Linux x86-64. For example, two curved rail
charts in the shelter fixture assigned different triangles on that wheel. Rounding the
coordinates would leave the different seams in place.

If a project needs the same charts across those machines, build the locked dependency
once on a Mac with the Apple C++ tools. From the checkout, run the following commands
in Terminal. They apply to the checkout environment only.

```sh
CXXFLAGS=-ffp-contract=off uv sync --locked --python 3.13 --all-extras --all-groups \
  --no-binary-package xatlas --reinstall-package xatlas
uv run --no-sync python scripts/one_at_a_time.py --shared \
  .venv/bin/python -m pytest -q tests/test_unwrap.py::test_the_stored_uvs_are_the_ones_both_machines_gave
```

The flag keeps multiply and add as separate operations. This build reproduced the
pinned shelter, far-level and building digests on macOS arm64 with Python 3.13,
NumPy 2.5.5 and xatlas 0.0.11. Keep the same build when
revising a project. Replacing xatlas or recreating the environment can change the
result, so repeat the check before regenerating published assets.

The base install needs no xatlas compiler. If you cannot rebuild xatlas, keep UV
generation on one machine and pass the finished bundle to the other machines.
