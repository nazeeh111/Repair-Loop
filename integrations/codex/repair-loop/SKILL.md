---
name: repair-loop
description: Propose a ranked set of bounded changes for a Repair Loop incident and inspect the verified diff.
---

Ask the controller for `repair-loop codex SUITE TRACE`. Work from its envelope. For an external model the operator can supply only the resulting text.

Return exactly one JSON object with the supplied `binding` and a nonempty `order` array of distinct zero-based indices from `actions`. Put the strongest plausible edit first and an alternative on a different field second. Never request private request bodies or test answers. You cannot edit the suite, grant, runner or verifier.

The operator can run `repair-loop check SUITE TRACE --reply REPLY` to replay the suggestions. Read the resulting comparison, diff, checks and verdict. A `keep` decision means the previous release remains active. A ranking is advisory. It gives no permission to promote or to change a service.
