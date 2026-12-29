"""Keep each install independent. Run with --check before publishing."""

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
pairs = (("shared.py", "scripts/shared.py"), ("export.md", "references/export.md"))
for skill in sorted((root / "skills").iterdir()):
    if not (skill / "SKILL.md").is_file():
        continue
    for src, dst in pairs:
        target = skill / dst
        data = (root / "tools" / src).read_bytes()
        if "--check" in sys.argv:
            if target.read_bytes() != data:
                raise SystemExit(f"Out of sync: {target}")
        else:
            target.write_bytes(data)
