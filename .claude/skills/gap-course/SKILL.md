---
name: gap-course
description: After a deep dive's plan is written, close its gaps - draft a short acu-primer course for each big gap (from sources you pick and read) and recall cards for every gap, and send both to the Worker. Run by bin/gaps <posting-id>, in the background, with nobody watching.
---

# gap-course: turn a plan into a course and cards

Isaac finished a deep dive. `state/dives/<id>/plan.json` lists his gaps for this job: each one `small`
or `big`, with why, actions (sources with urls) and recall cards. Your job is to make the plan
something he can do: cards in his Recall app for every gap, and a short course for each big gap in
acu-primer, his lesson player. Nobody is watching: finish, and keep going past a single failure.

## Read first

- `state/dives/<id>/plan.json`, `state/dives/<id>/posting.json`, `state/dives/<id>/dive.json` (the
  questions he missed, and what he said: the course should start where his answers went wrong).
- `profile.md`, to pitch the level.
- `reference/draft-rules.md`: how acu-primer lessons are written. Follow it.
- `reference/lesson-schema.ts`: the lesson format (zod). Your lesson JSON must pass it.
- `reference/example-lesson.json`: a real lesson in that format. Copy its shape.

## Steps

1. **Cards, for every gap.** Turn each gap's `cards` into Recall cards and send them all at once:
   `python3 tools/gaps.py cards <id> '<json>'` with
   `{"deck": {"id": "job-<id>", "title": "<Company>: <role> gaps"}, "cards": [{"id": "<id>-<n>",
   "type": "self", "prompt": "...", "answer": "...", "why": "<one line: which gap, why it matters>",
   "source": "<a url from the plan, or the posting>"}]}`. Short prompts, short answers, one idea each.
   Use `"type": "choice"` with `options` and `correct` (index) when a wrong option is a real
   misconception from his answers.
2. **A course for each big gap** (at most two big gaps; skip the rest and say so in the summary):
   1. Pick two or three sources from the gap's actions or your own search: official docs, a well-known
      book chapter, a respected course page. Read them with WebFetch. Quote nothing you didn't read.
   2. Draft **one or two lessons**, each a few short modules, following `draft-rules.md`. Start from
      what his quiz answers got wrong. Every check gets anticipated wrong answers tied to a
      misconception (`source.kind: "model"` unless it comes from a catalogue), a general fallback, and
      an explanation. Lesson ids: `<id>-<skill>-<n>`, lowercase with dashes. Set `"source"` fields to
      the pages you read.
   3. Send them: `python3 tools/gaps.py course <id> <skill> '<json>'` with
      `{"chapter": {"slug": "<id>-<skill>", "title": "<plain title>", "overview": "<one sentence>"},
      "lessons": [<lesson>, ...]}`. If it answers with problems, fix exactly those and send again
      (three tries at most).
3. **Tell him.** `python3 tools/gaps.py done <id> '<one sentence for the notification, e.g. "Your
   Postgres course for Supabase is ready: 2 lessons, and 9 cards are in Recall.">'`.

End by printing that sentence and nothing else.
