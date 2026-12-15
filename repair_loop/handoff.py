"""Optional text interfaces. Recipients suggest edits and never receive release rights."""

from __future__ import annotations

from .core import canonical


def codex(envelope):
    return "\n".join(
        [
            "Rank candidate edits for this lookup failure. Use only the supplied features.",
            "Give the most plausible edit first. Include a competing field when available.",
            "Return a JSON object containing the binding unchanged and an order array of distinct zero-based action indices.",
            "No other fields, text, file operations or tool calls are needed.",
            canonical(envelope),
        ]
    )


def xfactor(report):
    """Markdown ready for X Factor's --context-file option."""
    tests = report["diagnosis"]["tests"]
    lines = [
        "# Controlled replay",
        "",
        f"Experiment `{report['id']}`",
        "",
        f"Input and evaluator binding `{report['run']}`",
        "",
        (
            "Investigate which alternative explanation remains compatible with these observations. "
            "Treat each contrast as local to the replay. No action is authorized by this note."
        ),
        "",
        "| Intervention | Incident |",
        "|---|---|",
    ]
    for row in tests:
        lines.append(
            "| `"
            + canonical(row["patch"])
            + "` | "
            + ("recovered" if row["pass"] else "failed")
            + " |"
        )
    lines.extend(["", f"Decision **{report['verdict']}** in replay.", ""])
    for group, check in report["checks"].items():
        lines.append(f"- {group} passed {check['after']['passed']} of {check['after']['n']}")
    lines.extend(
        [
            "",
            "Recheck the source experiment if the underlying inputs or objective change.",
            "Treat this export as a research lead. The local controller owns verification and release.",
            "",
        ]
    )
    return "\n".join(lines)
