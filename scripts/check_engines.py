"""Keep the checkout's selected editors when an engine check enters a new workspace.

The engine stage reuses Unreal for eligible asset imports (src/greenware/matrix/warm.py). Set
GREENWARE_WARM_EDITORS=0 before running it to start every editor cold, as `greenware matrix` always does."""
import os
import sys

from greenware.errors import GreenwareError
from greenware.matrix.engines import ENGINES, engine_path


DEFAULT = (*ENGINES, "roblox") if sys.platform == "win32" else ENGINES


def pin_engines(selected=DEFAULT) -> None:
    for engine in selected:
        variable = "GREENWARE_CHROME" if engine == "three" else "GREENWARE_" + engine.upper()
        if engine == "roblox":
            from greenware.ops.roblox_studio_path import studio_path

            path = studio_path()
        else:
            path = engine_path(engine)
        os.environ[variable] = str(path.absolute())


def warm_editors() -> bool:
    """Let this process's own engine jobs use warm editors, unless GREENWARE_WARM_EDITORS is "0"."""
    from greenware.matrix import warm

    if os.environ.get(warm.ENV) == "0":
        return False
    os.environ[warm.ENV] = str(os.getpid())
    return True


if __name__ == "__main__":
    import pytest

    from greenware.matrix import warm

    selected, *options = sys.argv[1:]
    try:
        pin_engines(DEFAULT if selected == "all" else selected.split(","))
    except GreenwareError as exc:
        raise SystemExit(f"{exc}\n{exc.next}") from None
    warm_editors()
    try:
        code = pytest.main(options)
    finally:
        warm.close_all()
    raise SystemExit(code)
