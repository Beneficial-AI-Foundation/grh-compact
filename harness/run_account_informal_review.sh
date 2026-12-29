#!/usr/bin/env bash
# Review a frozen sketch in a fresh, read-only Codex thread.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
structured=0
review_mode="source_assisted"
goal_file=""
proved_facts=""
allowed_facts_file=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --structured) structured=1; shift ;;
    --blind-review) review_mode="blind"; shift ;;
    --goal-file) goal_file="$(realpath "$2")"; shift 2 ;;
    --proved-facts) proved_facts="$(realpath "$2")"; shift 2 ;;
    --audit-facts) allowed_facts_file="$(realpath "$2")"; shift 2 ;;
    *) break ;;
  esac
done
if [[ $# -gt 1 ]]; then
  printf 'Usage: %s [--structured] [--blind-review] [--audit-facts facts.json] [harness/Sketch.tex]\n' "$0" >&2
  exit 2
fi
if [[ $# -eq 1 ]]; then
  sketch="$(realpath "$1")"
else
  mapfile -t candidates < <(find "$repo_dir/harness" -maxdepth 1 -name '*Sketch.json' \
    -exec jq -r 'select(.review_status == "draft_not_reviewed") | input_filename' {} + | sort)
  if [[ ${#candidates[@]} -eq 0 ]]; then
    printf 'No unreviewed frozen sketch found. Pass a sketch path explicitly.\n' >&2
    exit 1
  fi
  sketch="${candidates[0]%.json}.tex"
fi
metadata="${sketch%.tex}.json"
if [[ ! -f "$sketch" || ! -f "$metadata" ]]; then
  printf 'Sketch and matching metadata JSON are required: %s\n' "$sketch" >&2
  exit 1
fi
if [[ -z "$allowed_facts_file" ]] &&
   [[ "$(jq -r '.schema' "$metadata")" == "informal-proof-sketch/v6" ]] &&
   [[ "$(jq -r '.fact_audit_status' "$metadata")" != "passed" ]]; then
  printf 'Allowed facts audit must pass before sketch review.\n' >&2
  exit 1
fi
if [[ -n "$allowed_facts_file" ]] && [[ ! -f "$allowed_facts_file" ]]; then
  printf 'Allowed facts input does not exist: %s\n' "$allowed_facts_file" >&2
  exit 1
fi
target="$(jq -er '.target' "$metadata")"
gap_count="$(jq -er '.gap_count' "$metadata")"
gap_numbers="$(jq -r 'if .gap_numbers then .gap_numbers | map(tostring) | join(", ") else [range(1; .gap_count + 1)] | map(tostring) | join(", ") end' "$metadata")"
actual_gap_count="$(rg -c '(^\\paragraph\{Gap [0-9]+\.\}|^\\item\[\\textbf\{Gap [0-9]+\.\}\])' "$sketch" || true)"
actual_gap_count="${actual_gap_count:-0}"
if [[ "$actual_gap_count" != "$gap_count" ]]; then
  printf 'Metadata says %s gaps, but sketch contains %s.\n' "$gap_count" "$actual_gap_count" >&2
  exit 1
fi
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
name="$(basename "$sketch" .tex)"
result_dir="$(mktemp -d "$repo_dir/harness/reviews/${name}_${stamp}_XXXXXX")"
workspace="$(mktemp -d /tmp/informal-review.XXXXXXXX)"

command -v codex >/dev/null
command -v jq >/dev/null

expected_hash="$(jq -r '.sketch_sha256' "$metadata")"
actual_hash="$(sha256sum "$sketch" | awk '{print $1}')"
if [[ "$actual_hash" != "$expected_hash" ]]; then
  printf 'Sketch hash differs from frozen metadata. Review not started.\n' >&2
  exit 1
fi

if [[ "$review_mode" == "source_assisted" ]]; then
  access_rules="$(cat <<EOF
You may search and read declarations and definitions in the current Lean
repository at $repo_dir when a step in the frozen proof needs clarification.
Use read-only commands only. Inspect the relevant declaration, definition body,
and necessary parameter context. Do not use a target theorem's proof, an
equivalent theorem's proof, or a Lean check of the target as evidence.
For optional searches, use rg PATTERN src || true and list paths with
rg --files before reading uncertain filenames, so an absent match or path
does not make a tool command fail.
Before deciding any equality that expands a project-defined symbol, inspect
that symbol's definition even if you have already found a separate gap. If the
proof uses primeSum, mainAsk, or remainder, inspect each of those definitions
and explain what its expansion does and does not establish.
Even if you encounter such a proof, independently assess the submitted informal
argument. A definition expansion or routine finite calculation may be accepted
after you explain the calculation. A missing premise, bijection, sum identity,
or other substantive step must remain an issue until argued in the proof.
Report each consulted declaration, file, purpose, supported proof step, and
finding in source_lookups. Use an empty array if no lookup was needed.
Set target_proof_used to false only if the verdict does not rely on a target or
equivalent Lean proof. If you cannot avoid that reliance, set it to true and
do not pass the argument.
EOF
)"
  if [[ -n "$allowed_facts_file" ]]; then
    access_rules+=$'\nRead-only Lean checks of prerequisite types are allowed; never check the target as proof.'
  else
    access_rules+=$'\nDo not run Lean.'
  fi
else
  access_rules="Do not call tools, read files, or search the repository. Use only the supplied frozen material. Set source_lookups to an empty array and target_proof_used to false."
fi

{
  if [[ "$gap_count" == 0 ]]; then
    cat <<'EOF'
You are independently checking a complete informal proof with no gaps. Use
the exact goal, frozen proof, and audited allowed facts. Follow the source
access rules below. Do not assume the goal as a premise.
Check each step, hypothesis, and quantifier using only the listed named
prerequisites, definitions, foundational logic and field axioms. Report
whether the complete argument proves the goal, and identify any missing step.
Prefix each issue with "proof missing:", "statement inaccurate:", or
"display evidence insufficient:". Assess the mathematical argument only.
Ignore any claimed Lean check of the target or an equivalent
statement; it cannot justify a mathematical step, even if output is supplied.
If a step depends on such a check, report the missing mathematical argument.
For every issue, give a corresponding concrete repair suggestion: identify
the step or statement to change and the argument, condition, or evidence
needed. If a valid repair is unknown, say exactly what remains to be proved;
do not invent a proof or silently weaken the goal.
If the proof does not close, include at least one issue and repair suggestion.
EOF
  else
  cat <<EOF
You are independently checking whether an informal proof sketch can be
reconstructed. Use the target, frozen sketch, audited allowed facts, and the
source access rules below. Do not assume the target theorem or an equivalent
ready-made result.

First assume the exact statements of gaps $gap_numbers as temporary premises.
Using those premises and the sketch's named Allowed facts, reconstruct the
main argument to the current goal. Check every intermediate step, quantifier,
and hypothesis. Report whether this conditional argument closes; identify any
missing link even if all gaps were assumed true. Do not use the target theorem
or another unlisted fact as a premise.

Second, try to prove gaps $gap_numbers in order. For each gap, give a short,
checkable informal proof using definitions, foundational logic and field
axioms, named Allowed facts and previously proved gaps, plus any independently
proved child facts supplied below. If a gap fails, state the missing condition
or possible counterexample. Mark each gap
"proved informally", "conditional or doubtful", or "not proved".

Finally, report whether the complete argument closes after discharging every
gap. A conditional argument can close even when an
individual obligation remains unproved; in that case the complete argument
does not close. Do not merely assert that any step is obvious.
Prefix each issue with "proof missing:", "statement inaccurate:", or
"display evidence insufficient:". Assess the mathematical argument only.
Ignore any claimed Lean check of the target or an equivalent
statement; it cannot justify a mathematical step, even if output is supplied.
If a step depends on such a check, report the missing mathematical argument.
For every issue, give a corresponding concrete repair suggestion: identify
the step or statement to change and the argument, condition, or evidence
needed. If a valid repair is unknown, say exactly what remains to be proved;
do not invent a proof or silently weaken the goal.
If the proof does not close or a gap is unproved, include at least one issue
and repair suggestion.

Target: $target (as stated in the frozen sketch).

Frozen sketch (LaTeX source; mathematical content is the review input):

\`\`\`tex
EOF
  fi
  printf '\nReview mode: %s\nSource access rules:\n%s\n' "$review_mode" "$access_rules"
  if [[ "$gap_count" == 0 ]]; then
    printf '\nTarget: %s\n\nFrozen proof (LaTeX source):\n\n```tex\n' "$target"
  fi
  cat "$sketch"
  printf '```\n'
  if [[ -n "$goal_file" ]]; then
    printf '\nExact goal or supplied check context; other parent gaps are not established facts:\n'
    cat "$goal_file"
  fi
  if [[ -n "$proved_facts" ]]; then
    printf '\nIndependently proved child facts available for this review:\n'
    cat "$proved_facts"
  fi
  if [[ -n "$allowed_facts_file" ]]; then
    cat <<'EOF'

In this same review, independently check every Allowed fact below against
its exact Lean declaration and active scope. Treat its source and line as
navigation hints. For each fact return one fact_verdicts entry, in order,
with lean_name, status (entailed, mismatch, or uncertain), a concrete reason,
and the repository-relative source path and one-based declaration line.
The theorem label also covers explicitly named instances. Check the exact
instance type and the assumptions required in the proposed use.
Use null for source and line if no exact declaration can be located. The
program computes source hashes. A project theorem whose claim matches its
declaration is entailed even if its proof is still a pending dependency.
Background facts are entailed only for elementary logic or arithmetic.
Judge the mathematical argument separately from fact accuracy: report its
issues even when a fact claim is wrong. A proof cannot pass unless both
the fact verdicts and the argument verdict pass.

Allowed fact entries to check:
EOF
    cat "$allowed_facts_file"
  fi
  if [[ "$structured" == 1 ]]; then
    if [[ "$gap_count" == 0 ]]; then
      cat <<'EOF'

Return only a JSON object. Set conditional_argument to the proof audit and
conditional_argument_closes to whether the proof reaches the goal without
additional gap assumptions. Set gap_reviews to an empty array. Put the final
reconstructed proof in full_argument and concrete problems in issues.
Put one actionable repair_suggestions entry per issue, in the same order;
use empty arrays when there are no problems.
Set full_argument_closes to true only when the proof is complete.
EOF
    else
    cat <<'EOF'

Return only a JSON object. Put the argument under the temporary gap premises
in conditional_argument and its result in conditional_argument_closes. Then
give one gap_reviews entry per numbered gap, in order, with the actual informal
proof or failed attempt in each proof field. Put the final reconstructed
argument in full_argument and concrete problems in issues. Set
full_argument_closes to true only if the conditional argument closes and every
gap has been proved.
Put one actionable repair_suggestions entry per issue, in the same order;
use empty arrays when there are no problems.
EOF
    fi
  fi
  printf '\nFor any verdict, list source_lookups and set target_proof_used.\n'
} > "$result_dir/input.txt"

embedded_hash="$(awk '
  /^```tex$/ { in_tex = 1; next }
  in_tex && /^```$/ { exit }
  in_tex { print }
' "$result_dir/input.txt" | sha256sum | awk '{print $1}')"
if [[ "$embedded_hash" != "$expected_hash" ]]; then
  printf 'Embedded TeX differs from frozen sketch. Review not started.\n' >&2
  exit 1
fi

printf 'Working directory: %s\nResults: %s\n' "$workspace" "$result_dir"

run_status=0
answer_file="$result_dir/answer.txt"
codex_args=()
if [[ "$structured" == 1 ]]; then
  answer_file="$result_dir/answer.json"
  if [[ -n "$allowed_facts_file" ]]; then
    codex_args+=(--output-schema "$repo_dir/harness/prompts/combined_review_verdict.schema.json")
  else
    codex_args+=(--output-schema "$repo_dir/harness/prompts/review_verdict.schema.json")
  fi
fi
codex exec \
  --ephemeral \
  --ignore-user-config \
  --model gpt-6-luna \
  --skip-git-repo-check \
  --sandbox read-only \
  --cd "$workspace" \
  --json \
  "${codex_args[@]}" \
  --output-last-message "$answer_file" \
  - < "$result_dir/input.txt" > "$result_dir/events.jsonl" 2> "$result_dir/stderr.txt" \
  || run_status=$?

if ! jq -e . "$result_dir/events.jsonl" >/dev/null 2>&1; then
  printf 'Codex did not produce valid JSONL. Inspect stderr.txt.\n' >&2
  exit 1
fi

jq -c 'select(.type == "item.started" or .type == "item.updated" or .type == "item.completed")
  | select(.item.type != "agent_message" and .item.type != "reasoning")' \
  "$result_dir/events.jsonl" > "$result_dir/tool_events.jsonl"
jq -r 'select(.type == "item.started" or .type == "item.updated" or .type == "item.completed")
  | .item.type // empty' "$result_dir/events.jsonl" | sort -u > "$result_dir/item_types.txt"
awk '$0 != "agent_message" && $0 != "reasoning" { print }' \
  "$result_dir/item_types.txt" > "$result_dir/possible_tool_items.txt"

jq -s --arg mode "$review_mode" --argjson exit_status "$run_status" \
  --argjson answer_saved "$([[ -s "$answer_file" ]] && echo true || echo false)" \
  --argjson tool_count "$(wc -l < "$result_dir/tool_events.jsonl")" '
  {review_mode: $mode, exit_status: $exit_status, answer_saved: $answer_saved,
   completed: any(.[]; .type == "turn.completed"),
   failed: any(.[]; .type == "turn.failed" or .type == "error" or
     ((.type == "item.completed") and
      ((.item.status == "failed") or
       (.item.exit_code != null and .item.exit_code != 0)))),
   tool_event_count: $tool_count}
  | . + {clean: (.exit_status == 0 and .answer_saved and .completed and
                 (.failed | not) and (.review_mode != "blind" or .tool_event_count == 0))}
' "$result_dir/events.jsonl" > "$result_dir/audit.json"

{
  printf 'Run time (UTC): %s\n' "$stamp"
  printf 'Target: %s\n' "$target"
  printf 'Gap count: %s\n' "$gap_count"
  printf 'Exit status: %s\n' "$run_status"
  printf 'Workspace: %s\n' "$workspace"
  printf 'Sketch SHA-256: %s\n' "$actual_hash"
  printf 'Input SHA-256: '
  sha256sum "$result_dir/input.txt" | awk '{print $1}'
  printf 'Review mode: %s\n' "$review_mode"
  printf 'Audit: %s\n' "$(jq -r 'if .clean then "completed" else "failed" end' "$result_dir/audit.json")"
  printf 'Tool events: %s (see tool_events.jsonl)\n' "$(jq -r '.tool_event_count' "$result_dir/audit.json")"
} > "$result_dir/summary.txt"

cat "$result_dir/summary.txt"
printf 'Read %s and %s before assigning a review status.\n' \
  "$answer_file" "$result_dir/events.jsonl"
if ! jq -e '.clean' "$result_dir/audit.json" >/dev/null; then
  exit 1
fi
exit 0
