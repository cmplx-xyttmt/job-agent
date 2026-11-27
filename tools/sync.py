#!/usr/bin/env python3
"""Send a scan's results to the acu-primer Worker, through the Sprites gateway.

  python3 tools/sync.py [<date>]      the run record for <date> (default today) and every posting

The Sprite holds no key: it calls the gateway, and the gateway adds the Worker's key
(the "acu-primer" Custom API connector). The connector id lives in config.json.
Standard library only.
"""
import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def main():
    date = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
    cfg = json.loads((HERE / "config.json").read_text())
    run = json.loads((HERE / "state" / "runs" / f"{date}.json").read_text())
    postings = json.loads((HERE / "state" / "postings.json").read_text()) if (HERE / "state" / "postings.json").exists() else {}
    proposals = json.loads((HERE / "state" / "proposals.json").read_text()) if (HERE / "state" / "proposals.json").exists() else []
    body = json.dumps({"run": run, "postings": list(postings.values()),
                       "proposals": [p for p in proposals if p.get("status", "pending") == "pending"]}).encode()
    req = urllib.request.Request(f"{cfg['gateway']}/api/agent/scan", data=body, method="PUT",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "job-agent/0.1 (Sprite hacksgiving)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            saved = json.loads(r.read())["saved"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"sync failed: HTTP {e.code} {e.read().decode()[:300]}")
    print(f"synced to the Worker: run {saved['run']}, {saved['postings']} postings, {saved['proposals']} proposals")


if __name__ == "__main__":
    main()
