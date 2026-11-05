import sys
from types import SimpleNamespace

import pytest
from conftest import write_tfrecord

from scripts.forecasting import download_ndws
from scripts.forecasting.download_ndws import (
    files_to_download,
    format_summary,
    kaggle_credentials_source,
    split_of,
    summarize,
)


@pytest.mark.parametrize(
    ("name", "split"),
    [
        ("next_day_wildfire_spread_train_00.tfrecord", "train"),
        ("next_day_wildfire_spread_eval_01.tfrecord", "eval"),
        ("next_day_wildfire_spread_test_01.tfrecord", "test"),
        ("next_day_wildfire_spread_train_00.tfrecord.zip", None),
        ("README.md", None),
    ],
)
def test_split_of(name, split):
    assert split_of(name) == split


def test_files_to_download_skips_complete_files(tmp_path):
    (tmp_path / "done.tfrecord").write_bytes(b"x" * 10)
    (tmp_path / "partial.tfrecord").write_bytes(b"x" * 4)
    remote = [("done.tfrecord", 10), ("partial.tfrecord", 10), ("missing.tfrecord", 10)]
    assert files_to_download(remote, tmp_path) == [
        ("partial.tfrecord", 10),
        ("missing.tfrecord", 10),
    ]


def test_files_to_download_without_size_checks_existence(tmp_path):
    (tmp_path / "a.tfrecord").write_bytes(b"x")
    assert files_to_download([("a.tfrecord", None), ("b.tfrecord", None)], tmp_path) == [
        ("b.tfrecord", None)
    ]


TOKEN = "KGAT_0123456789abcdef"


def _kaggle_file(home, name, content=TOKEN):
    path = home / ".kaggle" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(content)
    return path


def test_credentials_not_found(tmp_path):
    assert kaggle_credentials_source(env={}, home=tmp_path) is None


def test_token_from_environment_is_not_revealed(tmp_path):
    source = kaggle_credentials_source(env={"KAGGLE_API_TOKEN": TOKEN}, home=tmp_path)
    assert source == "KAGGLE_API_TOKEN environment variable"
    assert TOKEN not in source


def test_token_environment_variable_can_point_to_a_file(tmp_path):
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN)
    source = kaggle_credentials_source(env={"KAGGLE_API_TOKEN": str(token_file)}, home=tmp_path)
    assert source.startswith(str(token_file))


@pytest.mark.parametrize("name", ["access_token", "access_token.txt"])
def test_token_from_access_token_file(tmp_path, name):
    path = _kaggle_file(tmp_path, name)
    assert kaggle_credentials_source(env={}, home=tmp_path) == str(path)


def test_empty_access_token_file_is_ignored(tmp_path):
    _kaggle_file(tmp_path, "access_token", content="\n")
    assert kaggle_credentials_source(env={}, home=tmp_path) is None


def test_access_token_is_not_read_from_config_dir(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "access_token").write_text(TOKEN)
    env = {"KAGGLE_CONFIG_DIR": str(config_dir)}
    assert kaggle_credentials_source(env=env, home=tmp_path / "home") is None


def test_lookup_order(tmp_path):
    _kaggle_file(tmp_path, "kaggle.json", content="{}")
    legacy_env = {"KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"}
    assert "legacy" in kaggle_credentials_source(env=legacy_env, home=tmp_path)
    assert "kaggle.json" in kaggle_credentials_source(env=legacy_env, home=tmp_path)

    access_token = _kaggle_file(tmp_path, "access_token")
    assert kaggle_credentials_source(env=legacy_env, home=tmp_path) == str(access_token)

    env = {**legacy_env, "KAGGLE_API_TOKEN": TOKEN}
    assert kaggle_credentials_source(env=env, home=tmp_path).startswith("KAGGLE_API_TOKEN")


def test_legacy_kaggle_json_in_config_dir(tmp_path):
    (tmp_path / "kaggle.json").write_text("{}")
    env = {"KAGGLE_CONFIG_DIR": str(tmp_path)}
    source = kaggle_credentials_source(env=env, home=tmp_path / "home")
    assert source.startswith(str(tmp_path / "kaggle.json"))


def test_legacy_environment_variables(tmp_path):
    env = {"KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"}
    assert "KAGGLE_KEY" in kaggle_credentials_source(env=env, home=tmp_path)
    assert kaggle_credentials_source(env={"KAGGLE_USERNAME": "user"}, home=tmp_path) is None


class _FakeKaggleApi:
    def dataset_list_files(self, dataset, page_token=None, page_size=20):
        files = [SimpleNamespace(name="next_day_wildfire_spread_eval_00.tfrecord", total_bytes=10)]
        return SimpleNamespace(files=files, next_page_token="")


def test_dry_run_never_prints_the_token(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KAGGLE_API_TOKEN", TOKEN)
    monkeypatch.setattr(download_ndws, "_kaggle_api", lambda credentials: _FakeKaggleApi())
    monkeypatch.setattr(sys, "argv", ["download_ndws.py", "--dry-run", "--out", str(tmp_path)])

    download_ndws.main()

    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert "KAGGLE_API_TOKEN environment variable" in captured.out
    assert "1 to download" in captured.out


def test_summarize_counts_samples_per_split(tmp_path, ndws_record):
    prefix = "next_day_wildfire_spread"
    write_tfrecord(tmp_path / f"{prefix}_train_00.tfrecord", [ndws_record] * 3)
    write_tfrecord(tmp_path / f"{prefix}_train_01.tfrecord", [ndws_record] * 2)
    write_tfrecord(tmp_path / f"{prefix}_eval_00.tfrecord", [ndws_record])
    write_tfrecord(tmp_path / f"{prefix}_test_00.tfrecord", [ndws_record] * 2)
    write_tfrecord(tmp_path / "other.tfrecord", [ndws_record] * 5)

    summary = summarize(tmp_path)

    assert summary.files == {"train": 2, "eval": 1, "test": 1}
    assert summary.samples == {"train": 5, "eval": 1, "test": 2}
    assert summary.input_variables == ["PrevFireMask", "elevation", "vs"]
    text = format_summary(summary)
    assert "total" in text and "8" in text
    assert "input variables (3)" in text and "target: FireMask" in text


def test_summarize_empty_folder(tmp_path):
    summary = summarize(tmp_path)
    assert sum(summary.samples.values()) == 0
    assert summary.variables == []
