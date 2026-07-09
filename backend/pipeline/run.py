"""The full pipeline: Brief -> plan -> segments (best-of-N) -> quality gate.

This is the whole orchestration — three function calls in a line. No framework:
one plan call, N concurrent segment calls, one gate pass. Used by the API and
runnable standalone:  python -m backend.pipeline.run samples/brief_1.json
"""

import asyncio
import json
import sys
from dataclasses import dataclass, field

from backend.app.config import settings
from backend.app.schemas import Brief, Candidate, SegmentDraft, SessionPlan
from backend.pipeline.gate import QualityReport, run_gate
from backend.pipeline.generate import generate_all_segments
from backend.pipeline.plan import make_plan


@dataclass
class PipelineResult:
    plan: SessionPlan
    segments: list[SegmentDraft]
    candidates: list[list[Candidate]]        # per segment, the losing drafts
    quality_report: QualityReport | None
    annotations: dict[int, list[dict]] = field(default_factory=dict)


async def run_pipeline(brief: Brief) -> PipelineResult:
    plan = await make_plan(brief)

    generated = await generate_all_segments(brief, plan)
    segments = [seg for seg, _ in generated]
    candidates = [cands for _, cands in generated]

    report, annotations = None, {}
    if settings.enable_gate:
        segments, report, annotations = await run_gate(brief, plan, segments)

    return PipelineResult(
        plan=plan, segments=segments, candidates=candidates,
        quality_report=report, annotations=annotations,
    )


def render_markdown(result: PipelineResult, brief: Brief) -> str:
    """Export a script as teach-from markdown (cue-card style)."""
    lines = [f"# {brief.topic}\n"]
    for seg in result.segments:
        title = seg.agenda_item or seg.kind.replace("_", " ").title()
        lines.append(f"\n---\n## {title}  ·  {seg.time_minutes} min\n")
        for b in seg.blocks:
            if b.type == "checkpoint" and b.choices:
                lines.append(f"**Checkpoint ({b.est_minutes:g} min):** {b.content}\n")
                lines += [f"- {c}" for c in b.choices]
                lines.append("")
            else:
                lines.append(f"{b.content}\n")
    return "\n".join(lines)


async def _main(path: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # keep piped output UTF-8 on Windows
    brief = Brief.model_validate(json.loads(open(path, encoding="utf-8").read()))
    result = await run_pipeline(brief)
    print(render_markdown(result, brief))
    if result.quality_report:
        print("\n=== QUALITY REPORT ===")
        print(result.quality_report.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1]))
