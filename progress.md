# Informal 证明进展

更新时间：2026-12-03

## `weightedNorm_zero`

- 运行记录：`harness/runs/weightedNorm_zero_20261202T151741Z/run.json`
- 当前状态：`local_informal_passed`。完整 LaTeX 证明已通过独立的非形式复核；这不等于 Lean 形式验证。
- 完整证明：`harness/runs/weightedNorm_zero_20261202T151741Z/proof_01/full_proof.tex`
- 结构化清单：同目录的 `full_proof_bundle.json` 同时包含 `proof_tex` 和 `allowed_facts`。
- 事实审计：`proof_01/fact_audit/result.json` 的 `issue` 为 `null`；`pow_zero`、`one_mul`、`MeasureTheory.lintegral_congr`、`MeasureTheory.Integrable.enorm_toL1` 四项均为 `informally_entailed`。
- 完整证明为 352 词、没有 Gap，已直接复用为最终展示稿：`sketch_status` 为 `full_proof_reused`，`compression_attempts` 为 0。

该定理的本地 informal 流程已完成；无需再生成压缩草图。

## RH 依赖树

最近的树记录是 `harness/rh_trees/20261202T082032Z/tree.json`，状态为 `error`。其中已处理 8 个节点，`frontier` 有 15 个条目（14 个不同定理名）。把未完成的已处理节点与前沿按名称合并，当前记录中有 21 个不同名称尚未达到节点完成状态。

这个数字不是剩余完整证明的准确总数：有的节点已有完整证明、只待压缩或复核；源码依赖扫描是启发式的，后续还可能发现新节点。该树记录也未纳入上面的 `weightedNorm_zero` 运行。
