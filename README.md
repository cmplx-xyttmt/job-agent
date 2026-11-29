# Job agent

A job-hunting agent that lives on a [Fly.io Sprite](https://sprites.dev). Twice a week it reads
18 job boards and the Hacker News "Who is hiring?" thread, scores each posting against my
profile skill by skill, and sends the results to my phone. For a job I pick, it interviews me
on the gaps from the phone, then builds the lessons and recall cards to close them in my
learning app.

On the first real run (Fri Nov 27, 2026) it fetched 340 jobs, skipped 320 on title alone, read
20 in full, dropped 4 after reading them, and kept 18 (two of them from HN). The best fit scored
74 out of 100. It marked three for a deep dive. Scoring took about 4 minutes.

I built it for [Hacksgiving](https://fly.io/hacksgiving), Fly.io's one-week hackathon
(Nov 23 to 29, 2026).

The first full deep dive (Sun Nov 29) was on an AI platform role at Supabase. The scan had put
me at 47. Two quiz questions later the agent put me at 42: my eval answer had the right instincts
but no test-case shape or rubric, and I skipped the SQL task. Five minutes after the dive ended,
the Sprite had written two lessons (evals, and SQL for usage data) into my learning app and
put 9 recall cards in a deck. It also edited my profile with the new evidence, and took a
checkpoint of its whole disk first, so the edit can be undone.

**Demo video** (2 min, no audio, captions explain each step): [YouTube](https://youtu.be/tnySBsqmrAg) · [the post on X](https://x.com/IsaacOwomugisha/status/2127096740289335515)

The clip below is the video's first 25 seconds, sped up: `bin/scan` runs on the Sprite (left), the push
lands on my phone (right), and tapping it opens the scored job.

![A scan on the Sprite and the push arriving on the phone](docs/scan-to-push.gif)

Here is the rest of one pass on the phone, from the same run:

| 1. A scan finishes | 2. The ranked list | 3. One job, skill by skill |
|---|---|---|
| <img src="docs/screenshots/push.png" width="250" alt="The push notification: 1 new job scored"> | <img src="docs/screenshots/jobs.png" width="250" alt="The Jobs tab, ranked by readiness"> | <img src="docs/screenshots/job.png" width="250" alt="Playlab's Head of Machine Learning, scored 38, with a quote per skill"> |
| **4. After a deep dive** | **5. A lesson for a gap** | **6. A recall card for a gap** |
| <img src="docs/screenshots/readiness.png" width="250" alt="Readiness after the dive: 47 to 42, and why"> | <img src="docs/screenshots/lesson.png" width="250" alt="A lesson the Sprite wrote: what a test case holds"> | <img src="docs/screenshots/card.png" width="250" alt="A recall card from the Supabase gaps deck"> |

The deep dive in 4 was for the Supabase role. The Sprite wrote the lesson in 5 and the 9 cards
behind 6 about five minutes after the dive ended.

The phone app, Acu Recall, and the Worker it talks to live in
[acu-primer](https://github.com/cmplx-xyttmt/acu-primer).

## What it does

1. **Scan.** `tools/boards.py` reads the watched boards through their public APIs (Ashby, Greenhouse,
   Lever and Workable) plus the latest HN thread. Standard library Python only, so it runs
   on the Sprite with nothing installed.
2. **Score.** Claude Code runs headless on the Sprite with the `score-scan` skill. It reads my
   profile, reads up to 20 promising postings in full, and for each kept job lists the
   requirements, quotes the posting for every one, and scores how well my evidence covers it.
   A score without a quote isn't allowed. Remote roles open to Uganda (UTC+3) rank first.
3. **Sync.** `tools/sync.py` sends the run and the postings to a Cloudflare Worker through a
   Sprites Custom API connector. The Sprite never holds the Worker's key.
4. **Phone.** The Acu Recall Android app signs in with Google and shows the ranked list in a
   Jobs tab: readiness per job, each must-have with its score and the quote it came from, and
   the jobs marked for a deep dive.
5. **Push.** When a scan keeps new jobs, the Worker sends a push through Firebase. Tapping it
   opens the Jobs tab. Pushes wait outside quiet hours (22:00 to 07:00 Kampala time).
6. **Deep dive.** From a job's page I tap "Deep dive with the agent". The Worker forwards each
   message to `tools/dive_server.py` on the Sprite, which resumes one Claude Code session per
   job with the `deep-dive` skill. The first turn researches the company (how they interview,
   what the culture is like) and shows it as "What you're in for". Then it asks five or six
   questions, one at a time, and grades each answer. The phone shows each step live ("searching
   the web", "reading the posting") while a turn runs. "Finish now and show my plan" ends it early.
7. **Gap plan.** The dive ends with a plan: readiness before and after, strengths, and each gap
   with sources to read and why. Then `bin/gaps` runs the `gap-course` skill: recall cards for
   every gap, and one or two lessons for each big gap, written in acu-primer's lesson format and
   checked by the Worker with the same checks the app's own lessons go through (a 422 lists the
   problems, and the agent fixes them). A push says when it's ready.
8. **Schedule.** A Cloudflare cron wakes the Sprite for a scan on Mondays and Thursdays at 06:00,
   and sends one learning nudge at 08:00 (a dive waiting, or a course to work through).

## Architecture

```mermaid
flowchart LR
  subgraph Sprite["Sprite (Fly.io)"]
    scan["bin/scan"] --> boards["tools/boards.py<br/>18 boards + HN"]
    boards --> claude["Claude Code<br/>score-scan skill"]
    profile["profile.md"] --> claude
    claude --> state["state/postings.json<br/>state/runs/&lt;date&gt;.json"]
    state --> sync["tools/sync.py"]
  dive["tools/dive_server.py<br/>deep-dive + gap-course skills"] --> profile
  end
  worker -- "chat turn (keyed)" --> dive
  sync -- "no key" --> gw["Sprites gateway<br/>Custom API connector"]
  gw -- "adds Bearer key" --> worker["Cloudflare Worker<br/>(D1: job_postings, job_runs)"]
  phone["Acu Recall app<br/>(Google sign-in)"] -- "Google ID token" --> worker
```

The same thing in text:

```
Sprite                                    Fly gateway              Cloudflare            Phone
bin/scan -> boards.py -> Claude Code  ->  connector adds key  ->  Worker + D1   <-  Acu Recall
            (fetch)      (score)          (key lives here)        (store)           (Google sign-in)
```

## Why a Sprite

A $5 VPS could run the scan. What it can't give is the combination the deep dive uses: one
computer per person, with its own disk holding the profile, the scan's postings and the Claude
Code session, that costs almost nothing while it sleeps and wakes on an HTTPS request in a second
or two when I answer on my phone. Before every dive it checkpoints the whole disk in about 0.1 s,
so whatever the agent changes (it runs with every permission) can be rolled back. And it holds no
keys worth stealing, because the connector gateway adds them.

How it stays awake for a long job: the Sprite pauses about 30 seconds after its last HTTP request.
`bin/scan` and `bin/gaps` hold a task on the Sprite's local API (`PUT /v1/tasks/<name>` on
`/.sprite/api.sock`, renewed every minute, deleted when the script exits), so a five-minute course
build isn't paused halfway.

## How the Sprite pieces are used

**The Sprite is the agent's only home.** Anything that needs an agent (the scan, scoring, a
deep dive, building a course) runs there. The phone app and the Worker are front ends and
storage. The Sprite sleeps between runs and keeps its disk, so `state/seen.json` (every job URL
it has already looked at) survives from one day to the next and a scan only shows new jobs.

**The connector gateway keeps the key off the Sprite.** The Worker wants an API key on its agent
routes. Instead of putting that key on the Sprite, I made a Custom API connector that holds it.
Code on the Sprite calls

```
https://api.sprites.dev/v1/gateway/custom_api/<connector-id>/api/agent/scan
```

with no `Authorization` header, and the gateway adds `Authorization: Bearer <key>` on the way
through. The connector's access policy only lets Sprites whose name starts with `hacksgiving`
use it. I checked both sides: from the Sprite the URL returns 200, and the same URL from my
laptop returns 401.

Why bother? Claude Code on the Sprite runs with `--dangerously-skip-permissions`, because nobody
is there to approve prompts. If the key sat in a file or an environment variable, the agent (or
anything it read from a job posting) could print it or send it somewhere. With the gateway there
is nothing on the Sprite to leak.

**Claude Code is already installed on a Sprite.** I logged it in once with `sprite console`, and
`bin/scan` calls `claude -p` with `--output-format stream-json`. `tools/progress.py` turns that
stream into one line per step, so you can watch a scan from `sprite exec`:

```
17:23:04  reading   <Company> · <Job title>
17:23:31  scored    <Company> · <Job title>  ████████░░  78
```

## Files

| Path | What it is |
|---|---|
| `bin/scan` | One scan: fetch, score with Claude Code, mark seen, sync. Writes `logs/scan-<date>.log`. |
| `tools/boards.py` | Reads job boards through their public APIs. `scan`, `hn`, `text`, `archive`. |
| `tools/state.py` | Safe JSON writes, so the model never edits state files by hand. |
| `tools/progress.py` | Turns Claude Code's stream into readable progress lines. |
| `tools/sync.py` | Sends a run and its postings to the Worker through the gateway. |
| `.claude/skills/score-scan/` | The scoring instructions Claude Code follows. |
| `.claude/skills/deep-dive/` | One turn of the deep dive: research, quiz, grade, plan. |
| `.claude/skills/gap-course/` | Cards and lessons for a finished dive's gaps. |
| `tools/dive_server.py` | The HTTP service on the Sprite (port 8080): `/dive/<id>`, its progress, and `/scan`. |
| `tools/dive.py`, `tools/gaps.py` | Safe writes for dive state; sends cards, lessons and the "plan ready" push. |
| `tools/notify.py`, `tools/quiet.py` | The scan's push, and quiet hours. |
| `bin/gaps` | Builds a dive's cards and course; started by the dive server when a dive ends. |
| `CLAUDE.md` | The agent's rules and the posting shape. |
| `watchlist.json` | The watched boards and the open web searches. |
| `config.json` | The gateway URL (with your connector id) and the Worker URL. |
| `push` | Copies this folder to the Sprite from a Mac, without macOS `._` files. |
| `profile.md` | Your profile. Git-ignored; you write your own. |

The Worker and the Android app live in a separate repo,
[acu-primer](https://github.com/cmplx-xyttmt/acu-primer/tree/hacksgiving-jobs) (branch
`hacksgiving-jobs`): migrations `0007` to `0009`, `routes/jobs.ts`, Google ID token checks in
`google.ts`, Firebase pushes in `fcm.ts`, the crons in `schedule.ts`, and the app's Jobs and deep
dive screens.

## Setup

You need a Fly.io account, the `sprite` CLI, and somewhere to receive the results (my Worker,
or your own).

1. Install the CLI and log in:
   ```sh
   curl -fsSL https://sprites.dev/install.sh | sh
   sprite login
   ```
2. Create a Sprite. The connector policy below matches on the name prefix, so keep it:
   ```sh
   sprite create hacksgiving
   ```
3. Write `profile.md`: who you are, what you're looking for, and a table of skills with a level
   (0 to 3) and the evidence for each. The agent scores only from this file and never invents
   evidence.
4. Copy the folder up. `profile.md` only goes up with `--profile`, so you can review it first:
   ```sh
   ./push --profile
   ```
5. Log Claude Code in on the Sprite, once:
   ```sh
   sprite console -s hacksgiving
   claude        # follow the login, then exit
   ```
6. Make a Custom API connector for your Worker (in the Sprites dashboard, or with
   `sprite api /v1/oauth/connections/custom_api`). Give it the Worker's base URL and its agent
   key, and an access policy with `name_prefix: hacksgiving`. Put the gateway URL in
   `config.json`:
   ```json
   {
     "gateway": "https://api.sprites.dev/v1/gateway/custom_api/<your-connector-id>",
     "worker": "https://<your-worker>.workers.dev"
   }
   ```
7. Run a scan by hand:
   ```sh
   sprite exec -s hacksgiving --dir /home/sprite/agent -- bin/scan
   ```
   The first run sees hundreds of jobs and reads at most 20 in full. Later runs only see new ones.

8. For the deep dive, make a random key and run the dive server as a Sprite service, so a request
   to the Sprite's URL wakes it and starts the server:
   ```sh
   sprite exec -s hacksgiving -- sh -c 'mkdir -p ~/.config/job-agent && openssl rand -hex 32 > ~/.config/job-agent/dive_key'
   sprite exec -s hacksgiving -- sprite-env services create dive --cmd python3 \
     --args tools/dive_server.py,8080 --dir /home/sprite/agent --http-port 8080
   ```
   The Worker needs the Sprite's URL and the same key, as `DIVE_URL` and `DIVE_KEY`.

The Worker side also needs four secrets: `AGENT_API_KEY` (the key the connector holds),
`AGENT_OWNER` (whose postings these are), `GOOGLE_CLIENT_IDS` and `ALLOWED_EMAILS` (who can
sign in from the app). They are Worker secrets, so none of them are in this repo.

## Status

| # | Piece | Status |
|---|---|---|
| 1 | Sprite base: tools, Claude Code logged in, profile, scoring | Done. First scan: 18 kept of 340, scores checked by hand. |
| 2 | Worker: jobs tables and routes, key through the Custom API connector, Google token check | Done. |
| 3 | Phone: Google sign-in and the Jobs tab | Done, on my phone. |
| 4 | Push when a scan finds something | Done. Tapping it opens Jobs, with the app open or closed. |
| 5 | Deep dive: chat screen, resumed Claude Code session, company research | Done. First full dive Sun Nov 29. |
| 6 | Gap plan: sources, a short course, recall cards | Done. About 4 to 5 minutes per plan; the lessons passed the checks first time. |
| 7 | Schedule: scans Mon and Thu, a daily learning nudge, quiet hours | Done. The one-tap "watch this company" was cut. |
| 8 | Stretch | Checkpoint before each dive, with a diff of what it changed in the profile. Voice interview cut. |

Things I found while building it:

- The first local scan marked all 340 jobs as new, and rejected jobs would have come back as new
  every day. Now every fetched URL goes into `state/seen.json`, but only when scoring finished
  (`ok: true` in the run record). A failed run leaves the jobs new for the next try. Claude's own
  run record is what pointed this out.
- Cloudflare's bot check (error 1010) blocked the first sync because of Python's default
  User-Agent. `sync.py` sends its own.

- A dive's last turn once edited the profile when I hadn't answered a single question. The
  skill now leaves the profile alone unless at least one answer came in, and the checkpoint made
  the mistake easy to undo.
- The first deep-dive turn took about 30 seconds of a blank screen (three web searches). The
  server now writes each step to `progress.json` and the phone polls it every two seconds.
- My phone's USB hub carried power but no data, so the first installs went over the phone's
  hotspot with `python3 -m http.server`, and later over wireless debugging.

## What stays off the Sprite

Planning files and anything from my employer never go onto the Sprite. The profile has no phone
number or email. The agent's rules (`CLAUDE.md`) tell it to stop and say so in the run record if
a task seems to need any of that.
