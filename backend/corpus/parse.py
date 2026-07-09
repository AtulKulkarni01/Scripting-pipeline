"""Parse the real Scaler cue-card corpus (cue_card_data.xlsx) into derived,
anonymized JSON used by the pipeline (few-shot exemplars) and evals (golden set).

Raw xlsx contains instructor names/emails, so it is never committed; only the
derived files below are. Run once:  python -m backend.corpus.parse

Outputs (backend/corpus/data/):
  exemplars.json  — per-module, high-rated teaching cards used as few-shot
                    format/register anchors in segment prompts
  golden.json     — full scripts rated >= 4.9, used by the Tier-3 eval
"""

import json
import re
from pathlib import Path

import openpyxl

XLSX = Path(__file__).resolve().parents[2] / "cue_card_data.xlsx"
DATA_DIR = Path(__file__).resolve().parent / "data"

GOLDEN_MIN_RATING = 4.9
EXEMPLAR_MIN_RATING = 4.85
# Cards with implausible durations are metadata noise, not teaching content.
CARD_MINUTES_RANGE = (1, 45)

_CARD_META = re.compile(
    r"title:\s*(?P<title>.*?)\n.*?duration:\s*(?P<duration>\d+)", re.S
)
_PII = re.compile(r"Select Instructor:.*|instructor:.*@.*", re.I)


def parse_script(content: str) -> list[dict]:
    """Split one script's markdown into cards: {title, minutes, body}."""
    cards = []
    parts = re.split(r"^---\s*$", content, flags=re.M)
    # parts alternate: [preamble, meta1, body1, meta2, body2, ...]
    for meta, body in zip(parts[1::2], parts[2::2]):
        m = _CARD_META.search(meta)
        if not m:
            continue
        minutes = int(m.group("duration")) / 60  # durations are stored in seconds
        body = _PII.sub("", body).strip()
        if body:
            cards.append({
                "title": m.group("title").strip(),
                "minutes": round(minutes, 1),
                "body": body,
            })
    return cards


def is_teaching_card(card: dict) -> bool:
    """Exemplars should show teaching, not logistics (agenda/backlog/break/quiz)."""
    skip = ("agenda", "backlog", "break", "quiz", "doubt")
    lo, hi = CARD_MINUTES_RANGE
    return (
        not any(w in card["title"].lower() for w in skip)
        and lo <= card["minutes"] <= hi
        and len(card["body"]) > 400
    )


def main() -> None:
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb["cue_card_data"]

    exemplars: dict[str, list[dict]] = {}   # module -> teaching cards
    golden: list[dict] = []

    for row in ws.iter_rows(min_row=2, values_only=True):
        content, topic, module, rating = row[0], row[4], row[5], row[6]
        if not content or not module:
            continue
        try:
            rating = float(rating)
        except (TypeError, ValueError):
            continue

        cards = parse_script(content)
        if not cards:
            continue

        if rating >= EXEMPLAR_MIN_RATING:
            teaching = [c for c in cards if is_teaching_card(c)]
            exemplars.setdefault(module, []).extend(
                {**c, "topic": topic, "rating": rating} for c in teaching[:2]
            )
        if rating >= GOLDEN_MIN_RATING:
            golden.append({
                "topic": topic, "module": module, "rating": rating, "cards": cards,
            })

    # Keep the best few exemplars per module, highest-rated first.
    for module, cards in exemplars.items():
        cards.sort(key=lambda c: -c["rating"])
        exemplars[module] = cards[:6]

    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "exemplars.json").write_text(
        json.dumps(exemplars, indent=1), encoding="utf-8")
    (DATA_DIR / "golden.json").write_text(
        json.dumps(golden, indent=1), encoding="utf-8")

    n_ex = sum(len(v) for v in exemplars.values())
    print(f"exemplars: {n_ex} cards across {len(exemplars)} modules")
    print(f"golden set: {len(golden)} scripts (rating >= {GOLDEN_MIN_RATING})")


if __name__ == "__main__":
    main()
