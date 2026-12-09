# GRH dependency audit: first experiment (2026-12-04)

Run `python -m scripts.audit_grh_frontier` from the repository root to regenerate
[`grh_frontier_20261204.audit`](grh_frontier_20261204.audit). The file contains the
commit ID, worktree status, toolchain and manifest hash, paths and SHA-256 hashes
for the selected batch and all 20 reviewed proofs, plus a source reference scan
from the five theorems in `src/Main.lean` through depth two.

All 20 saved full proofs, bundles, and source files match the hashes in their run
records. Each run reports `full_proof_status: review_passed`. This verifies the
saved local review evidence against the current source files; it does not extend
those reviews to their transitive dependencies.

The depth-two scan contains 11 distinct nodes. Four are among the 20 reviewed
targets: `New.grh`, `New.zeta_zeros_on_line`,
`entireL_ne_zero_of_primeError_le`, and `eventually_primeError_le_rpow`.
The five `src/Main.lean` conclusions have no local informal review in this
batch. `New.zeros_on_line` and `LFunction_one_sub_eq_zero` are additional
unreviewed project lemmas on the route from `LFunction_eq_zero_re`.
At the depth-two boundary, the scan also finds references to
`exists_isPrimitive_changeLevel_eq` and `prod_euler_factor_ne_zero`; it has not
expanded those nodes.

The scan is a lexical candidate finder. It can miss dependencies introduced by
elaboration, tactics, instances, or definitions, and can mistake a same-named
reference for a different declaration. No project `.olean` files are present in
this worktree, so this experiment did not extract Lean's elaborated declaration
graph or run `lake build` and `scripts/PrintAxioms.lean`. The informal dependency
closure and current worktree's Lean check remain **unestablished**.

The next review priority is `New.zeros_on_line`, followed by its project lemma
`LFunction_one_sub_eq_zero` and that lemma's dependencies. A later pass should
build the pinned project, use the elaborated declaration graph to reconcile this
inventory, and then continue until every reachable project proof obligation has
an explicit review state.

## Expanded source scan (2026-12-04)

Run the following command to regenerate the
[expanded inventory](grh_frontier_depth10_20261204.audit). The source scanner's
frontier empties at depth eight. It finds 54 distinct candidate project lemmas
and theorems, 19 of the 20 reviewed batch targets, and 35 nodes not reviewed in
that batch. `IsPolar.landau` is the reviewed target absent from this heuristic
graph. There are no scanner-reported ambiguous or unresolved names in this run.
An empty source-scan frontier does not establish a complete Lean dependency
closure, and the unreviewed nodes remain obligations for informal review.

```bash
python -m scripts.audit_grh_frontier --max-depth 10 --output harness/audits/grh_frontier_depth10_20261204.audit
```

## Zero-symmetry branch review (2026-12-04)

Four further local full proofs passed fact audit and independent proof review:

| Node | Passing run | Project theorem facts still marked pending in that run |
| --- | --- | --- |
| `New.zeros_on_line` | `harness/runs/New_zeros_on_line_20261203T164818Z/run.json` | `LFunction_one_sub_eq_zero` |
| `LFunction_one_sub_eq_zero` | `harness/runs/LFunction_one_sub_eq_zero_20261204T020914Z/run.json` | `exists_isPrimitive_changeLevel_eq`, `prod_euler_factor_ne_zero` |
| `exists_isPrimitive_changeLevel_eq` | `harness/runs/exists_isPrimitive_changeLevel_eq_20261204T021939Z/run.json` | none |
| `prod_euler_factor_ne_zero` | `harness/runs/prod_euler_factor_ne_zero_20261204T022202Z/run.json` | none |

The first attempt for `New.zeros_on_line` could not start the generator in the
filesystem sandbox. The resumed second attempt passed. The Euler-factor lemma
needed three drafts; the first two had unresolved Mathlib fact names, and the
third passed. The passing runs have no recorded unresolved proof obligations.

The [reviewed inventory](grh_frontier_reviewed_20261204.audit) freezes the four
additional run, proof, bundle, and source hashes. All 24 reviewed proofs and
bundles match their recorded hashes. Of the 54 source-scan candidates, 23 now
have local full-proof reviews and 31 remain without one. `IsPolar.landau` is the
24th reviewed target and remains absent from the heuristic graph. The explicit
allowed-facts chain for this zero-symmetry branch has local reviews at each
project theorem node, but the full informal dependency closure remains open.
The current worktree also still lacks a reproduced Lean build and axiom check.

To regenerate the reviewed inventory, run:

```bash
python -m scripts.audit_grh_frontier --max-depth 10 --output harness/audits/grh_frontier_reviewed_20261204.audit --additional-run harness/runs/New_zeros_on_line_20261203T164818Z/run.json --additional-run harness/runs/LFunction_one_sub_eq_zero_20261204T020914Z/run.json --additional-run harness/runs/exists_isPrimitive_changeLevel_eq_20261204T021939Z/run.json --additional-run harness/runs/prod_euler_factor_ne_zero_20261204T022202Z/run.json
```

## Elaborated probe graph (2026-12-04)

