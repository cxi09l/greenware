"""Keep the checkout's selected editors when an engine check enters a new workspace."""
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


if __name__ == "__main__":
    import pytest

    selected, *options = sys.argv[1:]
    try:
        pin_engines(DEFAULT if selected == "all" else selected.split(","))
    except GreenwareError as exc:
        raise SystemExit(f"{exc}\n{exc.next}") from None
    raise SystemExit(pytest.main(options))
