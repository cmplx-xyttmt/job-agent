#!/usr/bin/env python3
"""Read job boards through their public APIs, so /job-scan and /job-dive don't scrape pages.

  python3 tools/boards.py scan                 every board in watchlist.json -> scans/<date>.json
  python3 tools/boards.py hn                   the latest HN "Who is hiring?" thread -> scans/<date>-hn.json
  python3 tools/boards.py text <ats> <slug> <job-id>             print one posting as plain text
  python3 tools/boards.py archive <ats> <slug> <job-id> <posting-id>   save it to postings/<posting-id>.html

scan keeps engineering-shaped titles only (TITLE_IN minus TITLE_OUT) and marks each job
"known" when its URL is already a posting in state/postings.json, so a scan only surfaces new ones.
Location eligibility is not decided here: the text says what it says, and the session reads it.
Standard library only.
"""
import datetime as dt
import html
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TODAY = dt.date.today().isoformat()
UA = {"User-Agent": "job-agent/0.1 (personal job tracker)"}

TITLE_IN = re.compile(r"engineer|developer|scientist|research|architect|learning|\bsre\b|infrastructure|platform|kernel|devops", re.I)
TITLE_OUT = re.compile(r"sales|account (executive|manager)|recruit|marketing|legal|counsel|finance|accountant|"
                       r"customer success|support specialist|intern\b|\bai tutor\b", re.I)


