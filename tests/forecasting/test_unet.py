import pytest

torch = pytest.importorskip("torch")

import torch.nn.functional as F  # noqa: E402

from emberwatch.forecasting.losses import masked_bce_with_logits  # noqa: E402
from emberwatch.forecasting.models.unet import build_unet  # noqa: E402


@pytest.mark.parametrize("size", [32, 64])
def test_unet_output_shape(size):
    model = build_unet(in_channels=12, base_channels=8, depth=3)
    out = model(torch.randn(2, 12, size, size))
    assert out.shape == (2, size, size)


def test_unet_rejects_sizes_not_divisible_by_the_poolings():
    with pytest.raises(ValueError, match="multiples of 8"):
        build_unet(12, base_channels=8, depth=3)(torch.randn(1, 12, 36, 36))


def test_masked_loss_ignores_uncertain_pixels():
    torch.manual_seed(0)
    logits = torch.randn(2, 8, 8)
    target = (torch.rand(2, 8, 8) > 0.8).float()
    valid = torch.rand(2, 8, 8) > 0.3
    loss = masked_bce_with_logits(logits, target, valid, pos_weight=3.0)

    # Whatever happens on uncertain pixels, even infinite logits, the loss is the same.
    changed_logits = torch.where(valid, logits, torch.full_like(logits, float("inf")))
    changed_target = torch.where(valid, target, 1 - target)
    assert torch.equal(masked_bce_with_logits(changed_logits, changed_target, valid, 3.0), loss)

    expected = F.binary_cross_entropy_with_logits(
        logits[valid], target[valid], pos_weight=torch.tensor(3.0)
    )
    assert loss.item() == pytest.approx(expected.item(), rel=1e-6)


def test_masked_loss_without_valid_pixels_is_zero():
    loss = masked_bce_with_logits(torch.randn(1, 4, 4), torch.ones(1, 4, 4),
                                  torch.zeros(1, 4, 4, dtype=torch.bool))  # fmt: skip
    assert loss.item() == 0.0


def test_pos_weight_increases_the_cost_of_missed_fire():
    logits = torch.full((1, 2, 2), -2.0)
    target = torch.ones(1, 2, 2)
    valid = torch.ones(1, 2, 2, dtype=torch.bool)
    assert masked_bce_with_logits(logits, target, valid, 3.0) == pytest.approx(
        3 * masked_bce_with_logits(logits, target, valid, 1.0)
    )


def test_one_training_step_decreases_the_loss():
    torch.manual_seed(0)
    model = build_unet(in_channels=4, base_channels=8, depth=2, dropout=0.0)
    x = torch.randn(8, 4, 16, 16)
    target = (x[:, 0] > 1.0).float()
    valid = torch.rand(8, 16, 16) > 0.1
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-2)

    model.train()
    before = masked_bce_with_logits(model(x), target, valid, pos_weight=3.0)
    optimizer.zero_grad()
    before.backward()
    optimizer.step()
    after = masked_bce_with_logits(model(x), target, valid, pos_weight=3.0)
    assert after.item() < before.item()


def _train_config(ndws_config, tmp_path) -> dict:
    from emberwatch.forecasting.train import deep_merge

    return deep_merge(ndws_config, {
        "model": {"name": "unet-test", "unet": {"base_channels": 8, "depth": 3, "dropout": 0.0}},
        "train": {"epochs": 2, "batch_size": 4, "lr": 1e-3, "pos_weight": 3.0,
                  "early_stopping_patience": 5, "device": "cpu", "seed": 0,
                  "checkpoint_dir": str(tmp_path / "models"), "checkpoint_name": "unet.pt"},
        "mlflow": {"enabled": False},
    })  # fmt: skip


def test_train_saves_checkpoint_and_scores_it(ndws_config, tmp_path):
    from emberwatch.forecasting.evaluate import evaluate_checkpoint
    from emberwatch.forecasting.train import train

    config = _train_config(ndws_config, tmp_path)
    logs = []
    checkpoint = train(config, log=logs.append)

    assert checkpoint.is_file()
    assert any("eval AP" in line for line in logs)
    rows = evaluate_checkpoint(config, checkpoint, log=lambda _: None)
    assert [(r["model"], r["split"]) for r in rows] == [
        ("unet-test", "eval"),
        ("unet-test", "test"),
    ]
    # Threshold chosen on eval and applied to test.
    assert rows[0]["threshold"] == rows[1]["threshold"]
    assert all(0 <= r["ap"] <= 1 for r in rows)


def test_checkpoint_with_other_channels_is_rejected(ndws_config, tmp_path):
    from emberwatch.forecasting.evaluate import evaluate_checkpoint
    from emberwatch.forecasting.train import train

    config = _train_config(ndws_config, tmp_path)
    config["train"]["epochs"] = 1
    checkpoint = train(config, log=lambda _: None)
    ndws = config["data"]["ndws"]
    other = {**config, "data": {"ndws": {**ndws, "channels": ndws["channels"][:-1]}}}
    with pytest.raises(ValueError, match="channels"):
        evaluate_checkpoint(other, checkpoint, log=lambda _: None)


def test_config_extends_and_overrides(tmp_path):
    from emberwatch.forecasting.train import apply_overrides, load_config

    (tmp_path / "base.yaml").write_text("train:\n  epochs: 40\n  lr: 0.001\nmodel:\n  name: a\n")
    (tmp_path / "child.yaml").write_text("extends: base.yaml\ntrain:\n  epochs: 5\n")
    config = load_config(tmp_path / "child.yaml")
    assert config == {"train": {"epochs": 5, "lr": 0.001}, "model": {"name": "a"}}

    apply_overrides(config, ["train.epochs=10", "data.ndws.raw_dir=/kaggle/input/x",
                             "train.max_train_samples=null"])  # fmt: skip
    assert config["train"]["epochs"] == 10
    assert config["data"]["ndws"]["raw_dir"] == "/kaggle/input/x"
    assert config["train"]["max_train_samples"] is None
    with pytest.raises(ValueError):
        apply_overrides(config, ["train.epochs"])
