from pathlib import Path
import hashlib
import math
import os
import tempfile
import unittest

from artifact_finish_guard import Guard, ArtifactError, snapshot
from artifact_finish_guard.artifacts import MAX_BYTES_PER_ARTIFACT


def d(text):
    return hashlib.sha256(text.encode()).hexdigest()


class GuardTests(unittest.TestCase):
    def guard(self, baseline=None, **options):
        return Guard(stall_seconds=5, deadline_seconds=20, artifacts=("out",),
                     baseline=baseline or {}, start=0, stages=("plan", "edit", "verify"), **options)

    def test_heartbeat_only(self):
        g = self.guard()
        for t in (1, 2, 3, 4):
            self.assertFalse(g.observe(now=t).progressed)
        self.assertEqual(g.observe(now=5).status, "STALLED")

    def test_repeated_chatter_and_unknown_stage(self):
        g = self.guard()
        for t in (1, 2, 4):
            self.assertFalse(g.observe(now=t, stage="bootstrap").progressed)
        self.assertEqual(g.observe(now=5).status, "STALLED")

    def test_strict_milestone_and_no_oscillation(self):
        g = self.guard()
        self.assertTrue(g.observe(now=1, stage="plan").progressed)
        self.assertTrue(g.observe(now=3, stage="edit").progressed)
        self.assertFalse(g.observe(now=4, stage="plan").progressed)
        self.assertFalse(g.observe(now=5, stage="edit").progressed)
        self.assertEqual(g.observe(now=8).status, "STALLED")

    def test_revisions_must_advance(self):
        g = self.guard()
        self.assertTrue(g.observe(now=2, revision=3).progressed)
        self.assertFalse(g.observe(now=3, revision=2).progressed)
        self.assertFalse(g.observe(now=4, revision=3).progressed)
        self.assertTrue(g.observe(now=5, revision=4).progressed)
        self.assertEqual(g.observe(now=10).status, "STALLED")

    def test_new_output_content(self):
        g = self.guard()
        self.assertTrue(g.observe(now=2, snapshot={"out": d("a")}).progressed)
        self.assertFalse(g.observe(now=4, snapshot={"out": d("a")}).progressed)
        self.assertTrue(g.observe(now=6, snapshot={"out": d("b")}).progressed)

    def test_alternating_digests_does_not_reset(self):
        g = self.guard({"out": d("a")})
        self.assertTrue(g.observe(now=1, snapshot={"out": d("b")}).progressed)
        self.assertFalse(g.observe(now=2, snapshot={"out": d("a")}).progressed)
        self.assertFalse(g.observe(now=4, snapshot={"out": d("b")}).progressed)
        self.assertEqual(g.observe(now=6).status, "STALLED")

    def test_delete_not_new_work(self):
        g = self.guard({"out": d("a")})
        self.assertFalse(g.observe(now=3, snapshot={}).progressed)
        self.assertEqual(g.observe(now=5).status, "STALLED")

    def test_repeated_completion_claim_without_output(self):
        g = self.guard()
        self.assertFalse(g.observe(now=1, stage="DONE").progressed)
        self.assertEqual(g.finish(process_ok=True, snapshot={}, now=2).reason,
                         "required_fresh_artifact_missing")

    def test_preexisting_output_unchanged(self):
        g = self.guard({"out": d("old")})
        verdict = g.finish(process_ok=True, snapshot={"out": d("old")}, now=1)
        self.assertEqual(verdict.status, "FAILED")

    def test_clean_exit_and_fresh_output(self):
        g = self.guard({"out": d("old")})
        self.assertEqual(g.finish(process_ok=True, snapshot={"out": d("new")}, now=2).status,
                         "SUCCEEDED")

    def test_success_does_not_hide_worker_failure(self):
        g = self.guard()
        self.assertEqual(g.finish(process_ok=False, snapshot={"out": d("new")}, now=2).reason,
                         "worker_failed")

    def test_all_outputs_required(self):
        g = Guard(stall_seconds=5, deadline_seconds=20,
                  artifacts=["a", "b"], baseline={}, start=0)
        self.assertEqual(g.finish(process_ok=True, snapshot={"a": d("new")}, now=1).status,
                         "FAILED")

    def test_deadline_unavoidable_despite_progress(self):
        g = self.guard()
        for t in (4, 8, 12, 16):
            self.assertTrue(g.observe(now=t, revision=t).progressed)
        self.assertEqual(g.observe(now=20, revision=20).status, "DEADLINE")

    def test_terminal_latched(self):
        g = self.guard()
        g.observe(now=5)
        self.assertEqual(g.finish(process_ok=True, snapshot={"out": d("late")}, now=6).status, "STALLED")

    def test_backwards_and_nonfinite_clock(self):
        g = self.guard()
        g.observe(now=2)
        for t in (1, math.nan, math.inf):
            with self.assertRaises(ValueError):
                g.observe(now=t)

    def test_rejects_invalid_evidence(self):
        g = self.guard()
        for s in ({"out": "fake"}, {"unknown": d("x")}):
            with self.assertRaises(ValueError):
                g.observe(now=1, snapshot=s)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_and_empty_are_not_evidence(self):
        self.assertEqual(snapshot(self.root, ["out"]), {})
        (self.root / "out").touch()
        self.assertEqual(snapshot(self.root, ["out"]), {})

    def test_touch_does_not_change_digest(self):
        f = self.root / "out"
        f.write_text("hello")
        before = snapshot(self.root, ["out"])
        os.utime(f, (1, 1))
        self.assertEqual(before, snapshot(self.root, ["out"]))

    def test_same_size_changed_content_detected(self):
        f = self.root / "out"
        f.write_text("one")
        before = snapshot(self.root, ["out"])
        f.write_text("two")
        self.assertNotEqual(before, snapshot(self.root, ["out"]))

    def test_unlisted_chatter_ignored(self):
        (self.root / "out").write_text("one")
        before = snapshot(self.root, ["out"])
        (self.root / "._out").write_text("noise")
        (self.root / "heartbeat.log").write_text("progress claimed")
        self.assertEqual(before, snapshot(self.root, ["out"]))

    def test_forbid_traversal(self):
        for value in ("../outside", "/outside", "a/../b", "a//b", "a\\b", "a:b"):
            with self.assertRaises(ArtifactError):
                snapshot(self.root, [value])

    def test_forbid_symlink_leaf_and_parent(self):
        with tempfile.TemporaryDirectory() as other:
            p = Path(other)
            (p / "private").write_text("synthetic private file")
            try:
                (self.root / "leaf").symlink_to(p / "private")
                (self.root / "parent").symlink_to(p, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            for name in ("leaf", "parent/private"):
                with self.assertRaises(ArtifactError):
                    snapshot(self.root, [name])

    def test_forbid_directory_and_oversize(self):
        (self.root / "dir").mkdir()
        with self.assertRaises(ArtifactError):
            snapshot(self.root, ["dir"])
        with (self.root / "big").open("wb") as f:
            f.truncate(MAX_BYTES_PER_ARTIFACT + 1)
        with self.assertRaises(ArtifactError):
            snapshot(self.root, ["big"])

if __name__ == "__main__":
    unittest.main()
