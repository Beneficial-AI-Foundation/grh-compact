import json
from subprocess import CompletedProcess

import pytest

from harness import file_informalization as workflow


@pytest.mark.parametrize(("events", "succeeds"), [
    ([{"type": "error", "message": "Reconnecting... 1/5 (Selected model is at capacity.)"},
      {"type": "turn.completed"}], True),
    ([{"type": "error", "message": "Reconnecting... 5/5 (stream disconnected)"}], False),
    ([{"type": "error", "message": "request failed"}, {"type": "turn.completed"}], False),
    ([{"type": "turn.failed"}, {"type": "turn.completed"}], False),
])
def test_model_call_accepts_recovered_reconnect(tmp_path, monkeypatch, events, succeeds):
    directory = tmp_path / "call"

    def fake_generate(prompt, round_dir, model, **kwargs):
        (round_dir / "generator_events.jsonl").write_text(
            "\n".join(json.dumps(event) for event in events)
        )
        return '{"overview": "Draft"}'

    monkeypatch.setattr(workflow, "codex_generate", fake_generate)
    if succeeds:
        assert workflow.call_model("Draft", directory, "model", "schema", "medium") == {
            "overview": "Draft"
        }
    else:
        with pytest.raises(RuntimeError, match="did not finish cleanly"):
            workflow.call_model("Draft", directory, "model", "schema", "medium")


def test_inventory_preserves_lines_and_skips_comments_and_anonymous_instances():
    source = """namespace N
/- /- nested comment -/
theorem bogus : True := trivial
-/
@[simp] private theorem a (x : Nat := 1) : x = x := rfl
noncomputable def amount := 3
instance : Inhabited Unit := ⟨()⟩
instance named : Inhabited Unit := ⟨()⟩
theorem _root_.b : True := trivial
end N
"""
    index = workflow.declarations(source)
    assert [(line, row["name"]) for line, row in index.items()] == [
        (5, "N.a"), (6, "N.amount"), (8, "N.named"), (9, "b"),
    ]
    assert workflow.written_header(source, 5).endswith("(x : Nat := 1) : x = x")


def test_file_draft_repair_rechecks_consumers_and_resumes(tmp_path, monkeypatch):
    source = workflow.ROOT / "src/New/Endgame/ShortAndEnough.lean"
    relative = source.relative_to(workflow.ROOT).as_posix()
    inventory = {line: {**item, "source": relative} for line, item in
                 workflow.declarations(source.read_text()).items()}
    lines = {item["name"]: line for line, item in inventory.items()}
    definition = lines["Data.remainder"]
    consumers = {lines["Data.heightPerRow_le"], lines["Data.remainder_eq"]}
    trigger = max(consumers)
    reference = {"name": "Data.remainder", "source": relative, "line": definition}
    entries = []
    for line, item in inventory.items():
        steps = [{"text": "A proof step.", "references": [reference] if line in consumers else []}]
        entries.append({"line": line, "name": item["name"], "statement": "An explanation.",
                        "references": [], "steps": steps if item["kind"] == "lemma" else []})
    history = []

    def fake_model(prompt, directory, model, schema, effort):
        directory.mkdir()
        history.append(directory.name)
        if directory.name.startswith("draft_"):
            assert source.read_text() in prompt
            return {"overview": "Overview.", "entries": entries}
        if directory.name.startswith("repair_"):
            assert directory.name == f"repair_L{trigger}_001"
            entry = next(item for item in entries if item["line"] == definition)
            return {"overview": "", "entries": [{**entry, "statement": "Correct definition."}]}
        line = int(directory.name.split("_")[1][1:])
        issue = {"kind": "definition", "line": definition, "step": 1,
                 "problem": "The finite sum must include the main term.",
                 "repair": "State the subtracted term."}
        issues = [issue] if directory.name == f"review_L{trigger}_001" else []
        return {"line": line, "name": inventory[line]["name"], "closes": not issues,
                "issues": issues, "summary": "Review result."}

    monkeypatch.setattr(workflow, "call_model", fake_model)
    monkeypatch.setattr(workflow.shutil, "which", lambda name: name)
    reports = []

    def fake_pandoc(command, **kwargs):
        assert command[0] == "pandoc"
        assert kwargs["cwd"] == tmp_path
        reports.append(kwargs["input"])
        return CompletedProcess(command, 0, stdout=r"\begin{document}Report\end{document}", stderr="")

    monkeypatch.setattr(workflow.subprocess, "run", fake_pandoc)
    argv = [str(source), "--run-dir", str(tmp_path)]
    assert workflow.main([*argv, "--draft-only"]) == 0
    assert (tmp_path / "informal.tex").is_file()
    assert history == ["draft_001"]
    assert workflow.main(argv) == 0
    assert history.count("draft_001") == 1
    for line in consumers | {definition}:
        assert f"review_L{line}_002" in history
    state = json.loads((tmp_path / "run.json").read_text())
    assert len(state["reviews"]) == len(entries)
    assert all(record["verdict"]["closes"] for record in state["reviews"].values())
    assert not (tmp_path / "informal.md").exists()
    report = reports[-1]
    assert f"ShortAndEnough.lean#L{definition}" in report
    assert "Correct definition." in report
    previous = list(history)
    assert workflow.main(argv) == 0
    assert history == previous
    report_state = (tmp_path / "run.json").read_bytes()
    (tmp_path / "informal.tex").unlink()
    assert workflow.main([*argv, "--export-only"]) == 0
    assert not (tmp_path / "informal.md").exists()
    assert (tmp_path / "informal.tex").read_text() == r"\begin{document}Report\end{document}"
    assert (tmp_path / "run.json").read_bytes() == report_state
    assert history == previous


