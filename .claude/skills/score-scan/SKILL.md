---
name: score-scan
description: Triage and score the newest job scan against profile.md. Run by bin/scan after tools/boards.py has fetched the boards. Writes kept postings to state/postings.json and a run record to state/runs/<date>.json.
---

# score-scan

The fetch already happened. `scans/<date>.json` (watched boards) and `scans/<date>-hn.json`
(HN "Who is hiring?") are on disk. The date is in `$RUN_DATE`; use today's if it's unset.

## Steps

1. **Read `profile.md`** first, all of it. The "What he's looking for" section is your search
   criteria.
2. **Triage the board jobs.** From `scans/<date>.json`, take the jobs with `known: false`.
   Drop the ones whose titles are obviously off target (see the profile). Rank the rest by
   how well the title fits a target, and **read at most 20 in full per run** (the first run
   sees hundreds; later runs see a handful). Note in the run record how many you skipped on
   title alone. For each one you read, get it in full with `python3 tools/boards.py text <ats> <slug> <id>` and decide from its
   own words whether it fits a target and is reachable within about a year. Quote the
   location rule.
3. **Triage HN.** From `scans/<date>-hn.json`, look only at posts with `remote: true`. Keep
   the few that fit a target and are open to Uganda or worldwide. Their `ats` is `"hn"`, their
   `url` is the comment link, and you archive them by writing the post text into
   `postings/<id>.html` yourself.
4. **Open searches.** Run up to three of the `searches` in `watchlist.json` with web search,
   phrased from the profile's targets. For a company that looks worth watching, find its ATS
   and slug, test it with `python3 tools/boards.py` (`scan` won't help; fetch one job with
   `text`), and add `{company, ats, slug, target, note, why}` to `state/proposals.json` with
   `python3 tools/state.py propose '<json>'`. Don't edit `watchlist.json`; Isaac approves
   proposals from the phone.
5. **Score each kept posting.** List its requirements (must and nice), each with a quote. For
   each, look up the skill in the profile's table, set `level`, and set `score` 0 to 100 for
   how well Isaac's evidence covers what this posting asks for (a level 2 skill can score 40 if
   the posting wants depth the evidence doesn't show). `why` is one sentence citing the
   evidence or its absence. `readiness.value` is the weighted mean: musts count twice.
6. **Mark dives.** Set `dive: true` on at most three postings: the best fit with the most
   to gain from closing a gap, preferring remote roles open to Uganda. `dive_why` says which
   gap a dive would push on.
7. **Save.** Archive each board posting with `python3 tools/boards.py archive ...`, then
   `python3 tools/state.py put-posting '<json>'` for each kept posting.
8. **Run record.** Write `state/runs/<date>.json`:
   `{date, ok, started, finished, boards: <n>, fetched: <n jobs>, new: <n unknown>, kept: <n>,
   top: [<ids by readiness, dives first>], proposals: <n>, errors: [...], summary: "<one
   sentence for the notification, e.g. '4 new jobs; Supabase AI Tooling is the best fit (62)'>"}`.
   If nothing was kept, say so in `summary` and keep `top` empty. `ok` is true only when you
   got through step 7; if you stopped early (no profile, a broken tool), set `ok: false` and
   say why in `summary`, because `ok: false` keeps the jobs new for the next run.

End by printing the summary line and nothing else.
