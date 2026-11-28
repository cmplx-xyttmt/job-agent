#!/usr/bin/env python3
"""The deep-dive server: the Worker calls it on the Sprite's URL, one request per turn.

  POST /dive/<posting-id>   header x-dive-key: <key>
       body {"posting": {...}, "message": "<his answer>" | null}     (null starts the dive)
    -> {"reply", "stage", "done", "questions", "plan", "seconds"}
  GET  /dive/<posting-id>/progress   (same key) -> {"running", "started", "steps": [{"at", "text"}]}
       what the current (or last) turn has done so far, for the phone's progress lines
  POST /scan                (same key) -> 202 {"started": true}: starts bin/scan in the background.
       The Worker's cron calls this twice a week; the request is what wakes the Sprite, and
       bin/scan holds a Sprite task so the Sprite stays up until the scan is done.
  GET  /health              -> {"ok": true}

Runs as a Sprite service on port 8080 (bin/install-service), so a request to the URL wakes the Sprite
and starts it. Each turn runs Claude Code with the deep-dive skill, resuming that dive's session.
The key lives in ~/.config/job-agent/dive_key on the Sprite, never in the repo; the Worker holds the
same key as a secret. Standard library only.
"""
import difflib
import hmac
import os
import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
KEY_FILE = Path.home() / ".config" / "job-agent" / "dive_key"
LOG = HERE / "logs" / "dives.log"
TURN_TIMEOUT = 300  # seconds; the first turn does web research
LOCKS = {}
LOCKS_GUARD = threading.Lock()


def log(line):
    LOG.parent.mkdir(exist_ok=True)
    stamp = time.strftime("%H:%M:%S")
    with LOG.open("a") as f:
        f.write(f"{stamp}  {line}\n")
    print(f"{stamp}  {line}", flush=True)


def lock_for(pid):
    with LOCKS_GUARD:
        return LOCKS.setdefault(pid, threading.Lock())


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def step_text(name, inp, start=False):
    """One plain line for a tool call, as the phone shows it. None = not worth showing."""
    if name == "WebSearch":
        return f"Searching the web: {inp.get('query', '')}"
    if name == "WebFetch":
        host = re.sub(r"^https?://(www\.)?", "", inp.get("url", "")).split("/")[0]
        return f"Reading {host}"
    if name == "Read":
        f = inp.get("file_path", "")
        if f.endswith("profile.md"):
            return "Reading your profile"
        if f.endswith("posting.json"):
            return "Reading the posting"
        if f.endswith("dive.json"):
            return "Looking at the questions so far"
        return None
    if name in ("Edit", "Write") and inp.get("file_path", "").endswith("profile.md"):
        return "Adding what the quiz showed to your profile"
    if name == "Bash":
        c = inp.get("command", "")
        if "dive.py plan" in c:
            return "Writing your gap plan"
        if "dive.py save" in c:
            return "Saving the first question" if start else "Saving the grade and the next question"
    if name == "Skill":
        return "Opening the deep-dive instructions"
    return None


def write_progress(d, prog):
    tmp = d / "progress.json.tmp"
    tmp.write_text(json.dumps(prog))
    tmp.replace(d / "progress.json")


def checkpoint(comment):
    """A Sprite checkpoint of the whole disk (about 0.1 s, copy-on-write). Returns its version, e.g. "v12"."""
    out = subprocess.run(["sprite-env", "checkpoints", "create", "--comment", comment], capture_output=True, text=True, timeout=60)
    m = re.search(r"Checkpoint (v\d+) created", out.stdout + out.stderr)
    return m.group(1) if m else None


