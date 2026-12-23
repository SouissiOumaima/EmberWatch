import numpy as np
import pytest

torch = pytest.importorskip("torch")

from emberwatch.forecasting.data.datacube import NDWS_CHANNELS  # noqa: E402
from emberwatch.forecasting.data.ndws import NdwsDataset, load_ndws  # noqa: E402


def test_load_ndws_shapes_and_crops(ndws_config):
    datasets = load_ndws(ndws_config)
    assert {k: len(v) for k, v in datasets.items()} == {"train": 6, "eval": 3, "test": 2}

    x, y, valid = datasets["train"][0]
    assert x.shape == (len(NDWS_CHANNELS), 32, 32) and x.dtype == torch.float32
    assert y.shape == valid.shape == (32, 32)
    assert valid.dtype == torch.bool

    x, y, valid = datasets["test"][1]
    assert x.shape == (len(NDWS_CHANNELS), 64, 64)
    assert set(torch.unique(y).tolist()) <= {0.0, 1.0}


def test_uncertain_labels_are_masked(ndws_config):
    dataset = load_ndws(ndws_config, splits=["eval"])["eval"]
    _, y, valid = dataset[0]
    raw = np.asarray(dataset.target[0])
    np.testing.assert_array_equal(valid.numpy(), raw != -1)
    np.testing.assert_array_equal(y.numpy(), (raw == 1).astype(np.float32))
    assert not y[~valid].any()


def test_inputs_are_normalised_without_missing_values(ndws_config):
    x = torch.stack([s[0] for s in load_ndws(ndws_config, splits=["train"])["train"]])
    assert torch.isfinite(x).all()
    elevation = x[:, NDWS_CHANNELS.index("elevation")]
    assert abs(elevation.mean().item()) < 0.1 and abs(elevation.std().item() - 1) < 0.1
    prev = x[:, NDWS_CHANNELS.index("PrevFireMask")]
    assert set(torch.unique(prev).tolist()) <= {-1.0, 0.0, 1.0}


def test_random_crop_follows_torch_seed(ndws_config):
    train = load_ndws(ndws_config, splits=["train"])["train"]
    torch.manual_seed(3)
    first = train[0][0]
    torch.manual_seed(3)
    assert torch.equal(first, train[0][0])


def test_pickling_keeps_memmaps_as_paths(ndws_config):
    import pickle

    dataset = load_ndws(ndws_config, splits=["eval"])["eval"]
    payload = pickle.dumps(dataset)
    assert len(payload) < dataset.inputs.nbytes / 10  # the arrays themselves are not copied
    restored = pickle.loads(payload)
    assert isinstance(restored.inputs, np.memmap)
    for a, b in zip(dataset[1], restored[1], strict=True):
        assert torch.equal(a, b)


def test_center_crop_and_invalid_size():
    inputs = np.arange(2 * 1 * 8 * 8, dtype=np.float32).reshape(2, 1, 8, 8)
    target = np.zeros((2, 8, 8), dtype=np.int8)
    from emberwatch.forecasting.data.datacube import ChannelStats

    stats = ChannelStats(["mask"], ["mask"], [None], [None], [None], [None], [0.0], [1.0], [0.0])
    x, _, _ = NdwsDataset(inputs, target, stats, crop_size=4)[0]
    np.testing.assert_array_equal(x[0].numpy(), inputs[0, 0, 2:6, 2:6])
    with pytest.raises(ValueError):
        NdwsDataset(inputs, target, stats, crop_size=9)
