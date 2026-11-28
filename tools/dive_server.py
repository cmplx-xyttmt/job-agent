#!/usr/bin/env python3
"""The deep-dive server: the Worker calls it on the Sprite's URL, one request per turn.

  POST /dive/<posting-id>   header x-dive-key: <key>
       body {"posting": {...}, "message": "<his answer>" | null}     (null starts the dive)
    -> {"reply", "stage", "done", "questions", "plan", "seconds"}
  GET  /health              -> {"ok": true}

Runs as a Sprite service on port 8080 (bin/install-service), so a request to the URL wakes the Sprite
and starts it. Each turn runs Claude Code with the deep-dive skill, resuming that dive's session.
The key lives in ~/.config/job-agent/dive_key on the Sprite, never in the repo; the Worker holds the
same key as a secret. Standard library only.
"""
import hmac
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


def turn(pid, posting, message):
    d = HERE / "state" / "dives" / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "posting.json").write_text(json.dumps(posting, indent=1, ensure_ascii=False))
    session_file = d / "session"
    start = message is None
    if start:  # a fresh start replaces any earlier dive on this posting
        for name in ("session", "dive.json", "plan.json"):
            (d / name).unlink(missing_ok=True)
        prompt = f"Run the deep-dive skill: Start the deep dive for posting {pid}."
    else:
        prompt = f"Run the deep-dive skill for posting {pid}. His answer:\n\n{message}"
    cmd = ["claude", "-p", prompt, "--output-format", "json", "--dangerously-skip-permissions"]
    if session_file.exists():
        cmd += ["--resume", session_file.read_text().strip()]
    log(f"turn      {pid}: {'start (research + first question)' if start else 'answer received'}")
    t0 = time.time()
    out = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=TURN_TIMEOUT)
    secs = round(time.time() - t0, 1)
    try:
        res = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError(f"claude failed: {out.stderr[-400:] or out.stdout[-400:]}")
    if res.get("session_id"):
        session_file.write_text(res["session_id"])
    dive = read_json(d / "dive.json") or {}
    plan = read_json(d / "plan.json")
    stage = dive.get("stage", "quiz")
    log(f"replied   {pid}: stage {stage}, {len(dive.get('questions', []))} answered, {secs}s")
    return {
        "reply": (res.get("result") or "").strip(),
        "stage": stage,
        "done": stage == "done",
        "questions": dive.get("questions", []),
        "company": dive.get("company"),
        "plan": plan,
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

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        m = re.fullmatch(r"/dive/([a-z0-9-]+)", self.path)
        if not m:
            return self.send(404, {"error": "not found"})
        key = KEY_FILE.read_text().strip() if KEY_FILE.exists() else ""
        if not key or not hmac.compare_digest(self.headers.get("x-dive-key", ""), key):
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

    def log_message(self, *args):  # quiet: our own log() lines say what matters
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    log(f"listening on :{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
