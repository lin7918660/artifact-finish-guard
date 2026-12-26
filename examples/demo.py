"""Synthetic live process demo. No external service or business data."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def execute(name, code, expected, *, stall=.45, deadline=3):
    with tempfile.TemporaryDirectory(prefix="artifact-finish-demo-") as root:
        cmd = [sys.executable, "-m", "artifact_finish_guard", "run", "--root", root,
               "--artifact", "proof.txt", "--stall", str(stall), "--deadline", str(deadline),
               "--poll", ".05", "--", sys.executable, "-c", code]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        verdict = json.loads(p.stdout)
        print(name, json.dumps(verdict, sort_keys=True), "exit", p.returncode)
        if verdict["status"] != expected:
            raise SystemExit("unexpected verdict")


execute("success", "from pathlib import Path; Path('proof.txt').write_text('synthetic output')", "SUCCEEDED")
execute("false-done", "print('all finished')", "FAILED")
execute("heartbeat-loop", "import time\nwhile True:\n print('working', flush=True); time.sleep(.05)", "STALLED")
execute("infinite-new-content", "import time; from pathlib import Path\ni=0\nwhile True:\n Path('proof.txt').write_text(str(i)); i+=1; time.sleep(.04)", "DEADLINE", stall=.6, deadline=1)
