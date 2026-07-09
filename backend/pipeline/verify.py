"""Gate step VERIFY — LLM code verification with auto-fix.

A dedicated call (separate from critique, so it does one job with full
attention) reviews the script's code blocks in teaching order: syntax errors,
references to tables/variables never created earlier, bugs, and narration
claims that don't match what the code would do. Bugs it can fix confidently it
fixes; the rest it flags for the reviewer.
"""

from pydantic import BaseModel

from backend.app.enums import BlockType, VerificationStatus
from backend.app.schemas import Block, SegmentDraft, Verification
from .llm import complete_structured

SYSTEM = (
    "You are a meticulous code reviewer for live-coding class material. The code "
    "blocks below run as ONE cumulative session, in order — later blocks may use "
    "tables/variables defined in earlier ones, never the reverse. Review each "
    "block: syntax, undefined references, bugs, and whether the surrounding "
    "narration's claims match what the code would actually do. If a block has a "
    "bug you can fix with confidence, return the corrected code. If something is "
    "wrong but the fix isn't certain, flag it instead. Do not rewrite working code."
)


class BlockVerdict(BaseModel):
    index: int                                    # position in the code-block list
    status: VerificationStatus
    notes: str                                    # what was wrong / why flagged
    fixed_content: str | None = None              # full replacement block content


class VerifyReport(BaseModel):
    verdicts: list[BlockVerdict]


async def verify_code(segments: list[SegmentDraft]) -> int:
    """Verify (and fix in place) all code blocks across the script.

    Returns the number of blocks that were fixed or flagged."""
    code_blocks: list[Block] = []
    listing: list[str] = []
    for seg in segments:
        for block in seg.blocks:
            if block.type == BlockType.CODE_WALKTHROUGH:
                idx = len(code_blocks)
                code_blocks.append(block)
                listing.append(f"--- block {idx} (segment: {seg.agenda_item or seg.kind}) ---\n"
                               f"{block.content}")

    if not code_blocks:
        return 0

    report = await complete_structured(
        SYSTEM, "\n\n".join(listing), VerifyReport, temperature=0.0,
    )

    changed = 0
    for verdict in report.verdicts:
        if not 0 <= verdict.index < len(code_blocks):
            continue
        block = code_blocks[verdict.index]
        block.verification = Verification(status=verdict.status, notes=verdict.notes)
        if verdict.status == VerificationStatus.FIXED and verdict.fixed_content:
            block.content = verdict.fixed_content
            changed += 1
        elif verdict.status == VerificationStatus.FLAGGED:
            changed += 1
    # Blocks the model didn't mention count as passed.
    for block in code_blocks:
        if block.verification is None:
            block.verification = Verification(status=VerificationStatus.PASSED, notes="")
    return changed
