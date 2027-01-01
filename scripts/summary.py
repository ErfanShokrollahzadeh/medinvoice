"""Report machine-readable runner counts. Missing or skipped suites fail closed."""
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
errors = []
for suite in ["backend", "frontend", "browser"]:
    try:
        if suite == "frontend":
            text = (root / "frontend.tap").read_text()
            stats = {key: int(count) for key, count in re.findall(r"^# (\w+) (\d+)$", text, re.M)}
            passed, failed = stats["pass"], stats["fail"] + stats["cancelled"]
            skipped = stats["skipped"] + stats["todo"]
        elif suite == "browser":
            stats = json.loads((root / "browser.json").read_text())["stats"]
            passed, failed, skipped = stats["expected"], stats["unexpected"] + stats["flaky"], stats["skipped"]
        else:
            stats = json.loads((root / "backend.json").read_text())
            failed, skipped = stats["failed"], stats["skipped"] + stats["expected_failures"]
            passed = stats["total"] - failed - skipped
        print(f"{suite}: {passed} passed, {failed} failed, {skipped} skipped")
        if failed or skipped or passed <= 0:
            errors.append(suite)
    except (OSError, ValueError, KeyError):
        print(f"{suite}: incomplete report")
        errors.append(suite)
worker = root / "worker.log"
lines = worker.read_text().splitlines() if worker.exists() else []
required = {
    "German PDF": r"german pypdf succeeded [1-9]\d*",
    "English PDF": r"english pypdf succeeded [1-9]\d*",
    "scanned PDF": r"scan ocr succeeded [1-9]\d*",
    "retry and approval": r"Real worker retry, manual edit preservation and approval verified",
}
# An interrupted run is incomplete even if the earlier suites passed.
for label, pattern in required.items():
    ok = any(re.fullmatch(pattern, line) for line in lines)
    print(f"worker {label}: {'passed' if ok else 'incomplete'}")
    if not ok:
        errors.append(label)
sys.exit(int(bool(errors)))
