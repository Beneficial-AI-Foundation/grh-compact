"""Conservative, machine-readable inventory of facts used by a LaTeX sketch."""

from __future__ import annotations

import re


SECTION = re.compile(r"\\section\*?\{Allowed facts\}")
NEXT_SECTION = re.compile(r"\\section\*?\{")
ITEM = re.compile(
    r"\\item(?:\[(theorem|definition|axiom|background):\s*([^]]+)\]"
    r"|[ \t]+\\textbf\{(theorem|definition|axiom|background):\}[ \t]*"
    r"(\\texttt\{\\detokenize\{[^{}]+\}\}))")
LEAN_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*")


def inventory(sketch: str, target: str) -> list[dict]:
    """Every fact is explicit; unparseable prose stays an unresolved obligation."""
    section = SECTION.search(sketch)
    if section is None:
        raise ValueError("missing Allowed facts section")
    tail = sketch[section.end():]
    end = NEXT_SECTION.search(tail)
    if end:
        tail = tail[:end.start()]
    tail = tail.split(r"\end{document}", 1)[0].strip()
    # Ignore only list delimiters and whitespace outside labeled entries.
    entries = list(ITEM.finditer(tail))
    prefix = tail[:entries[0].start()] if entries else tail
    prefix = re.sub(r"\\(?:begin|end)\{(?:itemize|enumerate)\}", "", prefix).strip()
    result: list[dict] = []
    if prefix:
        result.append({"kind": "unresolved", "claim": prefix, "audit_status": "pending"})
    for i, match in enumerate(entries):
        raw = tail[match.end():entries[i + 1].start() if i + 1 < len(entries) else None]
        claim = re.sub(r"\\(?:begin|end)\{(?:itemize|enumerate)\}", "", raw).strip()
        claim = re.sub(r"^\\par\s*", "", claim)
        kind, name = ((match.group(1), match.group(2)) if match.group(1)
                      else (match.group(3), match.group(4)))
        if kind != "theorem":
            raise ValueError(f"{kind} Allowed facts are unsupported; prove claims as numbered gaps")
        name = name.strip()
        wrapped = re.fullmatch(r"\\texttt\{\\detokenize\{([^{}]+)\}\}", name)
        if wrapped:
            name = wrapped.group(1)
        if (not claim or "\\item" in claim
                or (kind == "background" and name != "basic")
                or (kind != "background" and not LEAN_NAME.fullmatch(name))):
            result.append({"kind": "unresolved", "claim": match.group() + claim,
                           "audit_status": "pending"})
        elif kind == "theorem" and name == target:
            raise ValueError("target theorem cannot be its own Allowed fact")
        else:
            result.append({"kind": kind, "lean_name": name if kind != "background" else None,
                           "claim": claim, "audit_status": "pending" if kind != "background" else "trusted_background"})
    return result
