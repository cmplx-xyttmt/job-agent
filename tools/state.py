#!/usr/bin/env python3
"""Small, safe writes to the agent's state files, so the model never hand-edits JSON.

  python3 tools/state.py put-posting '<posting json>'   add or replace state/postings.json[id]
  python3 tools/state.py propose '<company json>'       add to state/proposals.json (by ats+slug)
  python3 tools/state.py show [<id>]                    print all posting ids, or one posting
  python3 tools/state.py mark-seen <scan file>          add every job URL in a scan to state/seen.json

Standard library only.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STATE = HERE / "state"
REQUIRED = ["id", "company", "title", "url", "target", "requires", "readiness", "one_line"]


def load(name, empty):
    p = STATE / name
    return json.loads(p.read_text()) if p.exists() else empty


def save(name, data):
    STATE.mkdir(exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, STATE / name)  # atomic, so a crash never leaves half a file


def put_posting(raw):
    p = json.loads(raw)
    missing = [k for k in REQUIRED if k not in p]
    if missing:
        raise SystemExit(f"posting is missing {missing}")
    for r in p["requires"]:
        if not r.get("quote"):
            raise SystemExit(f"requirement {r.get('skill')} has no quote")
    postings = load("postings.json", {})
    old = postings.get(p["id"], {})
    p.setdefault("status", old.get("status", "new"))  # never reset a status Isaac changed
    postings[p["id"]] = {**old, **p}
    save("postings.json", postings)
    print(f"saved {p['id']} ({p['readiness'].get('value')})")


def propose(raw):
    c = json.loads(raw)
    props = load("proposals.json", [])
    if any(x["ats"] == c["ats"] and x["slug"] == c["slug"] for x in props):
        print(f"already proposed: {c['company']}")
        return
    props.append({**c, "status": "pending"})
    save("proposals.json", props)
    print(f"proposed {c['company']}")


def show(pid=None):
    postings = load("postings.json", {})
    if pid:
        print(json.dumps(postings[pid], indent=1, ensure_ascii=False))
    else:
        for k, v in sorted(postings.items(), key=lambda kv: -kv[1]["readiness"].get("value", 0)):
            print(f"{v['readiness'].get('value', 0):>3}  {k}  {'(dive)' if v.get('dive') else ''}")


def mark_seen(scan_file):
    jobs = json.loads(Path(scan_file).read_text()).get("jobs", [])
    seen = set(load("seen.json", []))
    before = len(seen)
    seen |= {j["url"].rstrip("/") for j in jobs}
    save("seen.json", sorted(seen))
    print(f"seen: {before} -> {len(seen)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    cmds = {"put-posting": (put_posting, 1), "propose": (propose, 1), "show": (show, None), "mark-seen": (mark_seen, 1)}
    if not a or a[0] not in cmds:
        raise SystemExit(__doc__)
    fn, n = cmds[a[0]]
    if n is not None and len(a) - 1 != n:
        raise SystemExit(__doc__)
    fn(*a[1:])
