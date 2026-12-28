"""Validate the distribution file without extracting anything."""
import hashlib
from pathlib import Path
import tarfile
from zipfile import ZipFile


def verify(path):
    with path.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    assert actual == Path(str(path) + ".sha256").read_text().split()[0]
    if path.suffix == ".zip":
        with ZipFile(path) as archive:
            assert archive.testzip() is None
            files = archive.namelist()
            prefix = "SYFU/"
            for name in ("SYFU.cmd", "Install.cmd", "Restore.cmd", "runtime/python.exe"):
                assert prefix + name in files
    else:
        with tarfile.open(path) as archive:
            files = archive.getnames()
            for name in ("SYFU.command", "Restore.command", "Install.command"):
                assert archive.getmember("SYFU/" + name).mode & 0o111
    assert len(set(files)) == len(files)
    assert "SYFU/web/index.html" in files
    assert "SYFU/src/syfu/main.py" in files
    assert "SYFU/src/background/utils/log.py" in files
    for name in files:
        assert name.startswith("SYFU/") or name == "SYFU"
        assert ".." not in name.split("/")
        assert Path(name).name not in (".env", "main.db", "memory.db", "conversations.db",
                                       "browser.json", ".sync_state.json", "model.txt")
        if name != "SYFU/vendor/fake_useragent/data/browsers.jsonl":
            assert not name.endswith((".jsonl", ".pckl"))
    print("Verified", path, len(files), "entries", path.stat().st_size, "bytes")


if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[1] / "release"
    archives = [*directory.glob("*.zip"), *directory.glob("*.tar.gz")]
    assert archives
    for archive in archives:
        verify(archive)
