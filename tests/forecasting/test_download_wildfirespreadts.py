import io
import zipfile

import pytest

from scripts.forecasting.download_wildfirespreadts import (
    ZipEntry,
    find_central_directory,
    local_data_offset,
    local_summary,
    needs_download,
    parse_central_directory,
    select_year_entries,
    summarize_years,
    target_path,
    write_entry,
)

FILES = {
    "2019/": b"",
    "2019/fire_1/": b"",
    "2019/fire_1/2019-07-01.tif": b"day one " * 500,
    "2019/fire_1/2019-07-02.tif": b"day two " * 300,
    "2019/fire_2/2019-08-01.tif": bytes(range(256)) * 4,
    "2020/fire_3/2020-06-01.tif": b"other year",
}
STORED = {"2019/fire_2/2019-08-01.tif"}


def _make_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, data in FILES.items():
            method = zipfile.ZIP_STORED if name in STORED else zipfile.ZIP_DEFLATED
            zf.writestr(name, data, compress_type=method)
    return buffer.getvalue()


def _entries(archive: bytes) -> list[ZipEntry]:
    tail = archive[-200:]
    offset, size, count = find_central_directory(tail, len(archive))
    entries = parse_central_directory(archive[offset : offset + size])
    assert len(entries) == count
    return entries


@pytest.fixture(params=["zip", "zip64"])
def archive(request, monkeypatch) -> bytes:
    if request.param == "zip64":
        # Forces zip64 extra fields and end records on a small archive.
        monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 64)
    data = _make_zip()
    assert (b"PK\x06\x06" in data) == (request.param == "zip64")
    return data


def test_central_directory_matches_zipfile(archive):
    expected = zipfile.ZipFile(io.BytesIO(archive)).infolist()
    entries = _entries(archive)
    assert [(e.name, e.size, e.compressed_size, e.header_offset, e.crc32) for e in entries] == [
        (i.filename, i.file_size, i.compress_size, i.header_offset, i.CRC) for i in expected
    ]


def test_extract_entries_from_archive_bytes(archive, tmp_path):
    for entry in select_year_entries(_entries(archive), [2019]):
        start = entry.header_offset + local_data_offset(archive[entry.header_offset :][:30])
        raw = archive[start : start + entry.compressed_size]
        chunks = [raw[i : i + 100] for i in range(0, len(raw), 100)]
        dest = target_path(tmp_path, entry)
        write_entry(chunks, entry, dest)
        assert dest.read_bytes() == FILES[entry.name]
    assert not list(tmp_path.rglob("*.part"))


def test_write_entry_rejects_crc_mismatch(tmp_path):
    entry = ZipEntry("2019/fire_1/a.tif", 0, 4, 4, 0, crc32=123)
    dest = tmp_path / "a.tif"
    with pytest.raises(ValueError):
        write_entry([b"data"], entry, dest)
    assert not dest.exists() and not (tmp_path / "a.tif.part").exists()


def test_write_entry_rejects_unknown_method(tmp_path):
    with pytest.raises(ValueError):
        write_entry([b""], ZipEntry("a.tif", 12, 0, 0, 0, 0), tmp_path / "a.tif")


def test_select_and_summarize_years():
    entries = _entries(_make_zip())
    selected = select_year_entries(entries, [2019])
    assert [e.name for e in selected] == [
        "2019/fire_1/2019-07-01.tif",
        "2019/fire_1/2019-07-02.tif",
        "2019/fire_2/2019-08-01.tif",
    ]
    stats = summarize_years(entries)
    assert list(stats) == [2019, 2020]
    assert (stats[2019].fires, stats[2019].files) == (2, 3)
    assert stats[2019].bytes == sum(e.compressed_size for e in selected)
    assert (stats[2020].fires, stats[2020].files) == (1, 1)


def test_find_central_directory_without_end_record():
    with pytest.raises(ValueError):
        find_central_directory(b"\0" * 100, 100)


def test_local_data_offset_rejects_bad_signature():
    with pytest.raises(ValueError):
        local_data_offset(b"\0" * 30)


@pytest.mark.parametrize("name", ["../evil.tif", "2019/../../evil.tif"])
def test_target_path_rejects_traversal(tmp_path, name):
    with pytest.raises(ValueError):
        target_path(tmp_path, ZipEntry(name, 0, 1, 1, 0, 0))


def test_needs_download_and_local_summary(tmp_path):
    entry = ZipEntry("2019/fire_1/2019-07-01.tif", 8, 3, 5, 0, 0)
    assert needs_download(entry, tmp_path)
    path = target_path(tmp_path, entry)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"abc")
    assert needs_download(entry, tmp_path)
    path.write_bytes(b"abcde")
    assert not needs_download(entry, tmp_path)

    stats = local_summary(tmp_path, [2019, 2020])
    assert (stats[2019].fires, stats[2019].files, stats[2019].bytes) == (1, 1, 5)
    assert stats[2020].files == 0
