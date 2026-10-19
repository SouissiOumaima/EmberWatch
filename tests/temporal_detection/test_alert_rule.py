import pytest

from emberwatch.temporal_detection.alert_rule import KOfNAlertRule, first_alert_index


def test_fires_when_k_of_n_reached():
    rule = KOfNAlertRule(k=2, n=3, threshold=0.5)
    assert rule.update(0.9) is False
    assert rule.update(0.1) is False
    assert rule.update(0.8) is True


def test_single_spike_does_not_fire():
    assert first_alert_index([0.1, 0.9, 0.1, 0.1, 0.2], k=2, n=3) is None


def test_no_repeated_alert_while_latched():
    rule = KOfNAlertRule(k=2, n=3)
    fired = [rule.update(s) for s in [0.9, 0.9, 0.9, 0.9, 0.9]]
    assert fired == [False, True, False, False, False]


def test_rearms_after_n_negatives():
    rule = KOfNAlertRule(k=1, n=2)
    fired = [rule.update(s) for s in [0.9, 0.1, 0.1, 0.9]]
    assert fired == [True, False, False, True]


def test_first_alert_index():
    assert first_alert_index([0.0, 0.6, 0.2, 0.7, 0.9], k=2, n=3) == 3


@pytest.mark.parametrize(("k", "n"), [(0, 3), (4, 3)])
def test_invalid_parameters(k, n):
    with pytest.raises(ValueError):
        KOfNAlertRule(k=k, n=n)
