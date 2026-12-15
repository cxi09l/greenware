"""Engine files supplied by a checkout or the installed Greenware wheel."""
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


@lru_cache(maxsize=1)
def _unpack():
    directory = TemporaryDirectory(prefix="greenware-engines-", ignore_cleanup_errors=True)
    with ZipFile(Path(__file__).with_name("engine-resources.zip")) as archive:
        archive.extractall(directory.name)
    return directory


def packaged_root() -> Path:
    return Path(_unpack().name)
