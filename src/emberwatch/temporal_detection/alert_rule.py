"""Alert rule of the temporal detector (M3).

The k-of-n persistence rule is shared with the frame-detector baseline and lives in
`emberwatch.common.persistence`; it is re-exported here so existing imports keep working.
The calibrated rule with hysteresis (work package 1.7) will be added in this module.
"""

from emberwatch.common.persistence import KOfNAlertRule, first_alert_index

__all__ = ["KOfNAlertRule", "first_alert_index"]
