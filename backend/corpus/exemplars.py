"""Pick few-shot exemplar cards for a brief's topic.

Simple keyword match against module/topic names — no embeddings needed at this
corpus size. Falls back to the highest-rated cards overall so prompts always
have at least one real format anchor.
"""

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "exemplars.json"


@lru_cache
def _load() -> dict[str, list[dict]]:
    if not DATA.exists():
        return {}
    return json.loads(DATA.read_text(encoding="utf-8"))


def exemplars_for(topic: str, n: int = 2) -> list[dict]:
    """Return up to n teaching cards relevant to `topic`."""
    modules = _load()
    if not modules:
        return []

    words = set(topic.lower().split())
    scored: list[tuple[int, dict]] = []
    for module, cards in modules.items():
        module_words = set(module.lower().split())
        for card in cards:
            overlap = len(words & (module_words | set(card["topic"].lower().split())))
            scored.append((overlap, card))

    scored.sort(key=lambda pair: (-pair[0], -pair[1]["rating"]))
    return [card for _, card in scored[:n]]


def format_exemplars(cards: list[dict]) -> str:
    """Render exemplar cards for inclusion in a segment prompt."""
    if not cards:
        return ""
    parts = ["Here are excerpts from real, highly-rated Scaler class scripts. "
             "Match their register, concreteness and teaching style — do NOT copy "
             "their content:\n"]
    for i, c in enumerate(cards, 1):
        body = c["body"][:1500]
        parts.append(f"--- exemplar {i} (from a class on {c['topic']}) ---\n{body}\n")
    return "\n".join(parts)
