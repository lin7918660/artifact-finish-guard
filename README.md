# Artifact Finish Guard

A small local Python guard that distinguishes a task's activity from actual changes
to its expected output. A process that repeatedly prints “working”, revisits
the same milestone or returns success without producing a fresh required artifact
must not be treated as completed.

**Initial release (0.1.0).** A lightweight local guard for a single explicit task. No external adoption or production integration is claimed.

## Quick start

Python 3.9+, no runtime third-party dependencies. From a cloned or downloaded repository:

```sh
export PYTHONPATH="$PWD/src"
python3 -m artifact_finish_guard --help
python3 -m unittest discover -s tests -v
```

Or install locally in a virtual environment (the package build uses setuptools/wheel):

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
artifact-finish-guard --help
```

## Monitor a task you explicitly launch

Select a **dedicated task output directory**, with a small expected output or
manifest. The task command runs directly without a shell. The guard does not
change any environment or credentials. The subprocess inherits your normal
permissions; use only commands you trust.

```sh
export PYTHONPATH="$PWD/src"
tmp=$(mktemp -d)
python3 -m artifact_finish_guard run --root "$tmp" --artifact report.txt \
  --stall 5 --deadline 20 --poll 0.2 -- \
  python3 -c "from pathlib import Path; Path('report.txt').write_text('synthetic evidence')"
```

Example output:

```json
{"progressed": false, "reason": "worker_ok_and_fresh_artifacts", "status": "SUCCEEDED"}
```

The monitor captures SHA-256 content digests of explicitly selected regular
files, compares them with a pre-task baseline, and polls until the command
exits or a limit is reached. A changed mtime, touching an unchanged file,
printing repeated status messages, or switching between already observed
content digests does not count as new progress. Empty files are not evidence.
The task must exit with code 0 and every selected artifact must have fresh,
non-empty content. The hard deadline is independent of progress. At stall or
deadline, the guard attempts to stop only its direct child; the JSON reports
whether it stopped.

| Exit | Meaning |
|---|---|
| 0 | Direct child succeeded, all required artifacts fresh |
| 2 | Worker failed or required output was missing/stale/unverifiable |
| 3 | No new evidence within stall limit |
| 4 | Hard deadline |
| 5 | Invalid input or launch error |
| 130 | User interrupted |

Child stdout/stderr remain visible on stderr; the guard's final JSON is on
stdout. To use long-running tasks, choose a conservative stall limit and an
output manifest that the trusted worker updates with meaningful content.
Nothing is automatically uploaded.

## Integrate a trusted checkpoint adapter

```python
from pathlib import Path
from artifact_finish_guard import Guard, snapshot

root = Path("output")
names = ["result.json"]
guard = Guard(stall_seconds=120, deadline_seconds=600,
              artifacts=names, baseline=snapshot(root, names),
              stages=["planned", "executed", "verified"])

# Called by your existing supervisor, not an untrusted model:
decision = guard.observe(stage="planned", snapshot=snapshot(root, names))
# Later, at the actual result boundary:
# result = guard.finish(process_ok=True, snapshot=snapshot(root, names))
```

The monotonic stage list and numeric revision high-water mark are optional
trusted signals. Do not map a model's “done” text to a stage or revision.
The adapter remains responsible for enforcing the decision and verifying
semantic output quality.

## Scope and limitations

- A guard checks **fresh artifact evidence and task lifetime**, not semantic
  correctness, business success, security, or authorization. Validate tests and
  domain conditions independently. New but meaningless content can still count.
- The direct child wrapper is not a process-tree sandbox; detached descendants
  may continue. Do not use it to supervise production services or scripts that
  spawn unsupervised children. It will not resume or retry a task.
- SHA-256 scans are capped at 8 MiB per file, 16 MiB total and 16 named files.
  Use compact independently validated manifests for large deliverables.
- A long legitimate computation with no checkpoint artifacts can be
  classified as stalled; configure limits to reflect real workload. Evidence
  is evaluated at observation time, not inferred between polls.
- Path traversal and visible symlinks are rejected; this is not a hostile-file
  sandbox. Use a fresh output directory under your control; filesystem races
  cannot be made universally safe by path checks alone.
- No runtime dependencies, network requests, API keys, telemetry, automatic
  retries, or source-tree scanning. The explicit child command can have its
  own side effects; that is outside the guard's enforcement.
- No platform-wide Codex/Hermes integration is claimed. The local Python wrapper and adapter interface were tested on
  macOS/Python 3.9.6 and Linux x86_64/Python 3.12.16. Windows has not been tested.

## Status and licensing

Released under the MIT license. See [LICENSE](LICENSE).
