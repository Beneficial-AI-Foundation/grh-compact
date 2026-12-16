# 完整证明优先的 informal harness

## 按 Lean 文件生成、逐声明复核

```bash
python3 harness/file_informalization.py src/New/Endgame/ShortAndEnough.lean --dry-run
python3 harness/file_informalization.py src/New/Endgame/ShortAndEnough.lean --run-dir harness/file_runs/short-and-enough
```

新入口先在一次 Codex 调用里读取整份 Lean 文件，逐条解释具名定义、结构和定理，并在证明步骤上标出所用声明。随后每条声明使用一个新的只读 Codex 会话复核。复核结果指出有问题的声明、证明步骤、缺失论证和修订建议。引用的位置与当前源码核对后才生成链接。

默认每条声明最多触发一次修订。修订器可以改当前声明的 informal 文本，也可以按复核意见改一条被引用的本文件定义说明。相关证明会重新复核。发现疑似 Lean 源码问题时，记录具体问题供人工处理。

每次运行保存 `informal.tex`、`run.json` 和各次调用的输入、输出及事件日志。LaTeX 导出使用 Pandoc，编译时使用 XeLaTeX 和 DejaVu 字体。用同一个 `--run-dir` 可继续当前源码版本的运行。加 `--draft-only` 只生成首稿，加 `--max-repairs 2` 可增加每条声明的累计修订预算。退出码 0 表示所选阶段完成，1 表示仍有待修订的复核意见，2 表示运行或输入错误。

已有运行可用 `--export-only` 从 `run.json` 重新导出 LaTeX，复用保存的正文、引用和复核状态。

```bash
python3 harness/file_informalization.py src/New/Endgame/ShortAndEnough.lean \
  --run-dir harness/file_runs/short-and-enough --export-only
```

声明清单根据写出的 Lean 源码定位常见具名声明。宏生成的声明、匿名命令、自动生成的投影和项目外的传递证明依赖不在整文件复核范围内。复核通过表示当前 informal 论证在引用的前置声明下闭合。

## 从 Allowed facts 缺口自动推进

`scripts/advance_informal_fact_coverage.py` 从五个主结论的已复核 proof 清单出发，
选择一个仍缺少独立复核 proof 的项目内事实，运行完整证明生成、事实审核和独立复核，
然后更新 `harness/audits/informal_auto_inventory.audit` 和
`harness/audits/informal_auto_coverage.audit`。中断后再次运行会复用已通过的运行记录。
默认每次最多生成一个目标；可以提高单次目标数。遇到生成或复核失败时停止并保留运行记录。

```bash
python3 scripts/advance_informal_fact_coverage.py --dry-run
python3 scripts/advance_informal_fact_coverage.py
python3 scripts/advance_informal_fact_coverage.py --max-targets 5
```

选择顺序按缺失事实的不同直接引用者数量、报告路径数量和距离主结论的深度确定。
此入口只推进显式 `allowed_facts` 清单闭包，不判断证明正文是否漏列事实。

默认入口先为每个目标定理生成不限词数的完整 LaTeX informal proof。生成器一次输出 JSON，其中包含证明正文 `proof_tex` 和结构化的 `allowed_facts`；harness 从清单生成 LaTeX 的 `Allowed facts` 区段，并在审计前保存原始 JSON。生成器读取目标 Lean 源码，写出定义展开、计算、所用具名事实以及它实际依赖的 Lean 检查命令与结果。没有未证步骤时可以是零 Gap；只有真实缺口才列出带完整变量、假设和结论的编号 Gap。生成稿及源码 SHA-256 保存在 `harness/runs/`。

事实审核器在只读模式下访问仓库，按需检查具名事实的源码、相关定义和 Lean 类型，核对其 informal 陈述并记录项目内依赖。项目内定理的陈述匹配不等于它的证明已完成。证明审核器在独立线程中收到冻结的目标、完整证明和已审核的允许事实；默认可只读查阅当前仓库中的相关定义及前置声明，必须记录查阅用途及支持的步骤，不得以目标或等价定理的 Lean 证明代替 informal 论证。`review_mode` 区分 `source_assisted` 与旧式 `blind`；工具事件和运行审计单独保存。复核失败会保存具体义务；当主线在假设 Gap 后能闭合时，harness 才展开未证 Gap，保存父子关系和子证明，再将其交回父层复核。完整证明通过后，如果文档没有 Gap 且不超过 500 词，就直接将已复核的完整证明作为最终展示稿，不再生成或复核重复的草图。否则，生成不超过 500 词的 LaTeX 草图；草图必须链接到已保存的完整证明，另一独立复核者检查其目标、每个断言和具名依赖是否忠实。`run.json` 分别记录 `full_proof_status` 和 `sketch_status`。最终展示稿确定并通过相应复核后，单节点才为 `local_informal_passed`。

