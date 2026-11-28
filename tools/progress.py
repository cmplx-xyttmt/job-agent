#!/usr/bin/env python3
"""Turn `claude -p --output-format stream-json --verbose` into one readable line per step.

  claude -p "..." --output-format stream-json --verbose | python3 tools/progress.py

This is the Sprite's side of the demo video, so lines are short, timestamped and plain:
  17:23:04  reading   Ello · Product Engineer, Learning
  17:23:31  scored    Ello · Product Engineer, Learning  ████████░░  78
Anything the agent says in prose shows as a dimmed "note" line. Standard library only.
"""
import json
import re
import shlex
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TITLES = {}  # "ats/slug/id" -> "Company · Title", from today's scan, so reads show names not ids


def load_titles():
    for f in sorted((HERE / "scans").glob("*.json")):
        try:
            for j in json.loads(f.read_text()).get("jobs", []):
                TITLES[f"{j['ats']}/{j['slug']}/{j['id']}"] = f"{j['company']} · {j['title']}"
        except Exception:
            pass


def say(kind, text):
    print(f"{time.strftime('%H:%M:%S')}  {kind:<9} {text}", flush=True)


def bar(v):
    n = max(0, min(10, round((v or 0) / 10)))
    return "█" * n + "░" * (10 - n)


def bash(cmd):
    try:
        parts = shlex.split(cmd)
    except ValueError:
        parts = cmd.split()
    if "boards.py" in cmd and "text" in parts:
        i = parts.index("text")
        key = "/".join(parts[i + 1:i + 4])
        return say("reading", TITLES.get(key, key))
    if "boards.py" in cmd and "archive" in parts:
        return None  # the "scored" line covers it
    if "state.py" in cmd and "put-posting" in parts:
        try:
            p = json.loads(parts[parts.index("put-posting") + 1])
            v = p.get("readiness", {}).get("value")
            flag = "  → deep dive" if p.get("dive") else ""
            return say("scored", f"{p['company']} · {p['title']}  {bar(v)} {v}{flag}")
        except Exception:
            return say("scored", "a posting")
    if "state.py" in cmd and "propose" in parts:
        try:
            c = json.loads(parts[parts.index("propose") + 1])
            return say("found", f"new company to watch: {c.get('company')}")
        except Exception:
            return say("found", "a new company to watch")
    if re.search(r"\b(cat|head|sed|ls|grep|jq|python3 -c)\b", cmd) and "scans/" in cmd:
        return say("triage", "going through today's scan")
    if "runs/" in cmd:
        return say("saving", "the run record")
    if "gaps.py" in cmd:
        for verb, text in (("cards", "sending recall cards to the phone"), ("course", "sending a course to acu-primer"),
                           ("done", "telling the phone the plan is ready")):
            if f"gaps.py {verb}" in cmd:
                return say(verb, text)
    return None


def main():
    load_titles()
    say("start", "Claude Code is starting")
    for line in sys.stdin:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        t = ev.get("type")
        if t == "assistant":
            for block in ev.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    name, inp = block.get("name"), block.get("input", {})
                    if name == "Bash":
                        bash(inp.get("command", ""))
                    elif name in ("WebSearch",):
                        say("searching", inp.get("query", ""))
                    elif name in ("WebFetch",):
                        say("fetching", inp.get("url", ""))
                    elif name == "Read" and "profile.md" in inp.get("file_path", ""):
                        say("reading", "the profile")
                    elif name == "Write" and "runs/" in inp.get("file_path", ""):
                        say("saving", "the run record")
                elif block.get("type") == "text" and block.get("text", "").strip():
                    first = block["text"].strip().splitlines()[0]
                    say("note", first[:110])
        elif t == "result":
            secs = (ev.get("duration_ms") or 0) / 1000
            say("done", f"{ev.get('result', '').strip()[:200]}  ({secs / 60:.1f} min)")


if __name__ == "__main__":
    main()
