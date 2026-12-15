# Trust and release boundaries

Repair Loop is a single-operator local controller. The owner must protect the interpreter, package files, grader, grant, task fixtures, bank and journal. Use a private directory, an unprivileged operating-system user and the minimum data required for the test. A malicious host, untrusted Python extensions and mutually distrustful tenants are outside this design.

## What can change

- The planner can rank single-field replacements from the host's finite catalog. It has no operation for editing a grader, reading another workspace, running an arbitrary command or publishing a release. An in-process Python provider is trusted host code. Send only the bounded envelope to an external provider.
- Each local application trial starts a fresh isolated-mode interpreter, uses a temporary working directory, an empty inherited environment and a 30-second timeout. The child sees a request, a configuration and sometimes the original ranking. The parent computes grades. This is process hygiene for a fixed worker, with no general-purpose sandbox for hostile code.
- The benchmark uses in-process trusted functions for timing. Its evidence does not confer authority on the service. Test interruption recovery is per completed benchmark trial or per completed controller slot.
- The operator edits the grant file outside the service. Changes invalidate prior approval. Promotion also requires a matching experiment, current head, permitted edit, independent checks and rollback capability. A replay can only update the local SQLite pointer. Neither staging nor production is a deployment target.
- Source observations are separate, operator-labeled records. They have no deployment authority. Replays of staging or production observations always remain replay evidence.

## What can leave the workspace

The core is offline. Ordinary traces omit bodies and answers. Digests are deterministic, so they can still reveal information about low-entropy values. Do not put credentials into identifiers, requests, notes or grants. The examples use only synthetic records. Keep private customer content out of reports, public issues and Git.

The CLI sends a minimized span only when the operator explicitly invokes the Langfuse push command. Keep keys in process-managed secrets. Destination identity and observation digest are checked on readback. A pending write is never treated as success or blindly redelivered. Manual release commands affect only the local pointer. Rolling back does not undo any historical external observation.

## Recovery

Stop writers before backing up the entire workspace. Preserve the journal, grant, any attached prior, fixtures, release hash and exact package version. Hashes detect drift and corruption. They provide no authenticity against an owner able to rewrite the journal. If an action returns an uncertain result, read the current history or outbox before deciding what to do. Do not grant write access to a public-facing reverse proxy.

For a potentially sensitive report, use GitHub's private vulnerability reporting feature when available. Otherwise contact the repository owner through their GitHub profile. Do not publish private trace data, keys or operational details in public issues.
