#!/bin/sh
# Copy acu-primer's lesson rules, schema and an example lesson into reference/ (run on the Mac, then
# ./push). The gap-course skill drafts lessons against these; the Worker checks them with the same code.
set -e
A="${ACU_PRIMER:-$HOME/Projects/acu-primer}"
R="$(dirname "$0")/../reference"
mkdir -p "$R"
(cd "$A" && npx tsx -e 'import("./src/worker/claude.ts").then(m => process.stdout.write(m.DRAFT_RULES))') > "$R/draft-rules.md"
cp "$A/src/shared/lesson.ts" "$R/lesson-schema.ts"
cp "$A/content/erickson/recursion-tower-of-hanoi-c16db1.json" "$R/example-lesson.json"
echo "reference/ refreshed from $A"
