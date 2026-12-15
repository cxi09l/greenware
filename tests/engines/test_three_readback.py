"""Keep all posed coordinates without asking the browser driver to marshal each number separately."""
import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.three import _CHUNK, _playwright, _readback

pytestmark = [pytest.mark.engine, pytest.mark.three]


def test_browser_returns_one_snapshot_even_when_a_surrogate_pair_crosses_a_message():
    with _playwright()() as pw:
        browser = pw.chromium.launch(executable_path=str(engine_path("three")), headless=True)
        try:
            page = browser.new_page()
            n = _CHUNK - len('{"name":"') - 1
            page.evaluate("""n => {window.__greenware = {
                name: "x".repeat(n) + "🌲", missing: undefined,
                vertices: Array.from({length: 100000}, (_, i) => [i, .125, -i/2])};}""", n)
            got = _readback(page)
            assert got["name"] == "x" * n + "🌲"
            assert got["missing"] is None
            assert got["vertices"] == [[i, .125, -i / 2] for i in range(100000)]
            page.evaluate("() => {window.__greenware = {positions: [NaN]}}")
            with pytest.raises(Exception, match="Non-finite receipt value"):
                _readback(page)
        finally:
            browser.close()
