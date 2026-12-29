# RH 双稿整篇复核后的两轮补写

2026 年 12 月 29 日。按[补写流程](../../RH_TWO_TEX_REVIEW_LOOP.md)处理[进度记录](../../../summaries/RH.progress-and-plan.zh.md)中的两个问题。底稿取自 `c13a614`，与工作版本 `e1dc790` 的两份 TeX 相同。**状态为候选，待独立复核。** 两轮只改创新稿。核心稿保持条件性推导，旧队列未改动。

| 轮次 | 对照起点 | 候选稿中的核查范围 |
| --- | --- | --- |
| [B](B/draft.json) | [Filling.energy_fixingSet_le](../../../src/New/Filling/Moments.lean#L105) | §6–7，第 6–13 页。核查逐坐标积分和 Poisson 求和、主项系数、每处固定向量的节省、交叉项和截断尾项。另核对[两族补集](../../../src/New/Filling/Moments.lean#L189)、投影损失和维数比较。 |
| [C](C/draft.json) | [Data.heightLe_liftVolume_ratio](../../../src/New/Rows/LiftVolumeHeight.lean#L103) | §11，第 20–27 页。核查比较映射的满射性、两侧整性、逐处 Hecke 测试、类和与秩一投影。检查同一扭曲的各次幂是否恢复每个方向的负高度。 |

B 的两个局部目标此前已关闭，未重复登记。C 的四个附加核查目标及原始声明见该轮 `covered`。复核须连同创新稿第 5 节的实处构造、第 8–10 节的选点初值、实际系数和局部长度条件，以及 §11 的谱转移、内积公式一起判断。核查 Lean 源码时未重建工程。

## 重建候选稿

在仓库根目录运行下列代码。它在临时目录按 B、C 顺序生成两轮候选稿，核对创新稿的 SHA-256 并分别用 XeLaTeX 编译两遍。每轮的 `candidate` 目录只含两稿，供独立复核使用。

```python
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from harness import rh_two_tex_review as review

archive = Path("harness/audits/rh_two_tex_draft_20261229")
out = Path(tempfile.mkdtemp(prefix="rh-two-tex-"))
docs = {name: subprocess.check_output(["git", "show", f"c13a614:summaries/{name}"])
        for name in review.DOCUMENTS}
for stage, expected in [
    ("B", "d1ec3b85268fc76782e9fb0fe146bc6bbea9b1dd3c594930bbab7e2c6ad2f0fd"),
    ("C", "abbcefe1b079498d57dd2aa69460b450dc7beeb321cc61ac9d84d900a360c579"),
]:
    draft = json.loads((archive / stage / "draft.json").read_text(encoding="utf-8"))
    docs = review.candidate_documents(docs, draft)
    assert hashlib.sha256(docs[review.DOCUMENT_BY_KIND["innovation"]]).hexdigest() == expected
    candidate = out / stage / "candidate"
    candidate.mkdir(parents=True)
    for name, data in docs.items():
        (candidate / name).write_bytes(data)
    print(candidate)
    for _ in range(2):
        if not review.compile_documents(candidate.parent, candidate):
            raise RuntimeError(review.compilation_feedback(candidate.parent))
```
