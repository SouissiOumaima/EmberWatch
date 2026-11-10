import numpy as np
import pytest

torch = pytest.importorskip("torch")

from emberwatch.forecasting.baselines import padded_neighbourhood_features  # noqa: E402
from emberwatch.forecasting.evaluate import (  # noqa: E402
    ScoreHistogram,
    average_precision,
    best_f1_threshold,
)
from emberwatch.forecasting.losses import masked_bce_with_logits  # noqa: E402
from emberwatch.forecasting.models.convlstm import ConvLSTMCell, build_convlstm  # noqa: E402
from emberwatch.forecasting.train_wildfirespreadts import (  # noqa: E402
    PAPER_TEST_AP,
    format_paper_comparison,
)


@pytest.mark.parametrize(("days", "size"), [(1, 128), (3, 128), (5, 64), (5, 72)])
def test_convlstm_output_shape(days, size):
    model = build_convlstm(in_channels=7, hidden_channels=8, base_channels=4)
    out = model(torch.randn(2, days, 7, size, size))
    assert out.shape == (2, size, size)


def test_convlstm_accepts_full_images_of_any_multiple_of_4():
    model = build_convlstm(in_channels=7, hidden_channels=8, base_channels=4).eval()
    with torch.no_grad():
        assert model(torch.randn(1, 5, 7, 300, 212)).shape == (1, 300, 212)


def test_convlstm_rejects_other_sizes_and_missing_time_axis():
    model = build_convlstm(in_channels=7, hidden_channels=8, base_channels=4)
    with pytest.raises(ValueError, match="multiples of 4"):
        model(torch.randn(1, 5, 7, 66, 66))
    with pytest.raises(ValueError, match="B x T x C"):
        model(torch.randn(1, 7, 64, 64))


def test_cell_state_keeps_its_shape():
    cell = ConvLSTMCell(in_channels=3, hidden_channels=5)
    x = torch.randn(2, 3, 16, 16)
    hidden, memory = cell(x, cell.initial_state(x))
    assert hidden.shape == memory.shape == (2, 5, 16, 16)


def test_convlstm_uses_every_input_day():
    torch.manual_seed(0)
    model = build_convlstm(in_channels=2, hidden_channels=4, base_channels=4).eval()
    x = torch.randn(1, 3, 2, 32, 32)
    changed = x.clone()
    changed[:, 0] += 1  # only the first of the three days
    with torch.no_grad():
        assert not torch.equal(model(x), model(changed))


def test_convlstm_output_depends_on_the_order_of_the_days():
    torch.manual_seed(0)
    model = build_convlstm(in_channels=2, hidden_channels=4, base_channels=4).eval()
    x = torch.randn(1, 3, 2, 32, 32)
    with torch.no_grad():
        assert not torch.equal(model(x), model(x.flip(1)))


def test_one_training_step_decreases_the_loss():
    torch.manual_seed(0)
    model = build_convlstm(in_channels=2, hidden_channels=8, base_channels=4)
    x = torch.randn(4, 3, 2, 16, 16)
    target = (x[:, -1, 0] > 1.0).float()
    valid = torch.ones_like(target, dtype=torch.bool)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    losses = []
    for _ in range(12):
        optimizer.zero_grad()
        loss = masked_bce_with_logits(model(x), target, valid, 3.0)
        loss.backward()
        optimizer.step()
        losses.append(loss.item())
    assert losses[-1] < losses[0]


def test_histogram_gives_the_same_ap_as_sorting_all_scores():
    rng = np.random.default_rng(0)
    labels = rng.random(200_000) < 0.01
    logits = rng.normal(-4.0, 2.0, labels.size) + 2.5 * labels
    histogram = ScoreHistogram()
    histogram.update(logits, labels)
    exact = average_precision(logits, labels)
    assert histogram.average_precision() == pytest.approx(exact, abs=1e-4)


def test_histogram_threshold_matches_the_exact_search():
    rng = np.random.default_rng(1)
    labels = rng.random(100_000) < 0.02
    logits = rng.normal(-4.0, 2.0, labels.size) + 3.0 * labels
    histogram = ScoreHistogram()
    histogram.update(logits, labels)
    threshold, f1 = histogram.best_threshold()
    exact_threshold, exact_f1 = best_f1_threshold(logits, labels.astype(np.int8))
    assert f1 == pytest.approx(exact_f1, abs=1e-3)
    bin_width = 2 * histogram.limit / (histogram.n_bins - 1)
    logit = threshold * bin_width - histogram.limit
    assert logit == pytest.approx(exact_threshold, abs=0.1)


def test_histogram_binary_predictions_as_persistence():
    histogram = ScoreHistogram()
    prediction = np.array([30.0, 30.0, -30.0, -30.0])
    target = np.array([1, 0, 1, 0])
    histogram.update(prediction, target)
    metrics = histogram.metrics(histogram.n_bins // 2)
    assert metrics["precision"] == 0.5 and metrics["recall"] == 0.5
    assert metrics["ap"] == pytest.approx(average_precision(prediction, target))


def test_histogram_ignores_padding():
    histogram = ScoreHistogram()
    logits = np.array([[5.0, 5.0], [-5.0, 5.0]])
    target = np.array([[1, 0], [0, 1]])
    valid = np.array([[True, False], [True, False]])
    histogram.update(logits, target, valid)
    assert histogram.positive.sum() == 1 and histogram.negative.sum() == 1
    assert histogram.metrics(histogram.n_bins // 2)["n_pixels"] == 2


def test_histogram_without_fire():
    histogram = ScoreHistogram()
    histogram.update(np.zeros(4), np.zeros(4))
    assert np.isnan(histogram.average_precision())


def test_histogram_rejects_mismatched_shapes():
    with pytest.raises(ValueError, match="predictions"):
        ScoreHistogram().update(np.zeros(3), np.zeros(4))


def test_padded_neighbourhood_gives_features_for_every_pixel():
    day = np.arange(2 * 4 * 5, dtype=np.float32).reshape(2, 4, 5)
    features = padded_neighbourhood_features(day, 3)
    assert features.shape == (4, 5, 2 * 9)
    # Centre of the 3 x 3 window of each channel: index 4 of 9.
    np.testing.assert_array_equal(features[..., 4], day[0])
    np.testing.assert_array_equal(features[..., 9 + 4], day[1])


def test_paper_comparison_marks_settings_without_a_match():
    row = {"model": "convlstm", "input_days": 3, "feature_set": "vegetation", "test_ap": 0.31}
    text = format_paper_comparison([row])
    assert "no direct match" in text
    assert PAPER_TEST_AP[("convlstm", 5, "vegetation")] == (0.306, 0.082)
    assert "0.372" in text
    assert "0.287" in text  # the test year of the fold is named with its difficulty


def test_paper_comparison_scales_by_the_persistence_of_each_side():
    rows = [
        {"model": "persistence", "input_days": 1, "feature_set": "vegetation", "test_ap": 0.2},
        {"model": "unet", "input_days": 1, "feature_set": "vegetation", "test_ap": 0.4},
    ]
    unet = format_paper_comparison(rows).splitlines()[2]
    assert "2.00" in unet  # 0.4 / 0.2
    assert f"{0.328 / 0.193:.2f}" in unet
