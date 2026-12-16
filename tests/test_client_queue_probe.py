"""An agent without queue access should stop before the drawing command."""
from scripts import one_at_a_time as queue


def test_queue_probe_and_denied_client(tmp_path, monkeypatch, capsys):
    path = tmp_path / "drawing.lock"
    monkeypatch.setenv("GREENWARE_DRAWING_LOCK", str(path))
    assert queue.main(["--probe"]) == 0
    assert not any(queue.queue_path(path).iterdir())
    assert not path.exists()
    capsys.readouterr()

    def denied(*args):
        raise PermissionError("private path")

    monkeypatch.setattr(queue, "Ticket", denied)
    assert queue.main(["--greenware", "picture"]) == 2
    result = capsys.readouterr()
    assert not result.out and "have the host queue" in result.err
    assert "private path" not in result.err


def test_queue_probe_must_also_remove_ticket(monkeypatch, capsys):
    class LockedTicket:
        def __init__(self, *args):
            self.path = self

        def renew(self):
            pass

        def unlink(self, **kwargs):
            raise PermissionError

    monkeypatch.setattr(queue, "Ticket", LockedTicket)
    assert queue.main(["--probe"]) == 2
    assert not capsys.readouterr().out
