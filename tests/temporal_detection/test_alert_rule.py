"""The temporal detector re-exports the shared persistence rule (see tests/test_persistence.py)."""

from emberwatch.common import persistence
from emberwatch.temporal_detection import alert_rule


def test_alert_rule_reexports_the_shared_rule():
    assert alert_rule.KOfNAlertRule is persistence.KOfNAlertRule
    assert alert_rule.first_alert_index is persistence.first_alert_index


def test_frame_detector_can_use_the_rule_without_importing_temporal_detection():
    rule = persistence.KOfNAlertRule(k=2, n=3, threshold=0.5)
    assert [rule.update(s) for s in (0.9, 0.2, 0.8)] == [False, False, True]
