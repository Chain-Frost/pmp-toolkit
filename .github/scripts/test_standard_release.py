"""Offline tests. No real release calls, credentials or owner approval."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest.mock import patch

import release_acceptance as acceptance
import release_publish as preview
import standard_release as standard

SHA = "a" * 40
TAG = "v0.1.0"
REF = {"type": "commit", "sha": SHA}


class StandardReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stage = self.root / "stage"
        self.stage.mkdir()
        for i in range(4):
            (self.stage / str(i)).write_text(str(i))
        files = [acceptance.identity(p) for p in self.stage.iterdir()]
        self.build = {"version": TAG[1:], "source_commit": SHA, "release_files": files}
        self.release = {
            "tag_name": TAG,
            "target_commitish": SHA,
            "id": 5,
            "draft": False,
            "prerelease": False,
            "immutable": True,
            "published_at": "today",
            "assets": [
                {"name": x["filename"], "size": x["bytes"], "digest": "sha256:" + x["sha256"], "state": "uploaded"}
                for x in files
            ],
        }
        self.release["name"], self.release["body"] = standard.metadata(TAG, SHA)
        shutil.copytree(self.stage, self.root / "after")
        self.run = self.enterContext(patch.object(standard.subprocess, "run"))
        self.enterContext(patch.object(standard, "release_for_tag", return_value=self.release))
        self.ref = self.enterContext(patch.object(standard, "exact_tag", return_value=REF))
        self.api = self.enterContext(patch.object(standard, "api"))
        self.download = self.enterContext(patch.object(standard, "download_and_verify"))
        self.enterContext(patch.object(standard, "check_tag_policy"))

    def test_cross_platform_receipt_order(self):
        names = [
            "build-receipt.json",
            "pmp_toolkit-0.1.0.tar.gz",
            "SHA256SUMS.txt",
            "pmp_toolkit-0.1.0-py3-none-any.whl",
        ]
        for cls in (PureWindowsPath, PurePosixPath):
            with patch.object(Path, "iterdir", return_value=list(map(cls, names))):
                self.assertEqual([p.name for p in acceptance.ordered_files(self.stage)], sorted(names))

    def test_exact_refs(self):
        refs = [{"ref": f"refs/tags/{TAG}.dev{i}"} for i in range(1, 5)]
        with patch.object(acceptance, "api", return_value=refs):
            self.assertIsNone(acceptance.exact_tag(TAG))
            refs.append({"ref": "refs/tags/" + TAG, "object": REF})
            self.assertEqual(acceptance.exact_tag(TAG), REF)
            refs.append(refs[-1])
            with self.assertRaises(RuntimeError):
                acceptance.exact_tag(TAG)

    def test_selection(self):
        source = {"head_sha": SHA, "id": 42, "run_attempt": 1}
        records = [{"name": f"pmp-software-{SHA}-1", "expired": False, "digest": "sha256:" + "b" * 64}]
        with (
            patch.object(preview, "checked_trigger", return_value=source),
            patch.object(preview, "api") as api,
            patch.object(preview, "release_for_tag", return_value=None),
            patch.object(preview, "exact_tag", return_value=None),
            patch.object(preview, "check_tag_policy"),
            patch.object(preview, "outputs") as out,
            patch.object(preview.tomllib, "loads") as loads,
        ):
            for version, mode in [("0.1.0", "standard"), ("0.1.0.dev5", "new")]:
                loads.return_value = {"project": {"version": version}}
                api.side_effect = [
                    {"object": REF},
                    [{"merged_at": "today", "merge_commit_sha": SHA, "base": {"ref": "main"}}],
                    {"artifacts": records},
                ]
                preview.select()
                self.assertEqual(out.call_args.kwargs["mode"], mode)

    def test_owner_pins_and_retry(self):
        event = self.root / "event"
        inputs = {
            "candidate_sha": SHA,
            "confirm_tag": TAG,
            "build_run": "1",
            "acceptance_run": "2",
            "acceptance_sha256": "b" * 64,
        }
        event.write_text(json.dumps({"inputs": inputs}))
        self.api.return_value = {
            "head_repository": {"full_name": standard.REPO},
            "head_sha": SHA,
            "head_branch": "main",
            "path": ".github/workflows/auto-publish.yml",
            "event": "workflow_run",
            "conclusion": "success",
            "status": "completed",
            "run_attempt": 3,
        }
        with patch.dict(
            os.environ,
            GITHUB_EVENT_PATH=str(event),
            GITHUB_EVENT_NAME="workflow_dispatch",
            GITHUB_ACTOR="Chain-Frost",
            GITHUB_TRIGGERING_ACTOR="Chain-Frost",
            GITHUB_RUN_ATTEMPT="1",
        ):
            self.assertEqual(standard.approval(SHA, TAG), ("1", "2", "3", "b" * 64))
            for key, value in [
                ("GITHUB_ACTOR", "other"),
                ("GITHUB_TRIGGERING_ACTOR", "other"),
                ("GITHUB_RUN_ATTEMPT", "2"),
            ]:
                with patch.dict(os.environ, {key: value}), self.assertRaises(RuntimeError):
                    standard.approval(SHA, TAG)
            with self.assertRaises(RuntimeError):
                standard.approval(SHA, "v0.1.1")
            self.api.return_value["head_sha"] = "old"
            with self.assertRaises(RuntimeError):
                standard.approval(SHA, TAG)

    def test_stale_digest(self):
        item = {"name": "candidate", "expired": False, "digest": "sha256:" + "c" * 64}
        with (
            patch.object(acceptance, "api", return_value={"artifacts": [item]}),
            self.assertRaisesRegex(RuntimeError, "digest"),
        ):
            acceptance.artifact("1", "candidate", self.root / "archive.zip", "d" * 64)
        self.run.assert_not_called()

    def test_corrupt_or_incomplete_draft(self):
        self.release["draft"] = True
        self.release["assets"].pop()
        with self.assertRaises(RuntimeError):
            standard.publish(self.root, TAG, self.build)
        self.run.assert_not_called()

    def test_published_checks_only(self):
        standard.publish(self.root, TAG, self.build)
        self.download.assert_called_once()
        self.assertEqual([c.args[0][2] for c in self.run.call_args_list], ["verify"] + ["verify-asset"] * 4)

    def test_wrong_metadata_and_assets(self):
        for change in [{"prerelease": True}, {"immutable": False}, {"name": "other"}, {"target_commitish": "other"}]:
            with patch.dict(self.release, change), self.assertRaises(RuntimeError):
                standard.publish(self.root, TAG, self.build)
        self.release["assets"][0]["digest"] = "wrong"
        with self.assertRaises(RuntimeError):
            standard.publish(self.root, TAG, self.build)
        self.run.assert_not_called()

    def test_duplicate_or_moved_main(self):
        with patch.object(standard, "release_for_tag", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Tag already"):
                standard.publish(self.root, TAG, self.build)
            self.ref.return_value = None
            self.api.return_value = {"object": {"sha": "other"}}
            with self.assertRaisesRegex(RuntimeError, "Main moved"):
                standard.publish(self.root, TAG, self.build)
        self.run.assert_not_called()

    def test_create_and_resume_only_identical_draft(self):
        saved = ""
        for resume in (False, True):
            self.run.reset_mock()
            self.ref.side_effect = [None, REF] if resume else [None, None, REF]
            draft = dict(self.release, draft=True, name=f"PMP Toolkit {TAG}", body="")

            def command(args, **kwargs):
                if "create" in args:
                    draft["body"] = args[args.index("--notes") + 1]
                    self.assertNotIn("--prerelease", args)
                    self.assertIn("--draft", args)

            self.run.side_effect = command
            if resume:
                draft["body"] = saved
            self.api.side_effect = ([{"object": REF}] if not resume else []) + [draft, {"object": REF}, self.release]
            with patch.object(standard, "release_for_tag", side_effect=[draft] if resume else [None, draft]):
                standard.publish(self.root, TAG, self.build)
            saved = draft["body"]
            commands = [c.args[0] for c in self.run.call_args_list]
            self.assertEqual(sum("create" in cmd for cmd in commands), int(not resume))
            self.assertEqual(sum("PATCH" in cmd for cmd in commands), 1)


if __name__ == "__main__":
    unittest.main()
