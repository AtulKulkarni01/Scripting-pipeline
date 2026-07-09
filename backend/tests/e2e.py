"""End-to-end scenario tests against a running API (uvicorn on :8000).

Covers: validation errors, feasibility warnings, the full generate->review->
sign-off->export flow, HITL immutability rules (409s), feedback-memory
regeneration, and bulk-scope regeneration.

  python -m backend.tests.e2e            # runs everything incl. generation
  python -m backend.tests.e2e --fast     # skips LLM-dependent scenarios
"""

import json
import sys

import httpx

BASE = "http://localhost:8000"
GOOD_BRIEF = json.loads(open("samples/brief_3_caching_short.json", encoding="utf-8").read())

passed, failed = 0, 0


def check(name: str, condition: bool, detail: str = ""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


def main(fast: bool) -> None:
    client = httpx.Client(base_url=BASE, timeout=600)

    print("== scenario: invalid briefs are rejected (422) ==")
    bad_split = {**GOOD_BRIEF, "audience_split": {"beginner": 70, "advanced": 20}}
    check("split must sum to 100", client.post("/briefs", json=bad_split).status_code == 422)
    bad_agenda = {**GOOD_BRIEF, "agenda": []}
    check("empty agenda rejected", client.post("/briefs", json=bad_agenda).status_code == 422)
    overlap = {**GOOD_BRIEF, "topics_covered": [GOOD_BRIEF["agenda"][0]]}
    check("agenda/covered overlap rejected",
          client.post("/briefs", json=overlap).status_code == 422)

    print("== scenario: inconsistent brief surfaces warnings ==")
    dense = {**GOOD_BRIEF,
             "agenda": [f"topic {i}" for i in range(10)], "duration_minutes": 30}
    res = client.post("/briefs", json=dense)
    codes = [w["code"] for w in res.json().get("warnings", [])]
    check("dense agenda warned", res.status_code == 201 and "AGENDA_TOO_DENSE" in codes,
          f"got {codes}")

    long_dur = {**GOOD_BRIEF, "duration_minutes": 500}
    codes = [w["code"] for w in client.post("/briefs", json=long_dur).json()["warnings"]]
    check("absurd duration warned", "DURATION_OUT_OF_RANGE" in codes, f"got {codes}")

    if fast:
        print("\n(fast mode: skipping generation scenarios)")
        _summary()
        return

    print("== scenario: full happy path (generates a real script) ==")
    brief_id = client.post("/briefs", json=GOOD_BRIEF).json()["id"]
    script = client.post(f"/briefs/{brief_id}/generate").json()
    segs = script["segments"]
    check("script generated", len(segs) == len(GOOD_BRIEF["agenda"]) + 2,
          f"{len(segs)} segments")
    check("quality report attached", script["quality_report"] is not None)
    check("candidates stored", any(s["candidates"] for s in segs))
    times = sum(s["time_minutes"] for s in segs)
    check("timing sums to brief", abs(times - GOOD_BRIEF["duration_minutes"]) <= 6,
          f"{times} min")

    sid = script["id"]

    print("== scenario: sign-off blocked until all approved (409) ==")
    check("premature sign-off 409", client.post(f"/scripts/{sid}/approve").status_code == 409)
    check("premature export 409", client.get(f"/scripts/{sid}/export").status_code == 409)

    print("== scenario: manual edit is captured ==")
    target = segs[1]
    blocks = target["blocks"]
    blocks[0]["content"] = "EDITED BY INSTRUCTOR: " + blocks[0]["content"]
    res = client.patch(f"/scripts/{sid}/segments/{target['id']}", json={"blocks": blocks})
    check("edit saved", res.status_code == 200 and res.json()["status"] == "edited")

    print("== scenario: regeneration with feedback (feedback memory)  ==")
    res = client.post(
        f"/scripts/{sid}/segments/{segs[2]['id']}/regenerate",
        json={"feedback": "Too formal — talk like you're pairing with a friend.",
              "scope": "segment"},
    )
    check("regen ok", res.status_code == 200, res.text[:200])

    print("== scenario: approved segments are immutable (409) ==")
    client.post(f"/scripts/{sid}/segments/{segs[0]['id']}/approve")
    res = client.post(f"/scripts/{sid}/segments/{segs[0]['id']}/regenerate",
                      json={"feedback": "x", "scope": "segment"})
    check("regen on approved 409", res.status_code == 409)
    res = client.patch(f"/scripts/{sid}/segments/{segs[0]['id']}",
                       json={"blocks": blocks})
    check("edit on approved 409", res.status_code == 409)

    print("== scenario: bulk regen skips approved+edited segments ==")
    res = client.post(
        f"/scripts/{sid}/segments/{segs[3]['id']}/regenerate",
        json={"feedback": "Add one more concrete real-world example.",
              "scope": "all_unapproved"},
    )
    changed_ids = {s["id"] for s in res.json()}
    check("bulk regen ran", res.status_code == 200)
    check("approved skipped", segs[0]["id"] not in changed_ids)
    check("edited skipped", target["id"] not in changed_ids)

    print("== scenario: approve all -> sign off -> export ==")
    script = client.get(f"/scripts/{sid}").json()
    for s in script["segments"]:
        client.post(f"/scripts/{sid}/segments/{s['id']}/approve")
    res = client.post(f"/scripts/{sid}/approve")
    check("sign-off ok", res.status_code == 200 and res.json()["status"] == "approved")
    res = client.get(f"/scripts/{sid}/export")
    check("export ok", res.status_code == 200 and "# " in res.json()["markdown"])
    res = client.post(f"/scripts/{sid}/segments/{segs[2]['id']}/regenerate",
                      json={"feedback": "x", "scope": "segment"})
    check("signed-off script immutable", res.status_code == 409)

    _summary()


def _summary() -> None:
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(fast="--fast" in sys.argv)
