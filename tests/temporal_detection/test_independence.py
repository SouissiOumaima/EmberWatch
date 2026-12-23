"""M3 and the alerts backend must not import the frame detector.

The YOLO + persistence baseline of M3 comes from the I4 predictions file, not from an import.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = [ROOT / "src/emberwatch/temporal_detection", ROOT / "backend/app/alerts"]


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


@pytest.mark.parametrize(
    "path",
    [p for pkg in PACKAGES for p in pkg.rglob("*.py")],
    ids=lambda p: p.relative_to(ROOT).as_posix(),
)
def test_no_frame_detection_import(path):
    assert not any(m.startswith("emberwatch.frame_detection") for m in _imported_modules(path))
