# 完整证明优先的 informal harness

默认入口先为每个目标定理生成不限词数的完整 LaTeX informal proof。生成器读取目标 Lean 源码，写出定义展开、计算、所用具名事实以及它实际依赖的 Lean 检查命令与结果。没有未证步骤时可以是零 Gap；只有真实缺口才列出带完整变量、假设和结论的编号 Gap。生成稿及源码 SHA-256 保存在 `harness/runs/`。

独立复核者只收到冻结的目标、完整证明、允许事实和明确写入的检查材料，不读取原证明。复核失败会保存具体义务；当主线在假设 Gap 后能闭合时，harness 才展开未证 Gap，保存父子关系和子证明，再将其交回父层复核。完整证明通过后，才生成不超过 500 词的 LaTeX 草图。草图必须链接到已保存的完整证明；另一独立复核者检查其目标、每个断言和具名依赖是否忠实。`run.json` 分别记录 `full_proof_status` 和 `sketch_status`。只有两项检查都通过时，单节点才为 `local_informal_passed`。

## 运行

```bash
python3 harness/run_sketch_loop.py --source src/path/to/Target.lean --target Namespace.theoremName
python3 harness/run_sketch_loop.py --max-rounds 3
```

不指定目标时，从 `riemannHypothesis` 开始处理启发式源码扫描得到的可达项目 theorem/lemma 依赖。扫描不是完整的 Lean 依赖审计；树状态 `source_scan_exhausted` 只表示扫描前沿为空，不代表 RH 已获证明。`--dry-run` 只显示目标和直接依赖。`--max-nodes` 限制本次树处理节点数。

预算分开计算：`--max-rounds` 是每个目标或子目标的完整证明修订次数，`--max-gap-expansions` 是单节点可展开的 Gap 总数，`--max-compression-rounds` 是草图压缩次数；`--max-depth` 限制 Gap 深度。预算耗尽时，`run.json` 保留具体失败义务。500 词限制只用于最终展示稿。

```bash
python3 harness/run_sketch_loop.py --resume-run harness/runs/<运行名>/run.json --max-rounds 3 --max-compression-rounds 4
python3 harness/run_sketch_loop.py --resume-tree harness/rh_trees/<时间戳>/tree.json --max-rounds 3
```

续跑会核对目标、源码及提示词哈希。新流程的 `--max-rounds` 为每个未完成目标增加的完整证明修订预算；已有通过复核的完整证明会直接进入压缩。旧 `informal-sketch-loop/v6` 运行仍按原草图流程续跑，旧轮次计入其 `--max-rounds` 累计上限。

旧版草图流程可显式加 `--legacy-sketch-loop` 用于复现历史运行。它要求首稿不超过 500 词且至少一个 Gap；新运行默认不使用它。

树仍先处理顶层目标的可达依赖。单节点通过仅表示 AI informal 复核通过；具名 theorem 的证明及声明匹配继续由树节点跟踪。链接到完整证明的压缩稿在复核后保持冻结；旧版 `link_sketches.py` 只处理旧草图记录，不改写已复核的新流程文档。
