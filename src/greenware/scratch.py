"""Work directories for locally authored programs and bundle publication."""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path


def _restricted_windows_process() -> bool:
    if os.name != "nt":
        return False
    import ctypes

    # GetCurrentProcessToken() is the Windows pseudo-handle -4.
    return bool(ctypes.windll.advapi32.IsTokenRestricted(ctypes.c_void_p(-4)))


@contextmanager
def scratch_directory(prefix: str, *, parent: Path | None = None, program: Path | None = None,
                      ignore_cleanup_errors: bool = False):
    """Keep normal tempfile isolation except under a restricted Windows process token.

    Python's 0700 ACL can exclude the very sandbox SID that created the folder.
    In that case use the same inherited permissions as other files in the target
    directory. Never change the parent ACL or reuse a pre-existing directory.
    """
    restricted = _restricted_windows_process()
    local = parent
    if restricted and program is not None:
        from greenware.ops.revisions import workspace_of

        # Never inherit permissions from an arbitrary system temporary folder.
        local = workspace_of(program)
    if not restricted or local is None:
        with tempfile.TemporaryDirectory(prefix=prefix, dir=parent, ignore_cleanup_errors=ignore_cleanup_errors) as tmp:
            yield Path(tmp)
        return
    directory = local / (prefix + uuid.uuid4().hex)
    directory.mkdir()
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=ignore_cleanup_errors)
