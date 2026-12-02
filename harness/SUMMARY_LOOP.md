# Summary agent 当前怎么循环

单节点运行从一个指定的 Lean 定理开始。脚本读取它的原证明，生成一份不超过 500 个英文词的 LaTeX 证明草图。草图写出证明主线，并把需要补证的步骤（包括原先可能写成 `background` 的数学断言）列为 `Gap 1`、`Gap 2` 等。**这些 gap 只是草图中的数学命题，不需要在 Lean 源码中有对应的 theorem。** `Allowed facts` 只列具名的 Lean 声明；若没有此类依赖，列表可为空。

接下来反复做这几步：

1. 检查草图能否编译、是否超过词数限制，以及 gap 编号是否连续。检查失败就重新生成。
2. 用一个新会话复核草图：**先暂时假设所有 gap 的完整陈述为真**，检查草图主线能否推出当前目标，单独记录这个条件性结论及缺失环节；再逐个尝试证明 gap；最后检查去掉临时假设后整份论证是否闭合。即使某项义务尚未证明，也能判断草图主线是否接得上；但不能判定完整论证通过。
3. 如果复核没通过，**overall agent** 阅读草图和复核意见，决定下一步：若假设所有 gap 后主线仍不闭合，就修改当前草图；若主线闭合但有未证明的 gap，可为其中一个写子草图，或修改当前草图（包括有问题的 gap 陈述）。决定和理由会保存下来。
4. 若选择展开 gap，先只给生成器该 gap 的原陈述、父草图的记号和允许事实，在 `bwrap` 文件系统隔离中尝试写出**无新 gap** 的完整 informal 证明。隔离会遮住仓库、原有 Codex 会话目录及仓库外的指定 Lean 源文件；若隔离不可用则停止，不降级为普通运行。独立会话复核盲证明；若通过，就把证明交给父草图的新复核会话。若失败，才让生成器阅读 Lean 原证明，为同一 gap 写可带新 gap 的子草图并独立复核；子目标通过后再交给父层复核。若子草图仍未通过，问题交回父层 overall agent。

例如，第一次复核原草图时，Gap 1 未通过，Gap 2 通过。overall agent 若判断 Gap 1 陈述合理，就为它生成子草图；子草图可以提出 Gap 3、Gap 4。若它判断 Gap 1 缺少假设，就修改原草图并重新复核，而不悄悄把子目标改弱。gap 编号在一次运行中全局连续。

只有**假设 gap 后的主线闭合、所有 gap 都有独立的 informal 证明，且完整论证闭合**，运行才记为 `local_informal_passed`。具名 theorem Allowed facts 是另外的依赖义务；单节点状态不宣称其已证明，树运行单独跟踪依赖。这只是 AI 的 informal 复核，**不是 Lean 类型检查**。

反复拆分 gap **不保证**最终能消除所有 gap：某个 gap 可能需要新的关键思路、原陈述可能有误，或者子草图一直产生新的未证明步骤。当前脚本也有生成次数和递归深度上限。

入口是 [`run_sketch_loop.py`](run_sketch_loop.py)：

```bash
python3 harness/run_sketch_loop.py --source src/path/to/Target.lean --target Namespace.theoremName
```

显式指定 `--source` 和 `--target` 时运行单节点循环。`--max-rounds` 限制该节点生成的草图或盲证明总数，默认 3；每次盲证明也占一次额度。`--max-depth` 限制子 gap 深度，默认 4。`--overall-model` 可单独指定 overall agent 的模型。未在限额内完成时记为 `round_limit_reached`。

## 从黎曼猜想顶层展开

不指定 `--source` 和 `--target` 时，入口从当前仓库 `grh-compact/src/Main.lean` 的 `riemannHypothesis` 开始，按源码中识别出的项目定理引用逐层生成草图。扫描器也兼容原仓库的 `src/Main.lean` 布局；两者同时存在时优先使用根目录下的 `src/`：

```bash
python3 harness/run_sketch_loop.py --max-rounds 3
```

先检查当前仓库的入口与直接依赖，可运行 `python3 harness/run_sketch_loop.py --dry-run`。运行此流程不需要 `probe-lean`；`finite_index_probe` 和 `mem_ker_pd_probe` 是独立的辅助目录。

每个定理节点独立执行上面的单节点循环，**500 英文词限制分别应用于每个节点**。程序会持续处理扫描发现的项目定理，直到待处理队列为空；运行期间的待处理依赖保存在 `harness/rh_trees/<时间>/tree.json` 的 `frontier` 中。完成扫描后树状态为 `source_scan_exhausted`，不会因为根节点草图通过而报告整个 RH 为 `passed`。`--dry-run` 仅显示顶层直接引用，不调用模型。

若只想处理有限个定理节点，可加 `--max-nodes 10`。它限制整次树运行处理的节点数；`--max-rounds 10` 仍限制每个节点各自的草图轮数。达到节点上限时，树状态为 `node_limit_reached`，未处理的节点保存在 `frontier` 中。默认不限制节点数。

运行时终端会即时显示当前定理节点，以及每轮的任务类型、生成完成、独立复核、整体决策和结束状态。单次 Codex 调用期间仍可能需要等待，下一条进度会在该调用返回后出现。

依赖发现使用源码引用的启发式扫描，可能漏掉由定义、实例或自动化隐含引入的依赖；`source_scan_exhausted` 只表示这次扫描的前沿为空，**不表示 RH 证明完成或经过 Lean 依赖审计**。

树运行结束时，脚本会在各轮草图的 `Allowed facts` 中为已生成子定理草图添加 `[open LaTeX sketch]` 链接，并重新编译 PDF。链接指向相对于父草图 PDF 的子定理 `.tex` 文件；PDF 阅读器可能要求确认打开本地文件。尚未生成草图或无法解析的事实保持无链接。已有树运行可执行 `python3 harness/link_sketches.py harness/rh_trees/<时间>/tree.json` 补写链接；原始生成内容保存在每轮的 `generator_answer.tex`。

草图、overall agent 的决定和每步状态保存在 `harness/runs/`，复核记录保存在 `harness/reviews/`。[`mem_kerPD` 试跑](runs/GlobalTheory_SquareAgree_mem_kerPD_20261127T105607Z/run.json)通过了原草图的两个 gap。2026-11-30 的 [`normPrimes_short_interval_lower` 自然试跑](runs/GlobalTheory_Hk_normPrimes_short_interval_lower_20261130T032218Z/run.json)也在第一次复核通过。随后在[受控分支试验](runs/GlobalTheory_Hk_normPrimes_short_interval_lower_20261130T032828Z/run.json)中，首轮草图复用该自然试跑的结果，并人工注入首轮复核失败；真实 overall agent 选择展开 Gap 1，真实子草图生成和独立复核通过，真实父层复核也通过。这个试验验证了后半段的实际模型调用，但没有观察到自然产生的复核失败。
