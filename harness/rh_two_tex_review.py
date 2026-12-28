"""每轮解决一个数学问题，允许覆盖多个 Lean 引理，再逐项独立验收。"""

import argparse
import copy
import fcntl
import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

try:
    from .fact_audit import verify_location
except ImportError:
    from fact_audit import verify_location


ROOT = Path(__file__).resolve().parents[1]
DOCUMENT_BY_KIND = {"framework": "RH.core-proof.zh.tex", "innovation": "RH.main-innovation.zh.tex"}
DOCUMENTS = tuple(DOCUMENT_BY_KIND.values())
DEFAULT_RUN = ROOT / "harness/file_runs/rh_two_tex_review"
GROUP_SIZE = 4
SEEDS = (
    ("Data.exists_besselSystem", "Filling/FillingData", 56,
     "构造具有所需 Weyl 型、再生性质和能量控制的实际无穷处 Bessel 系统。"),
    ("Filling.energy_fixingSet_le", "Filling/Moments", 105,
     "证明固定向量区域的能量估计，核对定理 B 使用的主项归一化。"),
    ("Filling.energy_compl_besselS_le", "Filling/Moments", 189,
     "证明定理 B 用到的补集振幅能量界。"),
    ("norm_schurJet_le", "Curve/JetDivisibility", 65,
     "从实际 theta 局部正规形及耦合损失推出子式微分的估值。"),
    ("Data.seesaw", "Seesaw/SeesawTheorem", 135,
     "构造共同参数上的 seesaw 有限核并给出实际提升的比较恒等式。"),
    ("exists_isFitFamily", "Selmer/FitTwistsExist", 24,
     "在每个有限处构造前 m 次幂同时满足各层分母预算的同一个扭曲。"),
    ("Data.volume_iota_eq_prod_liftVolume", "Rows/RowVolume", 37,
     "将实际提升链的 Gram 行列式化成单层体积的乘积，并核对非零性和标量预算。"),
)
WORKFLOW = Path(__file__).with_name("RH_TWO_TEX_REVIEW_LOOP.md")