def test_reference_gate_rejects_circular_or_wrong_names():
    relative = "src/New/Endgame/ShortAndEnough.lean"
    path = workflow.ROOT / relative
    inventory = workflow.declarations(path.read_text())
    line, item = next((line, item) for line, item in inventory.items()
                      if item["name"] == "Data.remainder_eq")
    target = {**item, "source": relative}
    circular = {"name": item["name"], "source": relative, "line": line}
    wrong_name = {**circular, "name": "Data.remainder"}
    refs, issues = workflow.checked_references({"references": [circular, wrong_name], "steps": []},
                                              target, {})
    assert not refs
    assert len(issues) == 2
    assert all(issue["kind"] == "reference" for issue in issues)


def test_draft_only_repairs_inventory_mismatch_and_can_resume(tmp_path, monkeypatch):
    source = workflow.ROOT / "src/Lib/Adelic/Adeles/AdelicModulus.lean"
    entries = [
        {**item, "statement": "An explanation.", "references": [],
         "steps": [{"text": "A proof step.", "references": []}]}
        for item in workflow.declarations(source.read_text()).values()
    ]
    extra = {**entries[0], "line": 30, "name": "IsStarStable instance for Ô"}
    valid = {"overview": "Overview.", "entries": entries}
    invalid = {**valid, "entries": [*entries, extra]}
    history = []

    def fake_model(prompt, directory, model, schema, effort):
        directory.mkdir()
        history.append(directory.name)
        if directory.name.startswith("draft_repair_"):
            assert "Unexpected or duplicate draft declaration: 30 IsStarStable instance for Ô" in prompt
            assert workflow.json_text(invalid) in prompt
        return valid if directory.name == "draft_repair_002" else invalid

    monkeypatch.setattr(workflow, "call_model", fake_model)
    monkeypatch.setattr(workflow.shutil, "which", lambda name: name)
    monkeypatch.setattr(workflow.subprocess, "run", lambda command, **kwargs:
                        CompletedProcess(command, 0, stdout="LaTeX report", stderr=""))
    argv = [str(source), "--run-dir", str(tmp_path), "--draft-only"]
    assert workflow.main(argv) == 2
    assert history == ["draft_001", "draft_repair_001"]
    assert not (tmp_path / "run.json").exists()
    assert not (tmp_path / "informal.tex").exists()
    assert workflow.main(argv) == 0
    assert history == ["draft_001", "draft_repair_001", "draft_002", "draft_repair_002"]
    state = json.loads((tmp_path / "run.json").read_text())
    assert all(entry["line"] != 30 for entry in state["entries"])
    assert (tmp_path / "informal.tex").read_text() == "LaTeX report"
