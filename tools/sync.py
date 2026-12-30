"""Keep each install independent. Run with --check before publishing."""

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
suite = root / "skills/adsteward-ads"
modules = {
    "google-ads-audit": "google_campaigns",
    "negative-keyword-guard": "search_terms",
    "pmax-product-audit": "products",
    "meta-ads-audit": "meta_funnel",
    "meta-creative-fatigue": "creative_fatigue",
    "ads-scaling-advisor": "scaling",
}


def sync(source, target):
    data = source.read_bytes()
    if "--check" in sys.argv:
        if not target.is_file() or target.read_bytes() != data:
            raise SystemExit(f"Out of sync: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


pairs = (("shared.py", "scripts/shared.py"), ("export.md", "references/export.md"))
for skill in sorted((root / "skills").iterdir()):
    if not (skill / "SKILL.md").is_file():
        continue
    for src, dst in pairs:
        sync(root / "tools" / src, skill / dst)

# Skills clients may install a single folder. Bundle code and synthetic inputs
# directly, without nested SKILL.md files that would register duplicate triggers.
sync(
    root / "skills/negative-keyword-guard/scripts/read_summary.py",
    suite / "scripts/read_summary.py",
)
for slug, module in modules.items():
    skill = root / "skills" / slug
    sync(skill / "scripts/review.py", suite / "scripts" / f"{module}.py")
    baseline = "history.csv" if slug == "negative-keyword-guard" else "previous.csv"
    for name in ("current.csv", baseline):
        sync(skill / "assets" / name, suite / "assets" / slug / name)
