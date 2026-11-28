#!/usr/bin/env python3
"""Tell Isaac's phone that a scan finished, through the Worker and Firebase.

  python3 tools/notify.py [<date>]       uses the run record's summary; quiet when nothing was kept
  python3 tools/notify.py --test         sends a test notification

The Sprite calls the Worker's /api/agent/notify through the Sprites gateway (no key on the Sprite);
the Worker sends the push to every phone that signed in. Standard library only.
"""
import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quiet import quiet_now  # noqa: E402

HERE = Path(__file__).resolve().parent.parent


def send(title, body):
    if quiet_now():
        print("quiet hours in Kampala (22:00 to 07:00): no push now; the 08:00 nudge covers it")
        return
    cfg = json.loads((HERE / "config.json").read_text())
    req = urllib.request.Request(
        f"{cfg['gateway']}/api/agent/notify", method="POST",
        data=json.dumps({"title": title, "body": body, "open": "jobs"}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "job-agent/0.1 (Sprite hacksgiving)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"notify failed: HTTP {e.code} {e.read().decode()[:300]}")
    print(f"notified the phone: sent to {out.get('sent', 0)} of {out.get('devices', 0)} devices"
          + (f" ({out['note']})" if out.get("note") else "") + (f" errors: {out['errors']}" if out.get("errors") else ""))


def main():
    if sys.argv[1:] == ["--test"]:
        return send("Job agent", "Test from Sprite hacksgiving: notifications work.")
    date = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
    run = json.loads((HERE / "state" / "runs" / f"{date}.json").read_text())
    if not run.get("kept"):
        print("nothing new kept, so no notification")
        return
    send(f"{run['kept']} new job{'s' if run['kept'] != 1 else ''} scored", run["summary"])


if __name__ == "__main__":
    main()
