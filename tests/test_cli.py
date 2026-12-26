import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CLITests(unittest.TestCase):
    def run_job(self, code, *, stall=.5, deadline=3, existing=None):
        with tempfile.TemporaryDirectory() as folder:
            if existing:
                (Path(folder) / "result.txt").write_text(existing)
            cmd = [sys.executable, "-m", "artifact_finish_guard", "run", "--root", folder,
                   "--artifact", "result.txt", "--stall", str(stall), "--deadline",
                   str(deadline), "--poll", ".05", "--", sys.executable, "-c", code]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            return r.returncode, json.loads(r.stdout), r.stderr

    def test_working(self):
        rc, report, _ = self.run_job("from pathlib import Path; Path('result.txt').write_text('fresh')")
        self.assertEqual((rc, report["status"]), (0, "SUCCEEDED"))

    def test_claim_success_no_result(self):
        rc, report, stderr = self.run_job("print('DONE')")
        self.assertIn("DONE", stderr)
        self.assertEqual((rc, report["reason"]), (2, "required_fresh_artifact_missing"))

    def test_stale_result(self):
        rc, report, _ = self.run_job("print('DONE')", existing="already here")
        self.assertEqual((rc, report["status"]), (2, "FAILED"))

    def test_heartbeat_child_stopped(self):
        rc, report, _ = self.run_job("import time;\nwhile True:\n print('working',flush=True); time.sleep(.05)")
        self.assertEqual((rc, report["status"]), (3, "STALLED"))
        self.assertTrue(report["direct_child_stopped"])

    def test_hard_deadline_despite_artifact_growth(self):
        rc, report, _ = self.run_job("import time; from pathlib import Path\ni=0\nwhile True:\n Path('result.txt').write_text(str(i)); i+=1; time.sleep(.04)", stall=.6, deadline=1)
        self.assertEqual((rc, report["status"]), (4, "DEADLINE"))
        self.assertTrue(report["direct_child_stopped"])

    def test_failed_child_with_written_output(self):
        rc, report, _ = self.run_job("from pathlib import Path; Path('result.txt').write_text('fresh'); raise SystemExit(1)")
        self.assertEqual((rc, report["reason"]), (2, "worker_failed"))

if __name__ == "__main__":
    unittest.main()
