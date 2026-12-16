"""Run one command under this machine's drawing lock, so GPU and engine jobs do not crowd each other.

    python scripts/one_at_a_time.py <command> [arguments...]            the machine to itself
    python scripts/one_at_a_time.py --shared <command> [arguments...]   beside up to three other small jobs
    python scripts/one_at_a_time.py --greenware <operation> [arguments...]   queue just one CLI call
    python scripts/one_at_a_time.py --probe                          check ticket access without drawing

Run it from the folder the command should run in. It waits its turn (at most 40 minutes), runs the command, frees
its place, and exits with the command's exit code.

Two kinds of job:
- **Alone**, the default: the whole suite, every engine run and every matrix call. Nothing else runs beside it.
- **Shared**, with `--shared`: a feature's own test files, and a single build, sheet, picture or measure. Up to four
  run side by side.

Jobs take their turn in the order they asked. A job that runs alone waits for the shared ones running to finish, and
shared jobs that ask after it wait behind it; shared jobs that asked before it go first. So neither kind can keep the
other waiting for ever. Every agent on the machine must use the same lock, so it lives in one fixed place for the
user: the folder `~/.greenware/drawing.lock`, with the shared places beside it in `~/.greenware/drawing.lock.shared/`
and the waiting jobs' tickets in `~/.greenware/drawing.lock.queue/`. Set GREENWARE_DRAWING_LOCK to another folder
path only to test this script.

The whole check (`scripts/check.ps1`) does not take the lock: run it only when no other agent is drawing.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

WAIT_S = 2400  # give up after waiting this long
STALE_S = 1800  # a lock not renewed for this long was left by a job that died
RENEW_S = 60
PLACES = 4  # shared jobs that may run side by side
TICKET_STALE_S = 60  # a waiting job's ticket not renewed for this long was left by a job that died
POLL_S = 0.5


def lock_path() -> Path:
    given = os.environ.get("GREENWARE_DRAWING_LOCK")
    return Path(given) if given else Path.home() / ".greenware" / "drawing.lock"


def places_path(lock: Path) -> Path:
    return lock.with_name(lock.name + ".shared")


def _held(folder: Path) -> bool:
    """Whether a lock folder is there and fresh. One left by a job that died is removed."""
    try:
        if time.time() - folder.stat().st_mtime <= STALE_S:
            return True
        os.rmdir(folder)
    except OSError:
        pass
    return folder.exists()


def _wait(waited: float, lock: Path) -> float:
    if waited > WAIT_S:
        sys.exit(f"the drawing lock at {lock} stayed held for {WAIT_S // 60} minutes")
    time.sleep(POLL_S)
    return waited + POLL_S


def queue_path(lock: Path) -> Path:
    return lock.with_name(lock.name + ".queue")


class Ticket:
    """A waiting job's place in the queue: a file named for when it asked and which kind it is. The job renews it
    while it waits; one not renewed for a minute was left by a job that died waiting, and is cleared."""

    def __init__(self, lock: Path, kind: str):
        folder = queue_path(lock)
        folder.mkdir(parents=True, exist_ok=True)
        self.kind = kind
        self.path = folder / f"{time.time_ns():020d}-{os.getpid():08d}-{threading.get_ident():012d}-{kind}"
        self.path.touch()

    def renew(self) -> None:
        try:
            os.utime(self.path)
        except OSError:
            self.path.touch()

    def drop(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass

    def behind(self, kinds: tuple[str, ...]) -> bool:
        """Whether a job of one of these kinds asked before this one and is still waiting."""
        try:
            others = sorted(self.path.parent.iterdir())
        except OSError:
            return False
        for other in others:
            if other.name >= self.path.name:
                break
            try:
                if time.time() - other.stat().st_mtime > TICKET_STALE_S:
                    other.unlink()
                    continue
            except OSError:
                continue
            if other.name.rsplit("-", 1)[-1] in kinds:
                return True
        return False


def _places_held(lock: Path) -> bool:
    places = places_path(lock)
    return any(_held(places / str(i)) for i in range(PLACES))


def take(lock: Path) -> tuple[Path, float]:
    """Take the machine alone, in turn: after every job that asked earlier, and once no shared job is running.
    Returns the folder held and the seconds waited."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    ticket, waited = Ticket(lock, "alone"), 0.0
    try:
        while True:
            ticket.renew()
            if not ticket.behind(("alone", "shared")) and not _held(lock) and not _places_held(lock):
                try:
                    os.mkdir(lock)
                except FileExistsError:
                    pass
                else:
                    if not _places_held(lock):
                        return lock, waited
                    _free(lock)  # a shared job got its place in the same moment: let it finish
            waited = _wait(waited, lock)
    finally:
        ticket.drop()


