#!/usr/bin/env python3
"""Safe writes for a deep dive's files, so the model never hand-edits JSON.

  python3 tools/dive.py save <posting-id> '<dive json>'    state/dives/<id>/dive.json
  python3 tools/dive.py plan <posting-id> '<plan json>'    state/dives/<id>/plan.json
  python3 tools/dive.py show <posting-id>                  print dive.json and plan.json

Standard library only.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STAGES = {"quiz", "plan", "done"}
GRADES = {"right", "partly", "missed"}


def folder(pid):
    if not re.fullmatch(r"[a-z0-9-]+", pid):
        raise SystemExit(f"bad posting id: {pid}")
    d = HERE / "state" / "dives" / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def write(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def save(pid, raw):
    d = json.loads(raw)
    if d.get("stage") not in STAGES:
        raise SystemExit(f"stage must be one of {sorted(STAGES)}")
    for q in d.get("questions", []):
        if q.get("grade") not in GRADES or not q.get("question") or "answer" not in q:
            raise SystemExit(f"each question needs question, answer and a grade in {sorted(GRADES)}")
    write(folder(pid) / "dive.json", d)
    print(f"saved dive {pid}: stage {d['stage']}, {len(d.get('questions', []))} answered")


def plan(pid, raw):
    p = json.loads(raw)
    for k in ("readiness", "summary", "gaps"):
        if k not in p:
            raise SystemExit(f"plan is missing {k}")
    for g in p["gaps"]:
        if g.get("size") not in ("small", "big") or not g.get("actions"):
            raise SystemExit(f"gap {g.get('skill')} needs size small|big and actions")
    write(folder(pid) / "plan.json", p)
    print(f"saved plan {pid}: {len(p['gaps'])} gaps, readiness {p['readiness'].get('after')}")


def show(pid):
    d = folder(pid)
    for name in ("dive.json", "plan.json"):
        if (d / name).exists():
            print(f"--- {name}\n{(d / name).read_text()}")


if __name__ == "__main__":
    a = sys.argv[1:]
    cmds = {"save": (save, 2), "plan": (plan, 2), "show": (show, 1)}
    if not a or a[0] not in cmds or len(a) - 1 != cmds[a[0]][1]:
        raise SystemExit(__doc__)
    cmds[a[0]][0](*a[1:])