def workflow_instructions() -> tuple[str, str]:
    """Load common manuscript guidance and separate reviewer-only acceptance criteria."""
    workflow = WORKFLOW.read_text(encoding="utf-8")

    def section(name: str) -> str:
        start, end = f"<!-- prompt:{name} -->", f"<!-- /prompt:{name} -->"
        _, _, body = workflow.partition(start)
        body, found, _ = body.partition(end)
        if not found or not body.strip() or workflow.count(start) != 1 or workflow.count(end) != 1:
            raise RuntimeError(f"{WORKFLOW} 中的提示词段落 {name} 缺失、重复或格式错误")
        return body.strip()

    common = f"""每轮解决一个数学问题，允许覆盖多个 Lean 引理，再逐项独立验收。
不修改 Lean 文件或现场的 TeX 文件。
文稿应能凭两稿和 Mathlib、`src/Lib` 的已证背景重建证明。按具体论证分稿，
不要按引理名、源码目录、篇幅或旧记录中的文件分配。不要为分稿搬动已有的正确论证。
framework（证明框架）写入 {DOCUMENT_BY_KIND['framework']}，说明已得结论如何接通主线，
包括共同参数、适用条件、定理 A/B/C 的调用、余体积比较以及如何推出最终结论。
innovation（新数学）写入 {DOCUMENT_BY_KIND['innovation']}，说明不看 Lean 证明时，
仅凭两份文稿和允许的数学背景，一流数学家也难以自行想到的关键构造、技巧或证明思路。
例如，构造有限处筛核并证明频率界属于新数学，将已得能量界代入定理 B 属于证明框架。
{section('innovation')}
避免重复推导。纠错时按该段在所在稿中的作用归类。"""
    return common, section("criteria")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            if path.exists():
                temp.chmod(path.stat().st_mode & 0o777)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def save(path: Path, state: dict) -> None:
    atomic_write(path, (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode())


def initial_state() -> dict:
    return {"gaps": {name: dict(name=name, source=f"src/New/{module}.lean", line=line,
                                goal=goal, needs=[], status="open")
                     for name, module, line, goal in SEEDS}, "integration": None}


def confirmed_dependencies(gap: dict) -> list[str]:
    return gap["needs"] if gap.get("needs_confirmed_for_reconstruction") else []


def manually_closed(gap: dict) -> bool:
    return gap["status"] == "closed" and gap.get("closed_by") == "manual"


def closure_summary(state: dict) -> str:
    gaps = state["gaps"].values()
    closed = sum(gap["status"] == "closed" for gap in gaps)
    manual = sum(map(manually_closed, gaps))
    reviewed = sum(gap["status"] == "closed" and not manually_closed(gap) and bool(gap.get("review"))
                   for gap in gaps)
    return (f"已关闭 {closed}/{len(gaps)} 个已登记缺口，其中独立复核关闭 {reviewed} 项，"
            f"人工关闭 {manual} 项。整篇证明仍须独立验收。")


def gap_statuses(state: dict) -> dict[str, str]:
    return {name: gap["status"] for name, gap in state["gaps"].items()}


def progress_summary(before: dict[str, str], after: dict[str, str], *, names: bool = True) -> str:
    old = [name for name, status in before.items() if status != "closed" and after[name] == "closed"]
    new = [name for name, status in after.items() if name not in before and status == "closed"]
    added = sum(name not in before and status != "closed" for name, status in after.items())
    start = sum(status != "closed" for status in before.values())
    end = sum(status != "closed" for status in after.values())

    def count(items):
        return f"{len(items)} 项" + (f"（{'、'.join(items)}）" if names and items else "")

    return (f"未关闭 {start} → {end} 项，关闭原有缺口 {count(old)}，"
            f"新登记并关闭 {count(new)}，新增未关闭 {added} 项")


def ready_gaps(state: dict) -> list[dict]:
    gaps = state["gaps"]
    seen = set()

    def ready(gap: dict):
        if gap["status"] != "open" or gap["name"] in seen:
            return
        seen.add(gap["name"])
        outstanding = [gaps[name] for name in confirmed_dependencies(gap)
                       if gaps[name]["status"] != "closed"]
        if not outstanding:
            yield gap
        for dependency in outstanding:
            yield from ready(dependency)

    candidates = (target for gap in gaps.values() for target in ready(gap))
    return sorted(candidates, key=lambda gap: gap.get("retry_order", 0))


def ready_gap(state: dict) -> dict | None:
    return next(iter(ready_gaps(state)), None)


def plan_groups(state: dict, reserved: set[str]) -> list[list[str]]:
    """Group ready siblings with their common parent, then follow the chain upwards."""
    gaps = state["gaps"]
    ready = [item["name"] for item in ready_gaps(state)]
    pending = {name: [child for child in confirmed_dependencies(item)
                      if gaps[child]["status"] != "closed"]
               for name, item in gaps.items() if item["status"] == "open"}
    taken = reserved.copy()
    groups = []
    for name in ready:
        if name in taken:
            continue
        group = [name]
        while len(group) < GROUP_SIZE:
            for parent, children in pending.items():
                if parent in taken or parent in group or group[-1] not in children:
                    continue
                siblings = [child for child in children if child not in group]
                if len(group) + len(siblings) >= GROUP_SIZE:
                    continue
                if all(child in ready and child not in taken for child in siblings):
                    group.extend([*siblings, parent])
                    break
            else:
                break
        groups.append(group)
        taken.update(group)
    return groups


def schedule_retry(state: dict, gap: dict) -> None:
    gap["retry_order"] = 1 + max(item.get("retry_order", 0) for item in state["gaps"].values())


def save_retry(state_file: Path, state: dict, gap: dict) -> None:
    schedule_retry(state, gap)
    save(state_file, state)


def checked_location(item: dict) -> dict:
    location, error = verify_location(item["name"], item["source"], item["line"])
    if error or not location["source"].startswith("src/New/"):
        raise ValueError(f"{item['name']}: {error or '需要 src/New 中的声明'}")
    return location


def defer(state: dict, gap: dict, dependencies: list[dict]) -> None:
    gaps = state["gaps"]
    names = []
    for item in dependencies:
        checked_location(item)
        name = item["name"]
        if not item["goal"].strip():
            raise ValueError(f"{name}: 缺少精确的证明义务")
        frontier = [name]
        seen = set()
        while frontier:
            node = frontier.pop()
            if node == gap["name"]:
                raise ValueError(f"循环依赖：{gap['name']} → {name}")
            if node not in seen:
                seen.add(node)
                frontier.extend(confirmed_dependencies(gaps.get(node, {})))
        if gaps.get(name, {}).get("status") == "closed":
            raise ValueError(f"{name} 已关闭。请指出稿中仍缺的具体声明或应用条件。")
        if name not in names:
            names.append(name)
    for item in dependencies:
        gaps.setdefault(item["name"], dict(item, needs=[], status="open"))
    if names:
        gap["needs"] = list(dict.fromkeys([*confirmed_dependencies(gap), *names]))
        gap["needs_confirmed_for_reconstruction"] = True
        gap.pop("retry_order", None)


def model(directory: Path, stage: str, schema: str, prompt: str) -> dict:
    answer = directory / f"{stage}.json"
    (directory / f"{stage}.prompt.txt").write_text(prompt, encoding="utf-8")
    command = ["codex", "exec", "--ephemeral", "--no-subagents", "--sandbox", "read-only",
               "--json", "--output-schema", str(ROOT / "harness/prompts" / schema),
               "--output-last-message", str(answer), "-"]
    with (directory / f"{stage}.events.jsonl").open("w") as events, (
        directory / f"{stage}.stderr.txt"
    ).open("w") as errors:
        result = subprocess.run(command, input=prompt, text=True, cwd=ROOT,
                                stdout=events, stderr=errors)
    events = (directory / f"{stage}.events.jsonl").read_text(encoding="utf-8").splitlines()
    types = {json.loads(line).get("type") for line in events if line.strip()}
    if (result.returncode or not answer.is_file() or "turn.completed" not in types
            or types & {"error", "turn.failed"}):
        raise RuntimeError(f"{stage} 未完成，日志位于 {directory}")
    return json.loads(answer.read_text(encoding="utf-8"))


def candidate_documents(originals: dict[str, bytes], draft: dict) -> dict[str, bytes]:
    edits = draft["edits"]
    if draft["status"] == "no_edits" and not edits:
        return originals
    if draft["status"] != "drafted" or not edits:
        raise ValueError("仅 drafted 可提交修改，且至少须补写一份文稿")
    replacements = {name: [] for name in originals}
    for edit in edits:
        name = DOCUMENT_BY_KIND.get(edit["kind"])
        if name is None:
            raise ValueError("补写类型须为 framework 或 innovation")
        before = originals[name].decode()
        old, new = edit["old_text"], edit["new_text"]
        start = before.find(old)
        if not old or start < 0 or before.rfind(old) != start or not new.strip() or new == old:
            raise ValueError(f"{name} 须替换一处唯一定位的原文，并给出有内容的新版")
        replacements[name].append((start, start + len(old), new))
    results = {}
    for name, spans in replacements.items():
        content = originals[name].decode()
        boundary = len(content)
        for start, end, new in sorted(spans, reverse=True):
            if end > boundary:
                raise ValueError(f"{name} 的多处替换不能重叠")
            content = content[:start] + new + content[end:]
            boundary = start
        results[name] = content.encode()
    if results == originals:
        raise ValueError("drafted 未产生实际修改")
    return results


def compile_documents(directory: Path, candidate: Path) -> bool:
    with (directory / "xelatex.log").open("w") as log:
        for name in DOCUMENTS:
            result = subprocess.run(
                ["xelatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
                 f"-output-directory={directory}", name],
                cwd=candidate, stdout=log, stderr=subprocess.STDOUT,
            )
            if result.returncode:
                return False
    return True


def compilation_feedback(directory: Path) -> str:
    log = directory / "xelatex.log"
    lines = log.read_text(errors="replace").splitlines() if log.exists() else []
    error = next((line for line in lines if line.startswith("!")), "")
    location = next((line for line in lines if line.startswith("l.")), "")
    detail = " ".join(filter(None, (error, location)))[:300]
    return f"候选稿 XeLaTeX 编译失败，未送审。{detail} 见 {log}"


def current_pdf_pages(directory: Path, documents: dict[str, bytes],
                      accepted: bool) -> dict[str, int]:
    candidate = directory / "candidate"
    if not accepted or any((candidate / name).read_bytes() != contents
                           for name, contents in documents.items()):
        directory = directory / "current-pdf"
        directory.mkdir()
        for name, contents in documents.items():
            (directory / name).write_bytes(contents)
        if not compile_documents(directory, directory):
            raise RuntimeError(f"当前文稿编译失败，见 {directory / 'xelatex.log'}")

    counts = {}
    for name in documents:
        pdf = Path(name).with_suffix(".pdf").name
        info = subprocess.run(["pdfinfo", str(directory / pdf)], capture_output=True,
                              text=True, check=True)
        for line in info.stdout.splitlines():
            if line.startswith("Pages:"):
                counts[pdf] = int(line.split(":", 1)[1])
                break
        else:
            raise ValueError(f"无法读取 {pdf} 的页数")
    return counts


def integrate(state_file: Path, state: dict) -> None:
    pending = state["integration"]
    if pending is None:
        return
    sources = pending.get("sources")
    if sources is None:  # Pending single-lemma integration from an older run.
        sources = {pending["name"]: pending["source_sha256"]}
        approved = [pending["name"]]
    else:
        approved = pending["approved"]
        if not approved or not set(approved) <= sources.keys():
            raise ValueError("待合入目标缺少审核时的源码记录")
    for name, expected in sources.items():
        target = state["gaps"].get(name) or pending["unregistered"][name]
        if checked_location(target)["source_sha256"] != expected:
            raise ValueError(f"审核后 {name} 的 Lean 源码已变化，请检查待合入记录")
    before = pending["before_sha256"]
    after = pending["after_sha256"]
    if isinstance(after, str):  # Pending single-document integration from an older run.
        gap = state["gaps"][approved[0]]
        after = {**before, gap["document"]: after}
    candidate = Path(pending["round"]) / "candidate"
    contents = {name: (candidate / name).read_bytes() for name in DOCUMENTS}
    if {name: digest(data) for name, data in contents.items()} != after:
        raise ValueError("已复核的候选稿发生变化")
    lock_file = ROOT / "harness/file_runs/.rh_two_tex_publish.lock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Check both manuscripts before publishing either. A prior attempt may have installed one.
        changes = []
        for name in DOCUMENTS:
            current = digest((ROOT / "summaries" / name).read_bytes())
            if current not in (before[name], after[name]):
                raise ValueError(f"审核后 {name} 已变化，请检查待合入记录")
            if current != after[name]:
                changes.append(name)
        for name in changes:
            atomic_write(ROOT / "summaries" / name, contents[name])
        for target in approved:
            gap = state["gaps"][target]
            gap.pop("document", None)
            gap.update(status="closed", closed_by="review", review=pending["round"],
                       documents=[name for name in DOCUMENTS if before[name] != after[name]])
            gap.pop("retry_order", None)
        state["integration"] = None
        save(state_file, state)


def goal_record(gap: dict) -> dict:
    return {key: gap[key] for key in ("name", "source", "line", "goal")}


def review_targets(state: dict, anchor: dict, location: dict, covered: list[dict]) -> dict:
    """Resolve additional claims on a private queue, retaining existing obligations verbatim."""
    targets = {anchor["name"]: location}
    for item in covered:
        name = item["name"]
        if name in targets:
            raise ValueError(f"重复验收目标：{name}")
        gap = state["gaps"].get(name)
        if gap is None:
            if not item["goal"].strip():
                raise ValueError(f"{name} 缺少精确陈述")
            gap = dict(goal_record(item), status="open", needs=[])
            state["gaps"][name] = gap
        elif gap["status"] != "open" or (gap["source"], gap["line"]) != (
                item["source"], item["line"]):
            raise ValueError(f"{name} 并非指定位置的开放项")
        targets[name] = checked_location(gap)
    return targets


def record_verdicts(state: dict, targets: dict, verdict: dict, attempt: str,
                    problem: str) -> list[str]:
    """Stage individual verdicts. Only a dependency-closed subset can be published."""
    gaps = state["gaps"]
    results = {item["name"]: item for item in verdict["results"]}
    if len(results) != len(verdict["results"]) or results.keys() != targets.keys():
        raise ValueError("复核须对每个目标各返回一次结论，不得遗漏、重复或增加目标")
    approved = set()
    publishable = verdict["edits_approved"] and not verdict["edit_issues"]
    for name in targets:
        gap, result = gaps[name], results[name]
        if not result["reasoning"].strip():
            raise ValueError(f"{name} 缺少独立复核依据")
        feedback = [result["reasoning"], *result["issues"], *verdict["edit_issues"]]
        if not publishable:
            feedback.append("本轮共同候选稿未获合入批准，修正后须重新复核。")
        gap.update(attempt=attempt, problem=problem, feedback="\n".join(feedback))
        if result["closes"] and (result["dependencies"] or result["issues"] or result["blocked"]):
            raise ValueError(f"{name} 的关闭结论与阻碍或问题冲突")
        if result["blocked"]:
            if result["dependencies"] or result["issues"]:
                raise ValueError(f"{name} 有可处理的依赖或修改意见，不能暂停")
            gap["status"] = "blocked"
        elif result["dependencies"]:
            for index, dep in enumerate(result["dependencies"], start=1):
                if not dep.get("reason", "").strip():
                    raise ValueError(f"{name} dependencies 第 {index} 项缺少独立复核理由")
            defer(state, gap, result["dependencies"])
        elif publishable and result["closes"]:
            approved.add(name)
        else:
            schedule_retry(state, gap)

    # A parent's verdict cannot stand if a prerequisite failed, even transitively.
    while True:
        waiting = {name for name in approved if any(
            gaps[child]["status"] != "closed" and child not in approved
            for child in confirmed_dependencies(gaps[name]))}
        if not waiting:
            break
        for name in waiting:
            gaps[name]["feedback"] += "\n仍有前置义务未通过，待其关闭后重新验收。"
        approved -= waiting
    return [name for name in targets if name in approved]


def discard_unconfirmed(staged: dict, original: dict, approved: list[str]) -> dict:
    """A draft-only claim cannot create work, including orphaned prerequisites."""
    gaps = staged["gaps"]
    keep = set(original["gaps"]) | set(approved)
    todo = list(keep)
    while todo:
        for name in confirmed_dependencies(gaps[todo.pop()]):
            if name not in keep:
                keep.add(name)
                todo.append(name)
    return {name: goal_record(gaps.pop(name)) for name in gaps.keys() - keep}


def read_documents(directory: Path) -> dict[str, bytes]:
    return {name: (directory / name).read_bytes() for name in DOCUMENTS}


def snapshot(directory: Path, documents: dict[str, bytes]) -> None:
    directory.mkdir()
    for name, contents in documents.items():
        (directory / name).write_bytes(contents)


def apply_layers(originals: dict[str, bytes], layers: list[list[dict]]) -> dict[str, bytes]:
    result = originals
    for edits in layers:
        result = candidate_documents(result, {"status": "drafted", "edits": edits})
    return result


def repair_layers(gap: dict, originals: dict[str, bytes]) -> list[list[dict]]:
    """Reuse reproducible edits after a failed compile or actionable review."""
    if not gap.get("attempt") or not gap.get("retry_order"):
        return []
    previous = Path(gap["attempt"])
    try:
        if not (previous / "compile-error.txt").is_file():
            verdict = json.loads((previous / "review.json").read_text())
            issues = verdict.get("edit_issues") or verdict.get("issues")  # Older single-item review.
            if not issues and not any(r["name"] == gap["name"] and r["issues"]
                                      for r in verdict.get("results", [])):
                return []
        patches = previous / "patches.json"
        if patches.exists():
            layers = json.loads(patches.read_text())["layers"]
        else:
            layers = [json.loads((previous / "draft.json").read_text())["edits"]]
        before = read_documents(previous / "before")
        candidate = read_documents(previous / "candidate")
        if not layers or candidate == originals or apply_layers(before, layers) != candidate:
            return []
        for edit in layers[0]:
            name = DOCUMENT_BY_KIND[edit["kind"]]
            replacement = edit["new_text"].encode()
            if originals[name].count(replacement) > before[name].count(replacement):
                return []
        apply_layers(originals, layers)
        return layers
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Missing legacy logs or stale anchors are a normal reason to draft afresh.
        return []


@dataclass
class PreparedDraft:
    originals: dict[str, bytes]
    location: dict
    draft: dict
    layers: list[list[dict]]


def prompt_context(state_file: Path, state: dict, before_dir: Path) -> tuple[str, str]:
    common, criteria = workflow_instructions()
    context = (f"{common}\n工作区：{ROOT}"
               f"\n本轮开始时的两份文稿：{before_dir}。")
    manual = [item["name"] for item in state["gaps"].values() if manually_closed(item)]
    if manual:
        context += (f"\n本队列已人工关闭以下前置义务：{'、'.join(manual)}。"
                    f"若涉及上述项目，可查阅 {state_file} 中相应条目的 "
                    "manual_reason 和 audit_ref 核对原判断。人工记录仅供核对，不能充当证明依据。"
                    "不得重复登记已关闭项。若发现具体错误，说明错误及其对本轮目标的影响。")
    return context, criteria


def prepare_draft(state_file: Path, state: dict, group: list[str], directory: Path,
                  parallel: bool = False) -> PreparedDraft:
    gap = state["gaps"][group[0]]
    location = checked_location(gap)
    originals = read_documents(ROOT / "summaries")
    before_dir = directory / ("draft-before" if parallel else "before")
    snapshot(before_dir, originals)
    context, _ = prompt_context(state_file, state, before_dir)
    previous = {key: gap[key] for key in ("attempt", "feedback", "needs") if key in gap}
    options = [goal_record(state["gaps"][name]) for name in group[1:]]
    other = [name for name, item in state["gaps"].items()
             if item["status"] == "open" and name not in group]
    restriction = "并行补写时不得将这些项列入 covered。" if parallel else "如属同一问题可一并处理。"
    layers = repair_layers(gap, originals)
    base = apply_layers(originals, layers)
    if layers:
        repair = directory / "repair"
        snapshot(repair, base)
        print(f"{gap['name']} 复用上轮候选稿进行局部返修", flush=True)
        context += (f"\n局部返修：已将退回的补文移到当前稿，见 {repair}。"
                    "本轮 edits 的 old_text 必须在 repair 中定位，按上轮反馈只改必要片段。"
                    "若上轮编译失败，先修复排版错误，旧补文尚未送审，须核对全部论证和 covered。"
                    "检查旧补文是否仍适用，保留正确内容。若无法安全修复，返回 no_edits，"
                    "退回的整份补文将被丢弃，仅送审本轮原稿。")
    draft = model(directory, "draft", "rh_tex_draft.schema.json", context + f"""
本轮起点：{json.dumps(goal_record(gap), ensure_ascii=False)}
Lean 声明：{location['lean_declaration']}
作用域：{location['scope_variables']}
上一轮记录：{json.dumps(previous, ensure_ascii=False)}
推荐同组验收的相关项（按共同推导选择，允许只解决起点）：{json.dumps(options, ensure_ascii=False)}
其他开放项：{'、'.join(other)}。{restriction}
你是补写者，负责解决问题。直接依据已有缺口和上轮反馈，结合两稿、Lean 证明和相关源码，
尽可能补齐完整论证，包括相关前置引理。不需要重新审查缺口是否成立，也不决定关闭或新增缺口。
用 problem 简述本轮解决的一个数学问题。既有单文件草稿仅供核对。
沿同一构造深入前置引理，再检查哪些上游目标也能由同一段论证推出。尽量在本轮补齐整段推导，
共享思路只写一次。不要拼凑无关目标。把可以一起验收的其他引理逐项列入 covered，不重复起点。
优先纳入推荐同组的相关项，连同其未完成的前置义务一起解决。沿用原名、源码位置和原目标。
新发现且值得单独验收的关键引理也可列入 covered，给出 src/New 完整限定名、源码路径、一基声明行及
精确陈述。普通中间步骤直接在论证中解决。没有额外目标时 covered 为空。不得列入已关闭或暂停的项。
已在正文给出的推导直接复用，避免照抄 Lean 的中间步骤。每处 edits 用 reason 简述补充的关键推导
或纠正的错误及其影响。补写时返回 drafted，在 feedback 简述完成的工作。edits 中每项的 kind 按上述分工
选择。old_text 必须在指定底稿（返修时为 repair，否则为原稿）中唯一出现，各处互不重叠，new_text 给出完整替换文字，保留无关内容。
即使还有困难，也提交已经完成且可独立使用的部分，把尚未解决的步骤简记在 feedback 中。
没有可提交的修改时返回 no_edits 和空的 edits，在 feedback 指明可复用的段落或尝试卡在哪里。""")
    for index, item in enumerate(draft["edits"], start=1):
        if not item.get("reason", "").strip():
            raise ValueError(f"edits 第 {index} 项缺少 reason，请说明补写内容或纠错理由")
    problem = draft["problem"].strip()
    if not problem:
        raise ValueError("请在 problem 中说明本轮数学问题")
    if parallel and any(item["name"] in other for item in draft["covered"]):
        raise ValueError("并行补写不能覆盖其他组的开放项")
    candidate_documents(base, draft)  # Validate against exactly what the writer saw.
    layers = [*layers, draft["edits"]] if draft["edits"] else []
    save(directory / "patches.json", {"layers": layers})
    return PreparedDraft(originals, location, draft, layers)


def run_round(state_file: Path, state: dict, gap: dict, directory: Path,
              prepared: PreparedDraft | None = None) -> None:
    if prepared is None:
        group = next((g for g in plan_groups(state, set()) if g[0] == gap["name"]), [gap["name"]])
        prepared = prepare_draft(state_file, state, group, directory)
        originals = prepared.originals
    else:
        # Only the coordinator may rebase, review and publish. Never reuse a stale verdict.
        originals = read_documents(ROOT / "summaries")
        snapshot(directory / "before", originals)
        if checked_location(gap)["source_sha256"] != prepared.location["source_sha256"]:
            raise ValueError("并行补写期间起点源码已变化")
    location, draft = prepared.location, prepared.draft
    candidate = directory / "candidate"
    context, criteria = prompt_context(state_file, state, directory / "before")
    attempt = str(directory)
    problem = draft["problem"].strip()
    print(f"数学问题：{problem}", flush=True)
    # Stage all additions so that a bad later claim cannot leave a partially updated queue.
    staged = copy.deepcopy(state)
    targets = review_targets(staged, gap, location, draft["covered"])
    claims = [dict(goal_record(staged["gaps"][name]), lean_declaration=loc["lean_declaration"],
                   scope_variables=loc["scope_variables"]) for name, loc in targets.items()]
    print(f"逐项验收 {len(targets)} 项：{'、'.join(targets)}", flush=True)
    results = apply_layers(originals, prepared.layers)
    snapshot(candidate, results)
    if not compile_documents(directory, candidate):
        feedback = compilation_feedback(directory)
        (directory / "compile-error.txt").write_text(feedback, encoding="utf-8")
        print(feedback, flush=True)
        gap.update(attempt=attempt, feedback=feedback)
        save_retry(state_file, state, gap)
        return
    candidate_hashes = {name: digest(data) for name, data in results.items()}
    verdict = model(directory, "review", "rh_tex_review.schema.json", context + f"""
你是独立的只读复核者。审核 {candidate} 下的两份候选稿，并和原稿对比。不要读取补写者的答复。
由你独立决定哪些缺口可以关闭、哪些前置引理确实需要登记。无改动时同样逐项核查。
{criteria}
逐项验收清单（首项为起点）：{json.dumps(claims, ensure_ascii=False)}
核实每项和起点属于同一数学问题，驳回无关项。以 Lean 声明为准，不得用弱化后的目标验收。
对清单中每项独立给出判断。results 中每个 name 恰好出现一次，禁止用整体评价代替逐项核查。
对按上述判据可信的省略步骤，不要求补写，也不列入 issues 或 dependencies。
若目标可信、引用适用、与 Lean 一致且必要前提均已通过或同轮通过，返回 closes=true 且 issues、dependencies 均为空。
只有尚未通过且需要独立解决的必要 src/New 前置引理才列入受影响目标的 dependencies。
逐个给出完整限定名、源码路径、一基声明行与精确陈述，用 reason 说明具体障碍和影响。
同批额外目标未通过并不会自动登记为新缺口。若其确实阻碍另一目标，须列入该目标的 dependencies。
可在原处直接修补的问题列入 issues。仅当无法推进且无具体依赖或可执行修改意见时才返回
blocked=true，此时 closes=false、issues 和 dependencies 为空，在 reasoning 说明原因。其他情况 blocked=false。
另独立核查全部改动的正确性、分稿、引用及衔接。只有改动可整体安全合入时才给出
edits_approved=true 和空的 edit_issues。没有改动时也如此。部分目标仍欠证明时，若补文自身
正确且没有将未证事实当作已证结论，可以批准补文并单独驳回这些目标。若改动有错误、放错文件、
重复展开或偏离本轮数学问题，须拒绝合入，在 edit_issues 中说明原因及修正方法。""")
    approved = record_verdicts(staged, targets, verdict, attempt, problem)
    if not verdict["edits_approved"] or verdict["edit_issues"]:
        passed = sum(item["closes"] for item in verdict["results"])
        reason = next(iter(verdict["edit_issues"]), "详见 review.json")
        print(f"共同补文未获批准，单项复核通过 {passed}/{len(targets)}，均未合入。{reason}", flush=True)
    discarded = discard_unconfirmed(staged, state, approved)
    if any(digest((candidate / name).read_bytes()) != value
           for name, value in candidate_hashes.items()):
        raise ValueError("候选文本在复核期间发生变化")
    if approved:
        staged["integration"] = {
            "round": attempt, "approved": approved,
            "sources": {name: loc["source_sha256"] for name, loc in targets.items()},
            "unregistered": {name: discarded[name] for name in targets if name in discarded},
            "before_sha256": {name: digest(data) for name, data in originals.items()},
            "after_sha256": candidate_hashes,
        }
    save(state_file, staged)
    # Keep the caller's references to the scheduled gaps live after committing the batch.
    for name in targets:
        if name in state["gaps"]:
            current = state["gaps"][name]
            current.clear()
            current.update(staged["gaps"][name])
            staged["gaps"][name] = current
    state.update(staged)
    integrate(state_file, state)


def scheduled_rounds(state_file: Path, state: dict, jobs: int, limit: int):
    """Keep each group reserved until the coordinator has processed its draft."""
    pending = {}
    started = 0
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        while started < limit or pending:
            reserved = {name for group, _ in pending.values() for name in group}
            slots = min(jobs - len(pending), limit - started)
            for group in plan_groups(state, reserved)[:slots]:
                directory = Path(tempfile.mkdtemp(prefix="round-", dir=state_file.parent))
                started += 1
                print(f"本轮起点 {group[0]}，推荐同组：{'、'.join(group[1:]) or '无'}，"
                      f"记录位于 {directory}", flush=True)
                if jobs == 1:
                    yield state["gaps"][group[0]], directory, None
                else:
                    future = pool.submit(prepare_draft, state_file, copy.deepcopy(state),
                                         group, directory, True)
                    pending[future] = group, directory
            if pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                future = next(f for f in pending if f in done)
                group, directory = pending.pop(future)
                yield state["gaps"][group[0]], directory, future
            elif not ready_gap(state):
                break


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--max-rounds", type=int, default=1, help="最多处理的数学问题轮数，默认 1")
    parser.add_argument("--jobs", type=int, default=1, help="并行补写的最大组数，默认 1。复核与合入依次进行")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-blocked", action="store_true")
    args = parser.parse_args()
    if args.max_rounds < 1:
        parser.error("--max-rounds 必须为正")
    if args.jobs < 1:
        parser.error("--jobs 必须为正")
    directory = args.run_dir.resolve()
    state_file = directory / "state.json"
    if args.dry_run:
        state = json.loads(state_file.read_text()) if state_file.exists() else initial_state()
        for gap in state["gaps"].values():
            pending = [name for name in gap["needs"] if state["gaps"][name]["status"] != "closed"]
            label = "等待：" if confirmed_dependencies(gap) else "旧依赖待复核："
            note = label + ", ".join(pending) if pending else ""
            print(gap["status"], gap["name"], "人工关闭" if manually_closed(gap) else note)
        if state["integration"]:
            print("下次先恢复待合入记录")
        else:
            if args.retry_blocked:
                for gap in state["gaps"].values():
                    if gap["status"] == "blocked":
                        gap["status"] = "open"
            documents = read_documents(ROOT / "summaries")
            for i, group in enumerate(plan_groups(state, set())[:min(args.jobs, args.max_rounds)], 1):
                repair = repair_layers(state["gaps"][group[0]], documents)
                print(f"首批第 {i} 组（{'局部返修' if repair else '补写'}）：{'、'.join(group)}")
        print(closure_summary(state))
        return 0
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(state_file.read_text()) if state_file.exists() else initial_state()
        integrate(state_file, state)
        if args.retry_blocked:
            for gap in state["gaps"].values():
                if gap["status"] == "blocked":
                    gap["status"] = "open"
        save(state_file, state)
        initial = gap_statuses(state)
        previous = initial
        counted_documents = None
        pages = {}
        rounds = scheduled_rounds(state_file, state, args.jobs, args.max_rounds)
        for number, (gap, round_dir, future) in enumerate(rounds, 1):
            try:
                if future is None:
                    run_round(state_file, state, gap, round_dir)
                else:
                    run_round(state_file, state, gap, round_dir, future.result())
            except ValueError as exc:
                if state["integration"] is not None:
                    raise
                gap.update(attempt=str(round_dir), feedback=str(exc))
                save_retry(state_file, state, gap)
                print(f"{gap['name']} 的候选结果无法使用：{exc}", file=sys.stderr, flush=True)
            current = gap_statuses(state)
            print(f"第 {number} 轮{progress_summary(previous, current)}", flush=True)
            previous = current
            try:
                documents = read_documents(ROOT / "summaries")
                if documents != counted_documents:
                    accepted = any(item.get("review") == str(round_dir) for item in state["gaps"].values())
                    pages = current_pdf_pages(round_dir, documents, accepted=accepted)
                    counted_documents = documents
                page_summary = "，".join(f"{name} {count} 页" for name, count in pages.items())
                print(f"第 {number} 轮 PDF 页数：{page_summary}", flush=True)
            except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
                print(f"第 {number} 轮 PDF 页数暂不可用：{exc}", file=sys.stderr, flush=True)
        print(f"本次运行{progress_summary(initial, previous, names=False)}")
        print(closure_summary(state))
    return 0 if all(gap["status"] == "closed" for gap in state["gaps"].values()) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
