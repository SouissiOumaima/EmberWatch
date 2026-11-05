"""Tests of scripts/download_figlib.py against a local fake HPWREN server (no internet)."""

import functools
import io
import tarfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pandas as pd
import pytest

from scripts import download_figlib

SEQUENCES = ["20160604_FIRE_rm-n-mobo-c", "20190610_Pauma_bh-w-mobo-c"]
OFFSETS = [-60, 0, 60]


def _write_frames(folder, start=1465065308):
    folder.mkdir(parents=True)
    for offset in OFFSETS:
        (folder / f"{start + offset}_{offset:+06d}.jpg").write_bytes(b"jpg")


def _write_index(folder, entries):
    links = "".join(f'<a href="{e}">{e}</a>\n' for e in ["../", "?C=N;O=D", *entries])
    (folder / "index.html").write_text(f"<html><body>{links}</body></html>")


class _CdnLikeHandler(SimpleHTTPRequestHandler):
    """Like the HPWREN CDN: bare folder URLs get "403 Forbidden", index.html pages are served."""

    def do_GET(self):
        if self.path.split("?")[0].endswith("/"):
            self.send_error(403)
            return
        super().do_GET()

    def log_message(self, *args):
        pass


@pytest.fixture
def server(tmp_path):
    """Serve tmp_path/site over HTTP with two layouts: /tar/ (archives) and /data/ (folders)."""
    site = tmp_path / "site"
    tar_dir, data_dir = site / "tar", site / "data"
    tar_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    for name in SEQUENCES:
        _write_frames(data_dir / name)
        _write_index(data_dir / name, sorted(p.name for p in (data_dir / name).iterdir()))
        with tarfile.open(tar_dir / f"{name}.tgz", "w:gz") as tar:
            tar.add(data_dir / name, arcname=name)
    (tar_dir / "README.txt").write_text("not a sequence")
    _write_index(tar_dir, [f"{n}.tgz" for n in SEQUENCES] + ["README.txt"])
    # One link to a bare folder (refused by the server), one to the folder's index.html page.
    _write_index(data_dir, [f"{SEQUENCES[0]}/", f"{SEQUENCES[1]}/index.html", "labels/"])

    handler = functools.partial(_CdnLikeHandler, directory=str(site))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_finds_only_sequences(server):
    found = download_figlib.find_sequences(f"{server}/tar/")
    assert list(found) == SEQUENCES
    assert all(url.endswith(".tgz") for url in found.values())


@pytest.mark.parametrize("page", ["tar/", "tar/index.html", "data/", "data/index.html"])
def test_downloads_both_layouts_and_writes_index(server, tmp_path, page):
    out = tmp_path / "figlib"
    code = download_figlib.main(["--index-url", f"{server}/{page}", "--out", str(out)])
    assert code == 0
    for name in SEQUENCES:
        assert len(list((out / name).glob("*.jpg"))) == len(OFFSETS)
    index = pd.read_csv(out / "index.csv")
    assert list(index["sequence_id"]) == SEQUENCES
    assert list(index["n_frames"]) == [3, 3]
    assert list(index["n_smoke_frames"]) == [2, 2]  # offsets 0 and +60


def test_limit_only_and_rerun(server, tmp_path, capsys):
    out = tmp_path / "figlib"
    url = f"{server}/tar/"
    assert download_figlib.main(["--index-url", url, "--out", str(out), "--limit", "1"]) == 0
    assert [p.name for p in out.iterdir() if p.is_dir()] == [SEQUENCES[0]]
    assert download_figlib.main(["--index-url", url, "--out", str(out)]) == 0
    assert "already downloaded" in capsys.readouterr().out
    only = ["--only", SEQUENCES[1], "--dry-run"]
    assert download_figlib.main(["--index-url", url, "--out", str(out), *only]) == 0


def test_dry_run_downloads_nothing(server, tmp_path):
    out = tmp_path / "figlib"
    assert (
        download_figlib.main(["--index-url", f"{server}/tar/", "--out", str(out), "--dry-run"]) == 0
    )
    assert not out.exists()


def test_rejects_archive_escaping_the_folder(tmp_path):
    archive = tmp_path / "evil.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("../outside.jpg")
        info.size = 3
        tar.addfile(info, io.BytesIO(b"bad"))
    with pytest.raises(ValueError):
        download_figlib._safe_extract(archive, tmp_path / "dest")
    assert not (tmp_path / "outside.jpg").exists()