def profile_changes(d):
    """What this dive changed in profile.md: lines added and removed, and the checkpoint to undo it."""
    before = d / "profile.before.md"
    if not before.exists():
        return None
    a = before.read_text().splitlines()
    b = (HERE / "profile.md").read_text().splitlines()
    diff = [l for l in difflib.unified_diff(a, b, lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
    cp = (d / "checkpoint").read_text().strip() if (d / "checkpoint").exists() else None
    return {"checkpoint": cp,
            "added": [l[1:] for l in diff if l.startswith("+")][:20],
            "removed": [l[1:] for l in diff if l.startswith("-")][:20]}


def turn(pid, posting, message):
    d = HERE / "state" / "dives" / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "posting.json").write_text(json.dumps(posting, indent=1, ensure_ascii=False))
    session_file = d / "session"
    start = message is None
    if start:  # a fresh start replaces any earlier dive on this posting
        for name in ("session", "dive.json", "plan.json", "gaps-started", "checkpoint", "profile.before.md"):
            (d / name).unlink(missing_ok=True)
        # The undo point: a checkpoint of the whole Sprite before the dive changes anything, and a copy
        # of the profile to show what the dive changed in it.
        cp = checkpoint(f"before deep dive {pid}")
        if cp:
            (d / "checkpoint").write_text(cp)
            log(f"checkpoint {pid}: {cp} (undo with: sprite checkpoint restore {cp} -s hacksgiving)")
        (d / "profile.before.md").write_text((HERE / "profile.md").read_text())
        prompt = f"Run the deep-dive skill: Start the deep dive for posting {pid}."
    else:
        prompt = f"Run the deep-dive skill for posting {pid}. His answer:\n\n{message}"
    # stream-json gives one event per step, so the phone can show what's happening.
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions"]
    if session_file.exists():
        cmd += ["--resume", session_file.read_text().strip()]
    log(f"turn      {pid}: {'start (research + first question)' if start else 'answer received'}")
    t0 = time.time()
    prog = {"running": True, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "steps": [{"at": 0, "text": "Grading your answer" if not start else "Starting on Sprite hacksgiving"}]}
    write_progress(d, prog)
    proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    timer = threading.Timer(TURN_TIMEOUT, proc.kill)
    timer.start()
    res = None
    try:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        text = step_text(block.get("name"), block.get("input") or {}, start)
                        if text and text != prog["steps"][-1]["text"]:
                            prog["steps"].append({"at": round(time.time() - t0), "text": text})
                            write_progress(d, prog)
                            log(f"step      {pid}: {text}")
            elif ev.get("type") == "result":
                res = ev
        proc.wait()
    finally:
        timer.cancel()
        prog["running"] = False
        write_progress(d, prog)
    secs = round(time.time() - t0, 1)
    if res is None:
        if proc.returncode and proc.returncode < 0:
            raise subprocess.TimeoutExpired(cmd, TURN_TIMEOUT)
        raise RuntimeError(f"claude failed: {proc.stderr.read()[-400:]}")
    if res.get("session_id"):
        session_file.write_text(res["session_id"])
    dive = read_json(d / "dive.json") or {}
    plan = read_json(d / "plan.json")
    stage = dive.get("stage", "quiz")
    log(f"replied   {pid}: stage {stage}, {len(dive.get('questions', []))} answered, {secs}s")
    if stage == "done" and plan and not (d / "gaps-started").exists():
        # The plan is written: close the gaps in the background (cards, and a course per big gap).
        # bin/gaps holds the Sprite up itself; take the hold now so it can't pause in between.
        (d / "gaps-started").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        subprocess.run(["curl", "-s", "--unix-socket", "/.sprite/api.sock", "-H", "Content-Type: application/json",
                        "-X", "PUT", f"http://sprite/v1/tasks/gaps-{pid}", "-d", '{"expire":"5m"}'], capture_output=True)
        subprocess.Popen(["sh", str(HERE / "bin" / "gaps"), pid], cwd=HERE, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"gaps      {pid}: started (cards, and a course per big gap)")
    return {
        "reply": (res.get("result") or "").strip(),
        "stage": stage,
        "done": stage == "done",
        "questions": dive.get("questions", []),
        "company": dive.get("company"),
        "plan": plan,
        "profile_changes": profile_changes(d) if stage == "done" else None,
        "checkpoint": (d / "checkpoint").read_text().strip() if (d / "checkpoint").exists() else None,
        "seconds": secs,
    }


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def keyed(self):
        key = KEY_FILE.read_text().strip() if KEY_FILE.exists() else ""
        return bool(key) and hmac.compare_digest(self.headers.get("x-dive-key", ""), key)

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"ok": True})
        m = re.fullmatch(r"/dive/([a-z0-9-]+)/progress", self.path)
        if m:
            if not self.keyed():
                return self.send(401, {"error": "wrong or missing dive key"})
            f = HERE / "state" / "dives" / m.group(1) / "progress.json"
            return self.send(200, read_json(f) or {"running": False, "steps": []})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path in ("/scan", "/scan?notify=0"):
            if not self.keyed():
                return self.send(401, {"error": "wrong or missing dive key"})
            return self.start_scan(quiet=self.path.endswith("notify=0"))
        m = re.fullmatch(r"/dive/([a-z0-9-]+)", self.path)
        if not m:
            return self.send(404, {"error": "not found"})
        if not self.keyed():
            return self.send(401, {"error": "wrong or missing dive key"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        except ValueError:
            return self.send(400, {"error": "body is not JSON"})
        pid = m.group(1)
        lock = lock_for(pid)
        if not lock.acquire(blocking=False):
            return self.send(409, {"error": "a turn for this dive is still running"})
        try:
            self.send(200, turn(pid, body.get("posting") or {}, body.get("message")))
        except subprocess.TimeoutExpired:
            log(f"timeout   {pid}")
            self.send(504, {"error": "the turn took too long"})
        except Exception as e:  # report, don't crash the server
            log(f"error     {pid}: {e}")
            self.send(500, {"error": str(e)[:300]})
        finally:
            lock.release()

    def start_scan(self, quiet=False):
        # Take the hold before answering, so the Sprite can't pause between this reply and bin/scan
        # taking its own hold. bin/scan renews and drops it.
        subprocess.run(["curl", "-s", "--unix-socket", "/.sprite/api.sock", "-H", "Content-Type: application/json",
                        "-X", "PUT", "http://sprite/v1/tasks/scan", "-d", '{"expire":"5m"}'], capture_output=True)
        running = subprocess.run(["pgrep", "-f", "bin/scan"], capture_output=True).returncode == 0
        if running:
            return self.send(409, {"error": "a scan is already running"})
        env = {**os.environ, **({"NOTIFY": "0"} if quiet else {})}
        subprocess.Popen(["sh", str(HERE / "bin" / "scan")], cwd=HERE, start_new_session=True, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"scan      started over HTTP{' (quiet: no push)' if quiet else ''}")
        self.send(202, {"started": True})

    def log_message(self, *args):  # quiet: our own log() lines say what matters
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    log(f"listening on :{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
