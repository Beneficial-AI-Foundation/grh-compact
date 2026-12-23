"""Close individually reviewed proof gaps in the two RH manuscripts."""

import argparse
import fcntl
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .fact_audit import verify_location
except ImportError:
    from fact_audit import verify_location


ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = ("RH.core-proof.zh.tex", "RH.main-innovation.zh.tex")
DEFAULT_RUN = ROOT / "harness/file_runs/rh_two_tex_review"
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
RULES = """本轮只处理给定的引理。目标是让读者仅凭两份中文稿、Mathlib 与 src/Lib
中的已证背景复核这个步骤。可以使用两份稿内已给出推导的前提。对尚未写明的
src/New 前置结果，报告其精确数学陈述及源码位置，供下一轮处理。只引用一个
src/New 定理、列预计的界或验证尺度均不能证明本轮引理。核对变量、量词、归一化、
常数及上下游使用的是同一对象。不修改 Lean 文件或现场的 TeX 文件。"""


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
                                goal=goal, document=DOCUMENTS[1], needs=[], status="open")
                     for name, module, line, goal in SEEDS}, "integration": None}


def ready_gap(state: dict) -> dict | None:
    gaps = state["gaps"]

    def ready(gap: dict) -> dict | None:
        if gap["status"] != "open":
            return None
        outstanding = [gaps[name] for name in gap["needs"] if gaps[name]["status"] != "closed"]
        if not outstanding:
            return gap
        return next((child for dep in outstanding if (child := ready(dep)) is not None), None)

    return next((target for gap in gaps.values() if (target := ready(gap)) is not None), None)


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
                frontier.extend(gaps.get(node, {}).get("needs", []))
        if gaps.get(name, {}).get("status") == "closed":
            raise ValueError(f"{name} 已关闭。请指出稿中仍缺的具体声明或应用条件。")
        if name not in names:
            names.append(name)
    for item in dependencies:
        gaps.setdefault(item["name"], dict(item, document=gap["document"], needs=[], status="open"))
    gap["needs"] = list(dict.fromkeys([*gap["needs"], *names]))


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


def candidate_text(before: str, answer: dict) -> str:
    status, old, new = (answer[key] for key in ("status", "old_text", "new_text"))
    if status == "already_present" and not old and not new:
        return before
    if status != "drafted" or not old or before.count(old) != 1 or not new.strip() or new == old:
        raise ValueError("补写须替换一处唯一定位的原文，并给出有内容的新版")
    return before.replace(old, new, 1)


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


def integrate(state_file: Path, state: dict) -> None:
    pending = state["integration"]
    if pending is None:
        return
    gap = state["gaps"][pending["name"]]
    location = checked_location(gap)
    if location["source_sha256"] != pending["source_sha256"]:
        raise ValueError("审核后 Lean 源码已变化，请检查待合入记录")
    document = gap["document"]
    destination = ROOT / "summaries" / document
    after = (Path(pending["round"]) / "candidate" / document).read_bytes()
    if digest(after) != pending["after_sha256"]:
        raise ValueError("已复核的候选稿发生变化")
    lock_file = ROOT / "harness/file_runs/.rh_two_tex_publish.lock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name, expected in pending["before_sha256"].items():
            current = digest((ROOT / "summaries" / name).read_bytes())
            if current != expected and not (name == document and current == pending["after_sha256"]):
                raise ValueError(f"审核后 {name} 已变化，请检查待合入记录")
        if destination.read_bytes() != after:
            atomic_write(destination, after)
        gap.update(status="closed", review=pending["round"])
        state["integration"] = None
        save(state_file, state)


