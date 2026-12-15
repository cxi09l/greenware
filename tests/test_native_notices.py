"""The shipped pair checks on plain Python without rustup, Cargo or network access."""
from io import BytesIO
import json
import tarfile
import tomllib

import pytest

from scripts import pack_native_notices as notices


def shipped():
    return (notices.OUT / "native.md").read_bytes(), (notices.OUT / "native.zip").read_bytes()


def test_shipped_notices_match_lock_and_cover_library_build_and_target():
    md, packed = shipped()
    files = notices.verify(md, packed)
    info = json.loads(files["manifest.json"])
    crates = info["packages"]
    lock = tomllib.loads((notices.RUST / "Cargo.lock").read_text("utf-8"))
    assert {k: (v["version"], v["checksum"]) for k, v in crates.items()} == {
        p["name"]: (p["version"], p["checksum"]) for p in lock["package"] if "source" in p
    }
    for package in crates.values():
        for source, key in package["notices"].items():
            assert source.startswith(("LICENSE", "pyo3-runtime/LICENSE"))
            assert files[key].strip() and notices.digest(files[key]) == info["hashes"][key]
    assert crates["pyo3"]["scope"] == "library"
    assert crates["pyo3-macros"]["scope"] == "build"
    assert crates["portable-atomic"]["scope"] == "target"
    pyo = crates["pyo3"]["notices"]
    assert pyo["LICENSE-MIT"] == pyo["pyo3-runtime/LICENSE-MIT"]
    assert b"PyO3 Project and Contributors" in files[pyo["LICENSE-MIT"]]
    assert b"LLVM Exceptions" in files[crates["target-lexicon"]["notices"]["LICENSE"]]
    assert b"UNICODE LICENSE V3" in files[crates["unicode-ident"]["notices"]["LICENSE-UNICODE"]]
    assert b"Gilad Naaman" in files[crates["memoffset"]["notices"]["LICENSE"]]
    assert b"The Rust Project Developers" in md
    assert info["rust"].encode() in md
    assert b"Rust Standard Library" in files["rust/COPYRIGHT-library.html"]
    for data in [md, *files.values()]:
        assert not any(mark in data.lower() for mark in (b":\\users\\", b"/users/", b"/home/", b"file:///"))


def test_verify_uses_no_cache_and_check_reports_changed_toolchain(monkeypatch):
    monkeypatch.setattr(notices, "collect", lambda *_: pytest.fail("cache access"))
    notices.main(["--verify"])
    files = notices.verify(*shipped())
    info = json.loads(files["manifest.json"])
    info["rust"] = "0.0.1 (aaaaaaaaa 2020-01-01)"
    files["manifest.json"] = json.dumps(info).encode()
    monkeypatch.setattr(notices, "collect", lambda *_: files)
    with pytest.raises(ValueError, match="toolchain"):
        notices.main(["--check"])


@pytest.mark.parametrize("filename", ["Cargo.toml", "Cargo.lock"])
def test_verify_tracks_manifest_and_lock_with_cross_platform_newlines(tmp_path, filename):
    for name in ("Cargo.toml", "Cargo.lock"):
        src = (notices.RUST / name).read_text(encoding="utf-8")
        (tmp_path / name).write_text(src, encoding="utf-8", newline="\r\n")
    md, packed = shipped()
    notices.verify(md.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"), packed, tmp_path)
    with (tmp_path / filename).open("ab") as f:
        f.write(b"\n# different build input\n")
    with pytest.raises(ValueError, match="Cargo.lock"):
        notices.verify(md, packed, tmp_path)


def test_verify_refuses_stale_index_omissions_and_unlisted_bytes():
    md, packed = shipped()
    files = notices.verify(md, packed)
    with pytest.raises(ValueError, match="index"):
        notices.verify(md + b"stale", packed)
    key = "rust/COPYRIGHT-library.html"
    for update in ({key: b"tampered"}, {"other.txt": b"extra"}, {}):
        changed = dict(files)
        if not update:
            changed.pop(key)
        changed.update(update)
        with pytest.raises(ValueError, match="notice text"):
            notices.verify(md, notices.pack(changed))


def test_crate_verifies_compressed_bytes_before_reading_and_keeps_both_copies(tmp_path):
    path = tmp_path / "test-1.0.0.crate"
    license_text = b"Original, unchanged.\r\n"
    with tarfile.open(path, "w:gz") as tar:
        for name, data in {
            "Cargo.toml": b'[package]\nname="test"\nversion="1.0.0"\nlicense="MIT"',
            "LICENSE": license_text,
            "nested/LICENSE": license_text,
            "src/lib.rs": b"excluded",
        }.items():
            member = tarfile.TarInfo("test-1.0.0/" + name)
            member.size = len(data)
            tar.addfile(member, BytesIO(data))
    lock = {"version": "1.0.0", "checksum": notices.digest(path.read_bytes())}
    assert notices.crate(path, "test", lock) == ("MIT", {"LICENSE": license_text, "nested/LICENSE": license_text})
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum"):
        notices.crate(path, "test", lock)


def test_mixed_rust_and_std_release_is_refused(tmp_path):
    manifest = tmp_path / "lib/rustlib/multirust-channel-manifest.toml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('[pkg.rustc]\nversion="1.94.1 (e408947bf 2026-03-25)"\n'
                        '[pkg.rust-std]\nversion="1.91.0 (abcabcabc 2025-09-29)"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="standard library"):
        notices.rust_docs(tmp_path)
