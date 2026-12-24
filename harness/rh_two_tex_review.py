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
RULES = """本轮只处理给定的引理。核对文稿所用背景结论是否适用，以及命题、假设、
归一化、常数和下游用法是否与 Lean 一致。判断文稿给出的论证路线能否让人依据两份中文稿
和 Mathlib、src/Lib 的已证背景有把握地重建推导。允许省略可据此重建的中间推导，
包括辅助引理和较长的计算。只有实际存在引用错误、与 Lean 不一致或无法据此重建的障碍
才需要修补。仅当具体的 src/New 前置引理确实造成这种障碍时才登记依赖，并说明为何
现有文稿及允许的背景无法补足它。旧审核记录中的前置义务须按本轮标准重新判断。
不修改 Lean 文件或现场的 TeX 文件。"""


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


def confirmed_dependencies(gap: dict) -> list[str]:
    return gap["needs"] if gap.get("needs_confirmed_for_reconstruction") else []


def ready_gap(state: dict) -> dict | None:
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
    return min(candidates, key=lambda gap: gap.get("retry_order", 0), default=None)


def save_retry(state_file: Path, state: dict, gap: dict) -> None:
    gap["retry_order"] = 1 + max(item.get("retry_order", 0) for item in state["gaps"].values())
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
        gaps.setdefault(item["name"], dict(item, document=gap["document"], needs=[], status="open"))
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
        gap.pop("retry_order", None)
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
如果现有正文已满足审核标准，返回 already_present，包括省略细节但能够重建的情形。
如需修正实际问题，选取唯一出现的原文片段，给出足以解决问题的替换文字，保留无关内容。
如果具体前置引理确实阻碍重建且无法在本轮解决，返回 blocked 及 dependencies，
每项给出完整限定名、相对于仓库的源码路径、一基声明行和精确陈述。在 feedback 说明
它为何构成障碍，以及具体影响哪一步。无法定位时，仍在 feedback 说明精确阻塞。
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
        save_retry(state_file, state, gap)
        return
    candidate_hashes = {name: digest((candidate / name).read_bytes()) for name in DOCUMENTS}
    verdict = model(directory, "review", "rh_tex_review.schema.json", context + f"""
你是独立的只读复核者。审核 {candidate} 下的两份候选稿，并和原稿对比。
先根据候选稿和允许的背景结果重建本轮引理的论证路线，指出省略的推导如何接上。
再对照 Lean 的声明、定义和相关证明，核实候选稿的陈述、引用和上下游衔接。
记录哪些推导可以从文稿及背景重建，哪些只在核对 Lean 后才得到。
若引用适用、与 Lean 一致、论证路线可重建，返回 closes=true 且 issues、dependencies 均为空。
无需逐行复述证明，也无需因文稿省略可重建的推导而提出补写。
若报告依赖，在 reasoning 中指出遇到的具体障碍、不能从文稿及背景补出的事实、
以及受影响的下游步骤。dependencies 中给出完整限定名、源码路径、声明行与精确陈述。""")
    gap.update(attempt=attempt, feedback="\n".join([verdict["reasoning"], *verdict["issues"]]))
    if not verdict["closes"] or verdict["issues"] or verdict["dependencies"]:
        if verdict["dependencies"]:
            defer(state, gap, verdict["dependencies"])
            save(state_file, state)
        else:
            save_retry(state_file, state, gap)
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
            pending = [name for name in gap["needs"] if state["gaps"][name]["status"] != "closed"]
            label = "等待：" if confirmed_dependencies(gap) else "旧依赖待复核："
            print(gap["status"], gap["name"], label + ", ".join(pending) if pending else "")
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
        counted_documents = None
        pages = {}
        for number in range(1, args.max_rounds + 1):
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
                save_retry(state_file, state, gap)
                print(f"{gap['name']} 的候选结果无法使用：{exc}", file=sys.stderr, flush=True)
            try:
                documents = {name: (ROOT / "summaries" / name).read_bytes()
                             for name in DOCUMENTS}
                if documents != counted_documents:
                    pages = current_pdf_pages(round_dir, documents,
                                              accepted=gap.get("review") == str(round_dir))
                    counted_documents = documents
                page_summary = "，".join(f"{name} {count} 页" for name, count in pages.items())
                print(f"第 {number} 轮 PDF 页数：{page_summary}", flush=True)
            except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
                print(f"第 {number} 轮 PDF 页数暂不可用：{exc}", file=sys.stderr, flush=True)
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