def get(url, data=None):
    req = urllib.request.Request(url, headers=UA, data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


# -- one function per applicant-tracking system: list jobs, and fetch one in full --------

def list_jobs(ats, slug):
    """[{id, title, location, url, published}] for one board."""
    if ats == "greenhouse":
        d = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
        return [{"id": str(j["id"]), "title": j["title"], "location": (j.get("location") or {}).get("name", ""),
                 "url": j["absolute_url"], "published": j.get("updated_at", "")[:10]} for j in d["jobs"]]
    if ats == "ashby":
        d = get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        out = []
        for j in d["jobs"]:
            loc = j.get("location", "")
            extra = [a.get("location", "") for a in j.get("secondaryLocations", []) if a.get("location")]
            if extra:
                loc += " / " + " / ".join(extra)
            if j.get("isRemote"):
                loc += " (remote)"
            out.append({"id": j["id"], "title": j["title"], "location": loc, "url": j["jobUrl"],
                        "published": j.get("publishedAt", "")[:10]})
        return out
    if ats == "lever":
        d = get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        return [{"id": j["id"], "title": j["text"], "location": " / ".join(j["categories"].get("allLocations") or
                 [j["categories"].get("location", "")]) + (" (" + j["workplaceType"] + ")" if j.get("workplaceType") else ""),
                 "url": j["hostedUrl"], "published": dt.date.fromtimestamp(j["createdAt"] / 1000).isoformat()} for j in d]
    if ats == "workable":
        d = get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
        return [{"id": j["shortcode"], "title": j["title"],
                 "location": ", ".join(x for x in [j.get("city"), j.get("country")] if x) + (" (remote)" if j.get("telecommuting") else ""),
                 "url": j["url"], "published": j.get("published_on", "")} for j in d["jobs"]]
    raise SystemExit(f"unknown ats {ats}")


def job_text(ats, slug, job_id):
    """(title, location, url, plain-text description) for one job."""
    if ats == "greenhouse":
        j = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}")
        return j["title"], (j.get("location") or {}).get("name", ""), j["absolute_url"], strip_html(j.get("content"))
    if ats == "ashby":
        for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")["jobs"]:
            if j["id"] == job_id:
                comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
                body = strip_html(j.get("descriptionHtml")) + (f"\n\nCompensation: {comp}" if comp else "")
                return j["title"], j.get("location", ""), j["jobUrl"], body
        raise SystemExit(f"{slug}: no job {job_id} (closed?)")
    if ats == "lever":
        j = get(f"https://api.lever.co/v0/postings/{slug}/{job_id}")
        parts = [strip_html(j.get("description"))]
        for l in j.get("lists", []):
            parts.append(l["text"] + "\n" + strip_html(l["content"]))
        parts.append(strip_html(j.get("additional")))
        return j["text"], j["categories"].get("location", ""), j["hostedUrl"], "\n\n".join(p for p in parts if p)
    if ats == "workable":
        j = get(f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{job_id}")
        loc = j.get("location") or {}
        body = "\n\n".join(strip_html(j.get(k)) for k in ("description", "requirements", "benefits") if j.get(k))
        return j["title"], ", ".join(x for x in [loc.get("city"), loc.get("country")] if x), \
            f"https://apply.workable.com/{slug}/j/{job_id}/", body
    raise SystemExit(f"unknown ats {ats}")


# -- commands -----------------------------------------------------------------------------

def known_urls():
    # The agent keeps its postings in state/postings.json (id -> posting), not the tracker's progress.json.
    # Kept postings, plus every job an earlier run fetched (state/seen.json), so a job the
    # agent rejected once doesn't come back as new the next day.
    urls = set()
    p = HERE / "state" / "postings.json"
    if p.exists():
        urls |= {x.get("url", "").rstrip("/") for x in json.loads(p.read_text()).values()}
    seen = HERE / "state" / "seen.json"
    if seen.exists():
        urls |= set(json.loads(seen.read_text()))
    return urls


def cmd_scan():
    watch = json.loads((HERE / "watchlist.json").read_text())
    known = known_urls()
    found, errors = [], []
    for b in watch["boards"]:
        try:
            jobs = list_jobs(b["ats"], b["slug"])
        except Exception as e:  # one dead board shouldn't stop the scan
            errors.append(f"{b['company']}: {e}")
            continue
        keep = [j for j in jobs if TITLE_IN.search(j["title"]) and not TITLE_OUT.search(j["title"])]
        if b.get("focus"):
            keep = [j for j in keep if re.search(b["focus"], j["title"], re.I)]
        for j in keep:
            found.append({**j, "company": b["company"], "ats": b["ats"], "slug": b["slug"], "target": b["target"],
                          "known": j["url"].rstrip("/") in known})
        print(f"{b['company']:<16} {len(jobs):>4} jobs, {len(keep):>3} engineering-shaped, "
              f"{sum(1 for j in keep if j['url'].rstrip('/') not in known):>3} new")
    out = HERE / "scans" / f"{TODAY}.json"
    out.write_text(json.dumps({"date": TODAY, "jobs": found, "errors": errors}, indent=1))
    for e in errors:
        print("ERROR", e)
    print(f"\n{len(found)} jobs ({sum(not j['known'] for j in found)} new) -> {out.relative_to(HERE)}")


def cmd_hn():
    hits = get("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10")["hits"]
    story = next(h for h in hits if "who is hiring" in h["title"].lower())
    item = get(f"https://hn.algolia.com/api/v1/items/{story['objectID']}")
    rows = []
    for c in item.get("children", []):
        text = strip_html(c.get("text"))
        if not text:
            continue
        first = text.split("\n", 1)[0]
        rows.append({"id": c["id"], "url": f"https://news.ycombinator.com/item?id={c['id']}", "header": first[:300],
                     "remote": bool(re.search(r"\bremote\b", first, re.I)),
                     "worldwide": bool(re.search(r"worldwide|anywhere|global|africa|emea|any timezone", text, re.I)),
                     "text": text[:3000]})
    out = HERE / "scans" / f"{TODAY}-hn.json"
    out.write_text(json.dumps({"date": TODAY, "thread": story["title"], "url": f"https://news.ycombinator.com/item?id={story['objectID']}",
                               "posts": rows}, indent=1))
    print(f"{story['title']}: {len(rows)} posts, {sum(r['remote'] for r in rows)} say remote, "
          f"{sum(r['remote'] and r['worldwide'] for r in rows)} remote + worldwide-ish -> {out.relative_to(HERE)}")


def cmd_text(ats, slug, job_id):
    title, loc, url, body = job_text(ats, slug, job_id)
    print(f"{title}\n{loc}\n{url}\n\n{body}")


def cmd_archive(ats, slug, job_id, posting_id):
    title, loc, url, body = job_text(ats, slug, job_id)
    paras = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in body.split("\n\n"))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>body{{font:16px/1.6 Georgia,serif;max-width:720px;margin:32px auto;padding:0 16px;color:#24312A;background:#F5F0DE}}
.meta{{font:14px/1.5 -apple-system,system-ui,sans-serif;color:rgba(26,40,28,.64);border-bottom:1px solid rgba(23,73,47,.12);padding-bottom:12px}}
@media (prefers-color-scheme:dark){{body{{background:#151A21;color:#D4DAE3}}.meta{{color:rgba(212,218,227,.66)}}a{{color:#5FBF99}}}}</style></head><body>
<h1>{html.escape(title)}</h1><div class="meta">{html.escape(slug)} · {html.escape(loc)}<br>
Archived {TODAY} from <a href="{html.escape(url)}">{html.escape(url)}</a> (the live posting may have changed or closed)</div>
{paras}</body></html>"""
    out = HERE / "postings" / f"{posting_id}.html"
    out.write_text(page)
    print(f"{posting_id}: {title} -> {out.relative_to(HERE)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    cmds = {"scan": (cmd_scan, 0), "hn": (cmd_hn, 0), "text": (cmd_text, 3), "archive": (cmd_archive, 4)}
    if not a or a[0] not in cmds or len(a) - 1 != cmds[a[0]][1]:
        raise SystemExit(__doc__)
    cmds[a[0]][0](*a[1:])
