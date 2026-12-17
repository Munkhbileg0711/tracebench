"""Update the self-contained HTML with the reviewed synthetic fixture."""

import json
import re
from pathlib import Path

from tracebench import CASES, guard

root = Path(__file__).resolve().parent
page = root / "index.html"
data = json.loads((root / "trace.json").read_text())
assert [c.name for c in CASES] == [r["name"] for r in data["regression"]]
for case, row in zip(CASES, data["regression"]):
    assert [guard(case, p) for p in ("legacy", "amount", "snapshot")] == [
        row[k] for k in ("before", "amount", "after")
    ]
payload = json.dumps(data, ensure_ascii=False, indent=2).replace("<", r"\u003c")
html = page.read_text()
updated, n = re.subn(
    r'(<script id="fixture" type="application/json">).*?(</script>)',
    lambda m: m[1] + payload + m[2],
    html,
    flags=re.DOTALL,
)
if n != 1:
    raise ValueError("Expected exactly one trace fixture")
page.write_text(updated)