def run_round(state_file: Path, state: dict, gap: dict, directory: Path) -> None:
    location = checked_location(gap)
    before_dir, candidate = directory / "before", directory / "candidate"
    before_dir.mkdir()
    candidate.mkdir()
    originals = {name: (ROOT / "summaries" / name).read_bytes() for name in DOCUMENTS}
    for name, contents in originals.items():
        (before_dir / name).write_bytes(contents)
    goal = {key: gap[key] for key in ("name", "source", "line", "goal", "document")}
    context = (f"{RULES}\n工作区：{ROOT}\n本轮目标：{json.dumps(goal, ensure_ascii=False)}"
               f"\nLean 声明：{location['lean_declaration']}\n作用域：{location['scope_variables']}"
               f"\n本轮开始时的两份文稿：{before_dir}。")
    previous = {key: gap[key] for key in ("attempt", "feedback", "needs") if key in gap}
    draft = model(directory, "draft", "rh_tex_draft.schema.json",
                  context + f"\n上一轮记录：{json.dumps(previous, ensure_ascii=False)}\n" + """
你是补写者，可以读目标的 Lean 证明、相关源码和既有单文件草稿。草稿仅供核对。
在目标文稿里选取唯一出现的原文片段，给出一段完整的替换文字，保留无关内容。
如果已有完整推导，返回 already_present。如果卡在尚未写入的具体前置引理，
返回 blocked 及 dependencies，每项给出完整限定名、相对于仓库的源码路径、
一基声明行和待证的精确数学陈述。无法定位时，在 feedback 说明精确阻塞。
old_text 和 new_text 在没有修改时均为空。""")
    attempt = str(directory)
    if draft["status"] == "blocked":
        defer(state, gap, draft["dependencies"])
        gap.update(status="open" if draft["dependencies"] else "blocked",
                   attempt=attempt, feedback=draft["feedback"])
        save(state_file, state)
        return
    if draft["dependencies"]:
        raise ValueError("候选稿仍把未证明的引理列为依赖")
    document = gap["document"]
    for name, contents in originals.items():
        result = candidate_text(contents.decode(), draft).encode() if name == document else contents
        (candidate / name).write_bytes(result)
    if not compile_documents(directory, candidate):
        gap.update(attempt=attempt, feedback=f"候选稿 XeLaTeX 编译失败，见 {directory / 'xelatex.log'}")
        save(state_file, state)
        return
    candidate_hashes = {name: digest((candidate / name).read_bytes()) for name in DOCUMENTS}
    verdict = model(directory, "review", "rh_tex_review.schema.json", context + f"""
你是独立的只读复核者。审核 {candidate} 下的两份候选稿，并和原稿对比。
仅核对本轮引理及其上下游衔接。只借助文稿和允许的背景结果重建推导。
Lean 原声明及定义可用于核对陈述和适用条件。不要读取目标 Lean 证明、
补写者的输出或单文件草稿来补出正文中缺失的推导。
只有精确结论已在候选稿中完整证明，才返回 closes=true 且 issues、dependencies 均为空。
若卡在可定位的具体 src/New 前置引理，报告其完整限定名、源码路径、声明行与精确陈述。
在 reasoning 给出具体的推导依据或驳回原因。""")
    gap.update(attempt=attempt, feedback="\n".join([verdict["reasoning"], *verdict["issues"]]))
    if not verdict["closes"] or verdict["issues"] or verdict["dependencies"]:
        defer(state, gap, verdict["dependencies"])
        save(state_file, state)
        return
    if not verdict["reasoning"].strip():
        raise ValueError("独立复核没有给出通过依据")
    if any(digest((candidate / name).read_bytes()) != value
           for name, value in candidate_hashes.items()):
        raise ValueError("候选文本在复核期间发生变化")
    state["integration"] = {
        "name": gap["name"], "round": attempt, "source_sha256": location["source_sha256"],
        "before_sha256": {name: digest(data) for name, data in originals.items()},
        "after_sha256": candidate_hashes[document],
    }
    save(state_file, state)
    integrate(state_file, state)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--max-rounds", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-blocked", action="store_true")
    args = parser.parse_args()
    if args.max_rounds < 1:
        parser.error("--max-rounds 必须为正")
    directory = args.run_dir.resolve()
    state_file = directory / "state.json"
    if args.dry_run:
        state = json.loads(state_file.read_text()) if state_file.exists() else initial_state()
        for gap in state["gaps"].values():
            print(gap["status"], gap["name"], "等待：" + ", ".join(
                name for name in gap["needs"] if state["gaps"][name]["status"] != "closed"))
        if state["integration"]:
            print("下次先恢复待合入记录")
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
        for _ in range(args.max_rounds):
            gap = ready_gap(state)
            if gap is None:
                break
            round_dir = Path(tempfile.mkdtemp(prefix="round-", dir=directory))
            print(f"处理 {gap['name']}，记录位于 {round_dir}", flush=True)
            try:
                run_round(state_file, state, gap, round_dir)
            except ValueError as exc:
                if state["integration"] is not None:
                    raise
                gap.update(attempt=str(round_dir), feedback=str(exc))
                save(state_file, state)
                print(f"{gap['name']} 的候选结果无法使用：{exc}", file=sys.stderr, flush=True)
        closed = sum(gap["status"] == "closed" for gap in state["gaps"].values())
        total = len(state["gaps"])
        print(f"已关闭 {closed}/{total} 个已登记缺口。整篇证明仍须独立验收。")
    return 0 if closed == total else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