源码名称查找只提供线索；若未找到，事实审核器仍自行搜索。审核器对找到的定理返回源码路径、声明行号和文件 SHA-256，程序核对位置确为同名声明并重新计算哈希后才接受审核结论。

## 运行

```bash
python3 harness/run_sketch_loop.py --source src/path/to/Target.lean --target Namespace.theoremName
python3 harness/run_sketch_loop.py --max-rounds 3
```

对指定列表中的定理逐项运行时，把 `source`、`target`（必要时还可加 `declaration_line`）写入 JSON 文件，格式见 `harness/targets.json.example`：

```bash
python3 harness/run_target_list.py --targets-file harness/targets.json.example --dry-run
python3 harness/run_target_list.py --targets-file harness/targets.json.example
```

列表按给定顺序处理。每项的完整运行保存在 `harness/runs/`，批次状态和日志保存在 `harness/batches/`；单项失败不阻断后续项目。中断后可用 `--resume-batch harness/batches/<时间戳>/batch.json` 续跑未完成项，列表文件必须保持原样。
使用 `--proof-only` 时，批次只续跑未通过完整证明复核的项目；全部通过后批次状态为 `full_proofs_review_passed`，不表示压缩草图已完成。
若某目标在批次外单独通过复核，可在续跑时加 `--skip-target <定理名>`；该目标记为 `skipped`，不会被误记为批次内已通过，之后不带该参数续跑仍可处理它。

不指定目标时，从 `riemannHypothesis` 开始处理启发式源码扫描得到的可达项目 theorem/lemma 依赖。扫描不是完整的 Lean 依赖审计；树状态 `source_scan_exhausted` 只表示扫描前沿为空，不代表 RH 已获证明。`--dry-run` 只显示目标和直接依赖。`--max-nodes` 限制本次树处理节点数。

预算分开计算：`--max-rounds` 是每个目标或子目标的完整证明修订次数，`--max-gap-expansions` 是单节点可展开的 Gap 总数，`--max-compression-rounds` 是草图压缩次数；`--max-depth` 限制 Gap 深度。预算耗尽时，`run.json` 保留具体失败义务和对应的 `repair_suggestions`。500 词限制只用于最终展示稿。独立复核对每个 `issues` 条目给出对应的修改建议，指出需要修改的陈述、证明步骤或展示证据；下一轮完整证明或压缩草图会收到这些建议。建议须经核查，不能直接当作已证事实。

完整证明首次 LaTeX 编译失败时，harness 会在同一证明轮次内最多修复两次：将失败稿和编译日志交回生成器，要求只修语法，并逐次重新编译。修复稿必须保留原来 Allowed facts 的名称和顺序；其中的 LaTeX 转义可修复，之后仍须通过事实审核。每次修复稿、日志和结果保存在该轮的 `latex_repair_*` 目录及 `run.json`；只有编译通过才进入事实审核和独立证明复核。两次均失败后，该证明轮次才记为无效。

完整证明生成时可以查询依赖定理的 Lean 类型，以准确列出 Allowed facts；不能检查目标定理或用其 Lean 编译结果证明非形式化论证。生成稿不得包含 `Lean checks` 段落。独立审核不运行 Lean，只检查提交的数学论证；目标定理的 Lean 检查记录不算证明依据。

若最后一次完整证明只因 Allowed facts 审核失败，`--resume-run` 会先校验并复用已冻结的 proof bundle，再在新的 `fact_audit_retry_*` 目录中重审事实；通过后直接进入独立证明审核，不消耗新的证明生成次数。若重审仍失败，才生成下一份修订稿。

```bash
python3 harness/run_sketch_loop.py --resume-run harness/runs/<运行名>/run.json --max-rounds 3 --max-compression-rounds 4
python3 harness/run_sketch_loop.py --resume-tree harness/rh_trees/<时间戳>/tree.json --max-rounds 3
```

续跑会核对目标、源码及提示词哈希；未完成的完整证明允许采用新版完整证明提示词，并记录旧哈希。新流程的 `--max-rounds` 为每个未完成目标增加的完整证明修订预算；已有通过复核的完整证明会直接进入压缩。旧 `informal-sketch-loop/v6` 运行仍按原草图流程续跑，旧轮次计入其 `--max-rounds` 累计上限。

旧版草图流程可显式加 `--legacy-sketch-loop` 用于复现历史运行。它要求首稿不超过 500 词且至少一个 Gap；新运行默认不使用它。

树仍先处理顶层目标的可达依赖。单节点通过仅表示 AI informal 复核通过；具名 theorem 的证明及声明匹配继续由树节点跟踪。链接到完整证明的压缩稿在复核后保持冻结；旧版 `link_sketches.py` 只处理旧草图记录，不改写已复核的新流程文档。
