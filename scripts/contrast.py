"""Draw the introductory comparison from the public fixtures and replay receipts."""

import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repair_loop.application import DEFAULT, execute
from repair_loop.core import require
from repair_loop.demo import KINDS, fixtures


def render():
    archived = json.loads((ROOT / "evidence/rehearsals.json").read_text())
    content = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 264" role="img" aria-labelledby="title description">
  <title id="title">Two controlled replays of a missing departure</title>
  <desc id="description">Both boards initially return no record. Reading an extra result restores Board A. Decoding the tool key restores Board B.</desc>
  <rect x="1" y="1" width="1038" height="262" rx="18" fill="#f3f7f8" stroke="#dce5e9"/>
  <g fill="none" stroke="#96b3bd" stroke-width="2">
    <path d="M216 148h18c30 0 12-49 43-49h9M234 148c30 0 12 49 43 49h9"/>
    <circle cx="216" cy="148" r="4" fill="#f3f7f8"/><circle cx="286" cy="99" r="4" fill="#f3f7f8"/><circle cx="286" cy="197" r="4" fill="#f3f7f8"/>
    <path stroke="#d8e3e7" stroke-width="1" d="M32 56H1008M308 148h700"/>
  </g>
  <g font-family="Arial, Helvetica, sans-serif" font-size="17" fill="#455d67">
    <text x="32" y="36">Original lookup</text><text x="308" y="36">Change under test</text>
    <text x="714" y="36" text-anchor="middle">Board A</text><text x="919" y="36" text-anchor="middle">Board B</text>
    <text x="32" y="138" fill="#162e37" font-size="23" font-weight="bold">North Pier ferry</text>
    <text x="32" y="169">No record</text>"""
    ]
    for j, (action, label, change) in enumerate(
        [
            ({"retrieval.depth": 2}, "Read one more result", "retrieval.depth = 2"),
            ({"code.argument": "unquote(key)"}, "Decode the tool key", "NP%2F12 → NP/12"),
        ]
    ):
        y = 99 + 98 * j
        content.append(
            f'    <text x="308" y="{y - 5}" fill="#162e37" font-size="21" font-weight="bold">{label}</text>'
        )
        content.append(
            f'    <text x="308" y="{y + 23}" font-family="Menlo, monospace" font-size="17">{escape(change)}</text>'
        )
        for i, kind in enumerate(KINDS):
            suite, _, _ = fixtures(kind)
            sample = suite["incident"][0]
            output = execute(sample["input"], DEFAULT | action)["output"]
            correct = output == sample["expected"]
            require(execute(sample["input"], DEFAULT)["output"] is None)
            rows = [r for r in archived if r["scenario"] == kind]
            require(len(rows) == 3 and all(r["probe"][next(iter(action))] is correct for r in rows))
            x = 714 + i * 205
            if correct:
                content.append(
                    f'    <rect x="{x - 80}" y="{y - 27}" width="160" height="54" rx="8" fill="#d9eeec"/>'
                )
                content.append(
                    f'    <path d="M{x - 48} {y}l6 6 12-14" stroke="#076459" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
                )
                content.append(
                    f'    <text x="{x + 12}" y="{y + 8}" text-anchor="middle" fill="#075d55" font-size="23" font-weight="bold">{escape(output)}</text>'
                )
            else:
                require(output is None)
                content.append(
                    f'    <text x="{x}" y="{y + 7}" text-anchor="middle" font-size="19">No record</text>'
                )
    return "\n".join([*content, "  </g>", "</svg>", ""])


if __name__ == "__main__":
    (ROOT / "docs/contrast.svg").write_text(render())