The new `probe-lean extract` at `.verilib/probes/lean_GRH_b71194b.json` identifies
the same commit as this audit (`b71194b55ee57e5e61be48a5ffab1784bcd6dcbc`).
Run the following command to regenerate the compact, hashed
[probe inventory](grh_probe_20261204.audit):

```bash
python3 -m scripts.audit_grh_probe .verilib/probes/lean_GRH_b71194b.json
```

Following `term-dependencies` from all five main conclusions reaches 12,283
project atoms, including 7,759 atoms classified as `theorem`. All 54 candidates
in the earlier source scan are reachable after correcting one namespace omitted
by that scanner: `HasLogBound.pos` is `Data.HasLogBound.pos`. All 24 reviewed
targets are reachable. The probe lists 172 dependency names without matching
atoms in this extract, mostly generated helper names such as `.congr_simp`;
their status needs separate classification before claiming complete coverage.

This graph is a scope inventory, not an instruction to write 7,759 separate
informal proofs. Review should start with the five short conclusions in
`src/Main.lean`, then the first unreviewed proof obligations immediately under
`New.grh`: `Parameters.coprime_N₁_d`, `Parameters.instHeegD`, and
`instFactPrimeValNat_lib`. Continue by importance and dependency order, folding
routine instances and generated helper theorems into their parent argument.
The probe reports these atoms as `transitively-verified` with no assumptions,
but the pinned `lake build` and `PrintAxioms` checks in the plan have not yet
been reproduced in this worktree.

## First probe-guided proof batch (2026-12-05)

The six-target manifest is
[`grh_probe_first_pass.targets`](../targets/grh_probe_first_pass.targets).
It contains all five conclusions in `src/Main.lean` and
`Parameters.coprime_N₁_d`. Run or resume it with:

```bash
python3 harness/run_target_list.py --targets-file harness/targets/grh_probe_first_pass.targets --proof-only --max-rounds 2
python3 harness/run_target_list.py --targets-file harness/targets/grh_probe_first_pass.targets --resume-batch harness/batches/20261204T154151Z/batch.json --proof-only --max-rounds 1
```

The [batch record](../batches/20261204T154151Z/batch.json) now reports
`full_proofs_review_passed` for all six. Two automatic drafts omitted the
definitions of the target propositions; concise, LaTeX-validated repair bundles
for `LFunction_ne_zero_of_half_lt_re` and `LFunction_eq_zero_re` were fed through
the same fact audit and independent reviewer and passed. The first sandboxed
attempt failed to initialize the Codex generator due read-only filesystem
restrictions; its logs remain in the run directories. The frozen
[source inventory](grh_frontier_firstpass_20261205.audit) records 30 passing
local full proofs in all, including the preceding 24, with matching proof,
bundle, and source hashes. The [updated probe inventory](grh_probe_firstpass_20261205.audit)
maps all 30 to the elaborated proof graph.

`Parameters.instHeegD` and `instFactPrimeValNat_lib` are Lean instances,
although the probe calls their proof atoms `theorem`. Their source declarations
are at `src/New/Data/Different.lean:36` and
`src/Lib/General/NumberTheory/QuadField.lean:13`. The current full-proof harness
only extracts written `theorem` and `lemma` declarations, so these two were not
submitted as separate informal-proof targets. The former constructs a
`PrimeSevenModEight P.d` instance from the parameter conditions; the latter
packages the prime property of `d : Nat.Primes` into `Fact d.1.Prime`.
Their source was inspected, but no independent informal review is claimed.

## Allowed facts coverage check (2026-12-07)

Run the deterministic checker against the frozen 30-proof inventory:

```bash
python3 scripts/check_informal_fact_coverage.py --output harness/audits/informal_fact_coverage_20261207.audit
```

It starts at the five main conclusions and follows each reviewed proof's audited
`pending_dependency` facts. It verifies the saved run, proof, bundle, and source
hashes, the passing proof attempt, and its fact list. Missing reviewed proofs,
cycles, changed records, and Gaps in passing attempts are reported with a path
from a main conclusion. Exit status is zero only when this explicit fact-list
closure is covered. Use `--root New.zeros_on_line` to check one theorem.

The saved [coverage result](informal_fact_coverage_20261207.audit) is
`incomplete`: 90 root-to-gap paths identify 14 distinct project facts without
reviewed proof records. The zero-symmetry branch rooted at `New.zeros_on_line`
is covered by four reviewed proofs. This check does not decide whether a proof
omitted a fact from its written `allowed_facts`, nor whether the mathematics in
the proof is correct.

## Current stuck-proof report

Run `python3 -m scripts.report_informal_stuck` to reconcile saved passing runs
without generating new proofs, refresh the auto inventory and coverage, and
write [`informal_stuck_report.audit`](informal_stuck_report.audit) and the
advisory [`informal_retry_queue.queue`](../targets/informal_retry_queue.queue).
The report links each still-missing target to the most useful saved draft,
review issues, and repair suggestions. The queue is for planning targeted
repairs; it is not an approved-proof manifest and does not launch retries.
For subsequent generation, `scripts/advance_informal_fact_coverage.py` accepts
independent `--model` and `--reasoning-effort` settings, defaulting to
`gpt-6-sol` and `medium`.
