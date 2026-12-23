import pytest
from conftest import encode_example, write_tfrecord

from emberwatch.forecasting.data.tfrecord import count_records, example_feature_keys, iter_records


def test_iter_and_count_records(tmp_path):
    records = [b"first", b"", b"third record"]
    path = write_tfrecord(tmp_path / "a.tfrecord", records)
    assert list(iter_records(path)) == records
    assert count_records(path) == 3


def test_empty_file_has_no_records(tmp_path):
    path = write_tfrecord(tmp_path / "empty.tfrecord", [])
    assert list(iter_records(path)) == []
    assert count_records(path) == 0


@pytest.mark.parametrize("cut", [4, 20])
def test_truncated_file_raises(tmp_path, cut):
    path = write_tfrecord(tmp_path / "a.tfrecord", [b"0123456789"])
    path.write_bytes(path.read_bytes()[:-cut])
    with pytest.raises(ValueError):
        list(iter_records(path))
    with pytest.raises(ValueError):
        count_records(path)


def test_example_feature_keys(ndws_record):
    assert example_feature_keys(ndws_record) == ["FireMask", "PrevFireMask", "elevation", "vs"]


def test_example_feature_keys_empty_example():
    assert example_feature_keys(encode_example({})) == []
