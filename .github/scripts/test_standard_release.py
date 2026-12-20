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
            patch.object(preview, "ROOT", self.root),
            patch.object(preview, "checked_trigger", return_value=source),
            patch.object(preview, "api") as api,
            patch.object(preview, "release_for_tag", return_value=None),
            patch.object(preview, "exact_tag", return_value=None),
            patch.object(preview, "check_tag_policy"),
            patch.object(preview, "outputs") as out,
        ):
            for version, mode in [("0.1.0", "standard"), ("0.1.0.dev5", "new")]:
                (self.root / "pyproject.toml").write_text(f'[project]\nversion = "{version}"')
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
            standard.publish(self.root, TAG, self.build, main_sha=SHA)
        self.run.assert_not_called()

    def test_published_checks_only(self):
        standard.publish(self.root, TAG, self.build, main_sha=SHA)
        self.download.assert_called_once()
        self.assertEqual([c.args[0][2] for c in self.run.call_args_list], ["verify"] + ["verify-asset"] * 4)

    def test_wrong_metadata_and_assets(self):
        for change in [{"prerelease": True}, {"immutable": False}, {"name": "other"}, {"target_commitish": "other"}]:
            with patch.dict(self.release, change), self.assertRaises(RuntimeError):
                standard.publish(self.root, TAG, self.build, main_sha=SHA)
        self.release["assets"][0]["digest"] = "wrong"
        with self.assertRaises(RuntimeError):
            standard.publish(self.root, TAG, self.build, main_sha=SHA)
        self.run.assert_not_called()

    def test_duplicate_or_moved_main(self):
        with patch.object(standard, "release_for_tag", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Tag already"):
                standard.publish(self.root, TAG, self.build, main_sha=SHA)
            self.ref.return_value = None
            self.api.return_value = {"object": {"sha": "other"}}
            with self.assertRaisesRegex(RuntimeError, "Main moved"):
                standard.publish(self.root, TAG, self.build, main_sha=SHA)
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
                standard.publish(self.root, TAG, self.build, main_sha=SHA)
            saved = draft["body"]
            commands = [c.args[0] for c in self.run.call_args_list]
            self.assertEqual(sum("create" in cmd for cmd in commands), int(not resume))
            self.assertEqual(sum("PATCH" in cmd for cmd in commands), 1)


class RecordedApprovalTests(unittest.TestCase):
    merge = "e" * 40

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(preview, "ROOT", root))
        self.enterContext(patch.object(standard, "ROOT", root))
        (root / "pyproject.toml").write_text(f'[project]\nversion = "{TAG[1:]}"')
        path = preview.approval_file(TAG)
        path.parent.mkdir(parents=True)
        self.path = path
        self.fields = dict(
            candidate_sha=SHA, confirm_tag=TAG, build_run="42", acceptance_run="43", acceptance_sha256="b" * 64
        )
        path.write_text(json.dumps(self.fields))
        self.change = {
            "files": [{"filename": path.relative_to(root).as_posix(), "status": "added"}],
            "parents": [{"sha": SHA}],
        }
        repo = {"full_name": standard.REPO}
        self.pr = {
            "user": {"login": "Chain-Frost"},
            "merged_by": {"login": "Chain-Frost"},
            "changed_files": 1,
            "merged": True,
            "number": 7,
            "head": {"repo": repo},
            "base": {"repo": repo, "ref": "main"},
            "merge_commit_sha": self.merge,
            "merged_at": "2026-12-20T10:00:00Z",
        }
        self.run = {
            "head_repository": repo,
            "head_sha": SHA,
            "head_branch": "main",
            "event": "workflow_run",
            "status": "completed",
            "conclusion": "success",
            "path": ".github/workflows/auto-publish.yml",
            "updated_at": "2026-12-20T09:59:00Z",
            "run_attempt": 1,
        }
        self.responses = {
            f"commits/{self.merge}": self.change,
            f"commits/{self.merge}/pulls?per_page=100": [self.pr],
            "pulls/7": self.pr,
            "actions/runs/43": self.run,
            "git/ref/heads/main": {"object": {"sha": self.merge}},
        }
        for module in (standard, preview):
            self.enterContext(
                patch.object(
                    module, "api", side_effect=lambda key: self.responses[key.removeprefix(f"repos/{standard.REPO}/")]
                )
            )
        self.enterContext(
            patch.dict(
                os.environ,
                GITHUB_ACTOR="Chain-Frost",
                GITHUB_TRIGGERING_ACTOR="Chain-Frost",
                GITHUB_REF="refs/heads/main",
                GITHUB_REPOSITORY=standard.REPO,
                GITHUB_SHA=self.merge,
                GITHUB_STEP_SUMMARY=str(root / "summary"),
            )
        )
        self.enterContext(patch.object(standard, "trusted_main_ci", return_value={"head_sha": self.merge}))
        self.enterContext(patch.object(standard.subprocess, "check_output", return_value=self.merge))

    def test_approval_selects_record_without_rebuilding(self):
        with (
            patch.object(preview, "checked_trigger", return_value={"head_sha": self.merge}),
            patch.object(preview, "outputs") as output,
        ):
            preview.select()
            output.assert_called_once_with(mode="record")

    def test_read_only_then_publish_original_candidate(self):
        build = {"source_commit": SHA, "source_tree": "c" * 40, "release_files": []}
        for command in ("check-record", "publish-record"):
            with (
                patch.object(standard.sys, "argv", ["script", command]),
                patch.object(standard, "verify_candidate", return_value=build) as verify,
                patch.object(standard, "publish") as publish,
            ):
                standard.main()
                self.assertEqual(verify.call_args.args[1:], (SHA, TAG, "42", "43", "1", "b" * 64))
                self.assertEqual(verify.call_args.kwargs, {"main_sha": self.merge})
                if command == "check-record":
                    publish.assert_not_called()
                else:
                    publish.assert_called_once_with(verify.call_args.args[0], TAG, build, main_sha=self.merge)

    def test_record_must_be_only_change_and_match_parent(self):
        file = self.change["files"][0]
        for change in (
            {"files": []},
            {"files": [file, file]},
            {"files": [dict(file, status="modified")]},
            {"parents": [{"sha": self.merge}]},
            {"parents": [REF, REF]},
        ):
            with patch.dict(self.change, change), self.assertRaises(RuntimeError):
                standard.recorded_approval(self.merge, TAG)

    def test_stale_or_ambiguous_record(self):
        for fields in ({"confirm_tag": "v2.0.0"}, {"acceptance_sha256": "wrong"}, {"extra": True}):
            self.path.write_text(json.dumps(self.fields | fields))
            with self.assertRaises(RuntimeError):
                standard.recorded_approval(self.merge, TAG)
        self.path.write_text('{"confirm_tag": "v2.0.0",' + json.dumps(self.fields)[1:])
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            standard.recorded_approval(self.merge, TAG)

    def test_owner_and_run_provenance(self):
        for field in ("GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR"):
            with patch.dict(os.environ, {field: "other"}), self.assertRaises(RuntimeError):
                standard.recorded_approval(self.merge, TAG)
        for change in (
            {"user": {"login": "other"}},
            {"merged_by": {"login": "other"}},
            {"head": {"repo": {"full_name": "fork"}}},
            {"merged": False},
            {"changed_files": 2},
            {"merged_at": "2026-12-20T09:00:00Z"},
        ):
            with patch.dict(self.pr, change), self.assertRaises(RuntimeError):
                standard.recorded_approval(self.merge, TAG)
        for change in ({"event": "pull_request"}, {"head_sha": self.merge}, {"conclusion": "failure"}):
            with patch.dict(self.run, change), self.assertRaises(RuntimeError):
                standard.recorded_approval(self.merge, TAG)


if __name__ == "__main__":
    unittest.main()
