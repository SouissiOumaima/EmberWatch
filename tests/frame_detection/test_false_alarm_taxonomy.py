import re
from pathlib import Path

from emberwatch.frame_detection.error_gallery import M4_CATEGORIES
from emberwatch.frame_detection.false_alarms import FalseAlarmCategory

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_REASONS = ROOT / "frontend" / "src" / "constants" / "dismissReasons.js"
M4 = (
    "cloud",
    "fog_low_cloud",
    "haze",
    "dust",
    "sun_glare",
    "lens_obstruction",
    "industrial_agricultural_smoke",
    "vehicle_dust",
    "other",
)


def test_enum_is_the_m4_taxonomy_in_order():
    assert tuple(c.value for c in FalseAlarmCategory) == M4


def test_gallery_categories_come_from_the_enum():
    assert M4_CATEGORIES == M4


def test_frontend_dismissal_reasons_hold_the_same_codes():
    text = FRONTEND_REASONS.read_text(encoding="utf-8")
    block = text.split("export const DISMISS_REASONS", 1)[1].split("];", 1)[0]
    assert tuple(re.findall(r"code: '([a-z_]+)'", block)) == M4
