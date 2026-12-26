from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

from .artifacts import ArtifactError, snapshot
from .core import Decision, Guard, TERMINAL_STATES

EXIT = {"SUCCEEDED": 0, "FAILED": 2, "STALLED": 3, "DEADLINE": 4}


def _stop(process: subprocess.Popen) -> bool:
    """Stop the explicitly launched direct child, not unrelated processes."""
    if process.poll() is not None:
        return True
    try:
        process.terminate()
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            return False
    except ProcessLookupError:
        pass
    return process.poll() is not None


def _emit(d: Decision, stopped=None) -> int:
    payload = asdict(d)
    if stopped is not None:
        payload["direct_child_stopped"] = stopped
    print(json.dumps(payload, sort_keys=True), flush=True)
    return EXIT.get(d.status, 5)


def run(args) -> int:
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise ValueError("specify the explicit command after --")
    if not math.isfinite(args.poll) or args.poll < 0.05 or args.poll > min(args.stall, 10):
        raise ValueError("poll must be 0.05–10 seconds and not exceed stall")
    root = Path(args.root)
    baseline = snapshot(root, args.artifact)
    guard = Guard(stall_seconds=args.stall, deadline_seconds=args.deadline,
                  artifacts=args.artifact, baseline=baseline)
    # No shell evaluation, no detached service, no model calls. Explicit command
    # runs with the user's normal privileges; stdout/stderr stay visible.
    process = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                               stdout=sys.stderr, stderr=sys.stderr, shell=False)
    try:
        while True:
            try:
                evidence = snapshot(root, args.artifact)
            except ArtifactError:
                evidence = None  # unstable/unsafe evidence does not reset timer
            now = time.monotonic()
            code = process.poll()
            if code is not None:
                if evidence is None:
                    return _emit(Decision("FAILED", "artifact_unverifiable"))
                return _emit(guard.finish(process_ok=code == 0, snapshot=evidence, now=now))
            verdict = guard.observe(now=now, snapshot=evidence)
            if verdict.status in TERMINAL_STATES:
                return _emit(verdict, _stop(process))
            time.sleep(min(args.poll, max(.001, args.deadline - (now - guard.start)),
                           max(.001, args.stall - (now - guard.last_progress))))
    except KeyboardInterrupt:
        _stop(process)
        return 130
    finally:
        if process.poll() is None:
            _stop(process)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="artifact-finish-guard", description="Bound one task on real artifact evidence.")
    sub = parser.add_subparsers(dest="action", required=True)
    cmd = sub.add_parser("run", help="run a specified direct child and check local outputs")
    cmd.add_argument("--root", required=True)
    cmd.add_argument("--artifact", action="append", required=True, help="required fresh path relative to root")
    cmd.add_argument("--stall", type=float, default=60)
    cmd.add_argument("--deadline", type=float, default=300)
    cmd.add_argument("--poll", type=float, default=1)
    cmd.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ValueError, OSError):
        print(json.dumps({"status": "ERROR", "reason": "invalid_configuration_or_launch_failed"}))
        return 5


if __name__ == "__main__":
    sys.exit(main())
