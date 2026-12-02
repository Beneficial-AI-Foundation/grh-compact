# `Allowed facts` 的证明义务与处理方案

## 结论

在当前的证明草图实验中，`Allowed facts` 只应表示**当前节点暂时可以引用的前提**，不能表示这些前提已经通过整棵证明树的审核。凡是其中的数学命题尚未获得可核验的证明，就仍是一个证明义务：可以在当前草图中列为 Gap，也可以作为单独的上游定理节点继续展开。两种表示方式在整体验证中必须等价，不能因为写进 `Allowed facts` 就消失。

对 `theorem`/`lemma`、`definition` 和 `axiom` 的处理取决于它们的角色，而不是关键字：

| 来源 | 当前节点能否引用 | 整体审核中如何处理 |
| --- | --- | --- |
| 定义、记号 | 可展开其**精确定义** | 定义本身不提供其所定义命题的证明；声称存在性或性质时另建证明义务 |
| 已核验的定理或引理 | 可以 | 保存精确 Lean 声明和审核证据；其依赖也必须在选定信任边界内闭合 |
| 尚未核验的项目定理或引理 | 可用于**条件性**检查 | 建立依赖型 Gap；完成前不得把根目标标为整体通过 |
| 公理 | 仅在明确接受的信任边界内引用 | 单列公理名称、完整类型和来源；不能称为已证明，也不能悄悄当作普通定理 |
| 草图作者自行写出的自然语言结论 | 暂不可直接作为已解决前提 | 绑定到精确 Lean 声明并检查陈述匹配；否则列为 Gap 或未解析前提 |

数学上的小步骤可以保留为草图内的 `Gap 1`、`Gap 2`；已有 Lean 声明的未核验前提可以保留声明名，作为依赖型 Gap 排队。这里的“已核验”必须说明是 **Lean 内核检查、非形式化复核，还是人工检查**，不能混用这几种证据。

## 当前运行暴露的问题

以 [`20261130T085611Z` 依赖树](rh_trees/20261130T085611Z/tree.json)为例，前 10 个节点的最终草图共有 13 个编号 Gap，均获 `proved informally`；但队列中仍有 38 个待处理节点。这 13 个结果只涉及草图作者选出的局部步骤。

- [`riemannHypothesis` 草图](runs/riemannHypothesis_20261130T085611Z/round_01/riemannHypothesis_20261130T085611Z_round_01.tex)把右半平面非零性 `allChi` 放在 `Allowed facts`，两个编号 Gap 只检查反射点条件和余弦因子。
- [`allChi` 草图](runs/allChi_20261130T090201Z/round_01/allChi_20261130T090201Z_round_01.tex)把窗口估计、比较估计和非零性判据写在主线及 `Allowed facts`；编号 Gap 只处理有限 Euler 乘积。
- [`every_character_of_literature_of_vWin` 草图](runs/UpperTheory_LiteratureTheorems_every_character_of_literature_of_vWin_20261130T091010Z/round_03/UpperTheory_LiteratureTheorems_every_character_of_literature_of_vWin_20261130T091010Z_round_03.tex)引用 Green、theta、covolume 等大量上游结果，唯一编号 Gap 仍是 Euler 因子非零；该节点在依赖树中列出 21 个直接项目定理引用。

这些事实不因此被判为错误；问题是**它们的准确陈述和证明状态没有在草图复核时逐条核验**。目前[生成提示词](prompts/latex_sketch_summarizer.md)要求作者自行概括允许事实，[复核脚本](run_account_informal_review.sh)把整份草图交给另一个 AI 当作输入；[单节点脚本](run_sketch_loop.py)只根据主线和编号 Gap 的复核结果设置 `passed`。[依赖树脚本](run_rh_sketch_tree.py)另用源码文本启发式寻找部分定理引用，未把 `Allowed facts` 的每一项和精确 Lean 声明建立可检查的对应关系。因而 `passed` 只能解释为“在草图所列前提下，局部非形式化论证通过”。

## 建议的数据契约

每条 `Allowed fact` 应有独立记录，至少包含：

```json
{
  "id": "AF-001",
  "claim": "草图中实际使用的完整命题",
  "kind": "theorem_dependency",
  "lean_name": "Namespace.declaration",
  "lean_type": "从固定源码版本取得的完整类型",
  "source": "src/path/File.lean",
  "source_sha256": "...",
  "audit_status": "pending",
  "verification_level": null,
  "evidence": null
}
```

`kind` 至少区分定义展开、项目定理依赖、信任边界内的外部定理、公理和未解析声明。`audit_status` 至少区分 `pending`、`verified`、`rejected`、`assumed_axiom`；`verification_level` 记录 Lean 内核、非形式化复核或人工检查等证据级别。自然语言 `claim` 与 `lean_type` 之间若不能自动建立精确对应，须人工确认或将该项保持为 `pending`；仅找到相似名称不算验证。复核者只能引用清单中的完整前提；草图中出现清单外、且不能由基础逻辑或定义展开直接得到的数学断言，必须新增证明义务。

## 判定和传播规则

1. **先检查前提，再复核草图。** 冻结目标声明、允许事实清单、源码哈希和信任边界。生成器可以提议新增前提，但不能自行把它标为已核验。
2. **局部结果与整体结果分开。** 编号 Gap 全部证明且主线闭合时，只记录 `local_informal_passed`。若任一允许事实为 `pending`，当前节点的整体状态是 `conditional_on_dependencies`。
3. **递归清偿依赖型 Gap。** 每个未核验的项目 theorem/lemma 建独立节点，记录精确声明及其再次引用的前提。重复引用合并，同义声明不能凭自然语言合并；循环依赖须显式报告。
4. **根状态向上传播。** 根节点只有在局部复核通过、所有依赖均处于所要求的已核验状态、所有公理都在声明的信任边界内、且没有未解析前提时，才可报告相应级别的整体通过。达到节点上限或前沿非空时只能报告未完成。
5. **区分证明强度。** 非形式化通过不等于 Lean 内核通过；即使所有依赖节点都获非形式化通过，也只能报告“完整依赖树的非形式化复核通过”。若要声称形式化证明已核验，还需 Lean 构建和依赖公理审计。

## 实施顺序和验收点

1. 先为草图增加结构化的允许事实清单与校验器；无法解析或无法对应声明的项目立即失败或保持 `pending`，不可默认为已证明。
2. 将源码引用扫描作为候选发现手段，并用 Lean 的实际声明信息核对名称、类型和依赖。定义、实例、宏或自动化引入的依赖不能因文本扫描未发现就被视为不存在。
3. 修改状态命名和树汇总：保留局部复核结果，另列 `pending_dependencies`、`assumed_axioms`、`unresolved_facts`，并计算根的整体状态。
4. 用受控样例验收：草图把目标自身写成允许事实必须被拒绝；未核验项目定理必须使根保持条件性状态；定义不能充当存在性证明；上游失败、循环引用和未解析自然语言前提必须传递到根状态。

在这些改动完成前，现有运行记录仍可用于研究局部草图的可重建性，但不能用于判断 RH 的困难步骤已经解决。
