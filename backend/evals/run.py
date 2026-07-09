"""The eval harness CLI — run every tier against a brief and emit a report.

  python -m backend.evals.run samples/brief_1.json
  python -m backend.evals.run samples/brief_1.json --adaptivity-pair samples/brief_2.json

Generates the script, runs Tier 1 (deterministic), Tier 2 (judge + calibration),
Tier 3 (golden set), computes the go/no-go gate, and writes JSON + a readable
summary to eval_reports/.
"""

import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path

from backend.app.config import settings
from backend.app.schemas import Brief
from backend.evals.adaptivity import adaptivity_eval
from backend.evals.deterministic import all_passed, run_checks
from backend.evals.golden import golden_eval
from backend.evals.judge import calibration_ok, judge_script
from backend.pipeline.run import run_pipeline

REPORT_DIR = Path("eval_reports")


def _load_brief(path: str) -> Brief:
    return Brief.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


async def evaluate(brief_path: str, adaptivity_pair: str | None) -> dict:
    brief = _load_brief(brief_path)
    result = await run_pipeline(brief)
    segments = result.segments

    # Tier 1 — deterministic.
    checks = run_checks(brief, segments)
    tier1_pass = all_passed(checks)

    # Tier 2 — judge, with calibration guard.
    cal_ok, cal_detail = await calibration_ok(brief, segments)
    score = await judge_script(brief, segments)

    # Tier 3 — golden set.
    golden = await golden_eval(brief, segments)

    # Tier 2b — adaptivity (needs the paired brief).
    adaptivity = None
    if adaptivity_pair:
        pair_brief = _load_brief(adaptivity_pair)
        pair_result = await run_pipeline(pair_brief)
        beginner_first = (brief.audience_split["beginner"]
                          >= pair_brief.audience_split["beginner"])
        b_brief, b_segs = (brief, segments) if beginner_first else (pair_brief, pair_result.segments)
        a_brief, a_segs = (pair_brief, pair_result.segments) if beginner_first else (brief, segments)
        adaptivity = await adaptivity_eval(b_brief, b_segs, a_brief, a_segs)

    # Go/no-go gate.
    gate_pass = (
        tier1_pass
        and cal_ok
        and score.mean() >= settings.judge_pass_mean
        and score.min_dim() >= settings.judge_min_dimension
    )

    return {
        "brief": brief_path,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tier1": {"passed": tier1_pass, "checks": [c.model_dump() for c in checks]},
        "tier2": {
            "judge_reliable": cal_ok,
            "calibration": cal_detail,
            "scores": score.model_dump(),
            "mean": round(score.mean(), 2),
        },
        "tier2b_adaptivity": adaptivity,
        "tier3_golden": golden,
        "pipeline_quality_report": (
            result.quality_report.model_dump() if result.quality_report else None
        ),
        "gate": {
            "ready_for_instructor": gate_pass,
            "rule": f"tier1 pass AND judge reliable AND mean >= {settings.judge_pass_mean} "
                    f"AND min dimension >= {settings.judge_min_dimension}",
        },
    }


def _print_summary(report: dict) -> None:
    print(f"\n=== EVAL: {report['brief']} ===")
    print(f"Tier 1 (deterministic): {'PASS' if report['tier1']['passed'] else 'FAIL'}")
    for c in report["tier1"]["checks"]:
        print(f"  {'PASS' if c['passed'] else 'FAIL'} {c['name']}: {c['detail']}")
    t2 = report["tier2"]
    print(f"Tier 2 (judge): mean {t2['mean']} — reliable: {t2['judge_reliable']}")
    for dim, val in t2["scores"].items():
        if isinstance(val, int):
            print(f"  {dim}: {val}")
    if report["tier2b_adaptivity"]:
        ad = report["tier2b_adaptivity"]
        print(f"Tier 2b (adaptivity): judge identified beginner script: "
              f"{ad['judge_identified_beginner']} (verdict {ad['judge_verdict']})")
    t3 = report["tier3_golden"]
    if t3.get("available"):
        print(f"Tier 3 (golden vs '{t3['golden_topic']}'): generated mistaken for "
              f"human: {t3['generated_mistaken_for_human']}")
    print(f"GATE: {'READY for instructor review' if report['gate']['ready_for_instructor'] else 'NOT READY'}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("brief")
    parser.add_argument("--adaptivity-pair", default=None)
    args = parser.parse_args()

    report = await evaluate(args.brief, args.adaptivity_pair)

    REPORT_DIR.mkdir(exist_ok=True)
    stem = Path(args.brief).stem
    out = REPORT_DIR / f"{stem}_{datetime.now():%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    _print_summary(report)
    print(f"\nfull report: {out}")


if __name__ == "__main__":
    asyncio.run(main())
