#!/usr/bin/env python3
"""Send a deep dive's gap work to the acu-primer Worker, through the Sprites gateway.

  python3 tools/gaps.py cards  <posting-id> '<{"deck": {...}, "cards": [...]}>'
  python3 tools/gaps.py course <posting-id> <skill> '<{"chapter": {...}, "lessons": [...]}>'
  python3 tools/gaps.py done   <posting-id> '<one sentence>'    the push to the phone

The Worker checks lessons with acu-primer's own schema and checks, and answers 422 with the problems
when something's wrong, so the agent can fix them. Standard library only.
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quiet import quiet_now  # noqa: E402

HERE = Path(__file__).resolve().parent.parent


def call(method, path, body):
    cfg = json.loads((HERE / "config.json").read_text())
    req = urllib.request.Request(f"{cfg['gateway']}{path}", method=method, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "job-agent/0.1 (Sprite hacksgiving)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {"error": f"HTTP {e.code}"}


def cards(pid, raw):
    d = json.loads(raw)
    deck = d["deck"]
    status, out = call("PUT", "/api/agent/cards", {"posting_id": pid, "deck": deck["title"],
                                                    "upload": {"decks": [deck], "cards": [{**c, "deck": deck["id"]} for c in d["cards"]]}})
    if status != 200:
        raise SystemExit(f"cards refused (HTTP {status}): {json.dumps(out)[:600]}")
    print(f"{len(d['cards'])} cards in Recall deck \"{deck['title']}\"")


def course(pid, skill, raw):
    d = json.loads(raw)
    status, out = call("PUT", "/api/agent/course", {"posting_id": pid, "skill": skill, **d})
    if status == 422:
        print("The lessons don't pass the checks yet. Fix these and send again:")
        for p in out.get("problems", []):
            print(f"  - {p}")
        raise SystemExit(1)
    if status != 200:
        raise SystemExit(f"course refused (HTTP {status}): {json.dumps(out)[:600]}")
    print(f"course saved: {out['lessons']} lessons at {out['url']}")


def done(pid, sentence):
    if quiet_now():
        print("quiet hours in Kampala (22:00 to 07:00): no push now; the 08:00 nudge covers it")
        return
    status, out = call("POST", "/api/agent/notify", {"title": "Your plan is ready to work on", "body": sentence, "open": "jobs"})
    print(f"notified ({status}): {out}")


if __name__ == "__main__":
    a = sys.argv[1:]
    cmds = {"cards": (cards, 2), "course": (course, 3), "done": (done, 2)}
    if not a or a[0] not in cmds or len(a) - 1 != cmds[a[0]][1]:
        raise SystemExit(__doc__)
    cmds[a[0]][0](*a[1:])