def take_shared(lock: Path) -> tuple[Path, float]:
    """Take one of the shared places, in turn: while no job has the machine alone, and after every job that asked
    earlier to run alone. Returns the folder held and the seconds waited."""
    places = places_path(lock)
    places.mkdir(parents=True, exist_ok=True)
    ticket, waited = Ticket(lock, "shared"), 0.0
    try:
        while True:
            ticket.renew()
            if not _held(lock) and not ticket.behind(("alone",)):
                for i in range(PLACES):
                    place = places / str(i)
                    try:
                        os.mkdir(place)
                    except FileExistsError:
                        _held(place)  # clears one left by a job that died, for the next look
                        continue
                    if not lock.exists():
                        return place, waited
                    _free(place)  # a job that runs alone took the machine in the same moment: stand back
                    break
            waited = _wait(waited, lock)
    finally:
        ticket.drop()


def _free(folder: Path) -> None:
    try:
        os.rmdir(folder)
    except OSError:
        pass


def keep_fresh(folder: Path) -> None:
    """Renew a held lock's time each minute, so a long job is never taken for a dead one."""
    while folder.exists():
        try:
            os.utime(folder)
        except OSError:
            return
        time.sleep(RENEW_S)


def resolved(command: list[str]) -> list[str]:
    """The command with its program as a full path: Windows cannot start `.venv/Scripts/python.exe` as written."""
    first = Path(command[0])
    for candidate in (first, first.with_name(first.name + ".exe")):
        if candidate.is_file():
            # POSIX venv interpreters are usually symlinks. Python needs the
            # launcher path beside pyvenv.cfg to find this environment.
            return [str(candidate.absolute()), *command[1:]]
    found = shutil.which(command[0])
    if not found:
        sys.exit(f"one_at_a_time: no program {command[0]!r} here or on the PATH; give its path from this folder")
    return [found, *command[1:]]


def main(command: list[str]) -> int:
    try:
        if command == ["--probe"]:
            ticket = Ticket(lock_path(), "shared")
            try:
                ticket.renew()
            finally:
                ticket.path.unlink(missing_ok=True)
            print("Drawing queue ticket created and released.")
            return 0
        return _launch(command)
    except PermissionError:
        print("The client cannot access the drawing queue or launch this command. "
              "Run --probe from the same client. If it fails, have the host queue the drawing session "
              "and run commands inside it without a second lock. Keep the shared lock location unchanged.",
              file=sys.stderr)
        return 2


def _launch(command: list[str]) -> int:
    if command[:1] == ["--greenware"]:
        args = command[1:]
        invocation = [sys.executable, "-m", "greenware", *args]
        if args[:1] and args[0] in {"discover", "source", "workspace", "--help", "--version"}:
            return subprocess.run(invocation).returncode
        if args[:1] and args[0] in {"build", "edit", "picture", "sheet", "measure", "first_look"}:
            command = ["--shared", *invocation]
        else:
            command = invocation  # unknown operations, engines and matrix remain exclusive
    shared = bool(command) and command[0] == "--shared"
    if shared:
        command = command[1:]
    if not command:
        sys.exit(__doc__)
    command = resolved(command)
    held, waited = (take_shared if shared else take)(lock_path())
    try:
        threading.Thread(target=keep_fresh, args=(held,), daemon=True).start()
        if waited:
            print(f"[waited {waited:.0f} s for the drawing lock]", file=sys.stderr, flush=True)
        return subprocess.run(command).returncode
    finally:
        _free(held)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
