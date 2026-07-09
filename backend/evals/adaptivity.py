"""Tier 2b — the level-adaptivity eval (the assignment's explicit test).

Generate the same brief at 80/20 and 20/80 beginner/advanced; a blind judge
(both orders) must identify which script targets beginners, and we report a
structured diff of how the two differ.
"""

from pydantic import BaseModel

from backend.app.schemas import Brief, SegmentDraft
from backend.evals.judge import pairwise
from backend.pipeline.gate import _render_script
from backend.pipeline.llm import complete_structured


class AdaptivityDiff(BaseModel):
    vocabulary: str        # how the beginner version's vocabulary differs
    assumed_knowledge: str
    code_depth: str
    pacing: str


async def adaptivity_eval(
    brief_beginner: Brief,
    segments_beginner: list[SegmentDraft],
    brief_advanced: Brief,
    segments_advanced: list[SegmentDraft],
) -> dict:
    text_b = _render_script(segments_beginner)
    text_a = _render_script(segments_advanced)

    # Blind identification, position-bias controlled. Compare the first ~8k
    # chars of each (opening + first topic): level targeting is loudest there,
    # and full 20k+20k inputs dilute judge attention into position bias.
    winner = await pairwise(
        text_b[:8000], text_a[:8000],
        "One of these script excerpts was written for a mostly-BEGINNER "
        "audience, the other for a mostly-ADVANCED one. Judge by what each "
        "assumes the audience already knows. Which (A or B) targets the "
        "BEGINNER audience?",
    )
    identified = winner == "A"   # beginner text was passed as A

    diff = await complete_structured(
        "You analyze differences between two class scripts on the same topic.",
        "Script ONE (beginner-targeted):\n" + text_b[:6000] +
        "\n\nScript TWO (advanced-targeted):\n" + text_a[:6000] +
        "\n\nDescribe concretely how ONE differs from TWO in each field.",
        AdaptivityDiff, temperature=0.0,
    )

    return {
        "judge_identified_beginner": identified,
        "judge_verdict": winner,   # 'tie' means position bias detected
        "diff": diff.model_dump(),
    }
