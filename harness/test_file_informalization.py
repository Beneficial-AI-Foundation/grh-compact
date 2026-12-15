import json

from harness import file_informalization as workflow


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
    argv = [str(source), "--run-dir", str(tmp_path)]
    assert workflow.main([*argv, "--draft-only"]) == 0
    assert history == ["draft_001"]
    assert workflow.main(argv) == 0
    assert history.count("draft_001") == 1
    for line in consumers | {definition}:
        assert f"review_L{line}_002" in history
    state = json.loads((tmp_path / "run.json").read_text())
    assert len(state["reviews"]) == len(entries)
    assert all(record["verdict"]["closes"] for record in state["reviews"].values())
    report = (tmp_path / "informal.md").read_text()
    assert f"ShortAndEnough.lean#L{definition}" in report
    assert "Correct definition." in report
    previous = list(history)
    assert workflow.main(argv) == 0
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
