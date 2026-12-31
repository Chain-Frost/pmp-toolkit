"""Offline tests. No real release calls, credentials or owner approval."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest.mock import patch

import build_version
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
        self.real_run = subprocess.run
        self.run = self.enterContext(patch.object(standard.subprocess, "run"))
        self.enterContext(patch.object(standard, "release_for_tag", return_value=self.release))
        self.ref = self.enterContext(patch.object(standard, "exact_tag", return_value=REF))
        self.api = self.enterContext(patch.object(standard, "api"))
        self.download = self.enterContext(patch.object(standard, "download_and_verify"))
        self.enterContext(patch.object(standard, "check_tag_policy"))

    def test_release_instructions_follow_the_accepted_version(self):
        self.assertIn("Hydrology Datapack v1.2.", standard.metadata("v0.1.10", SHA)[1])
        _, notes = standard.metadata("v0.1.27", SHA)
        self.assertIn("Hydrology Datapack v1.4.0.", notes)
        wheel = "pmp_toolkit-0.1.27-py3-none-any.whl"
        self.assertIn(f"/download/v0.1.27/{wheel}", notes)
        self.assertIn("/releases/download/v0.1.27/SHA256SUMS.txt", notes)
        self.assertNotIn("/issues/1", notes)
        self.assertIn(f"verify-asset v0.1.27 {wheel}", notes)
        self.assertIn(f"./{wheel}[gis,reports,models]", notes)
        for historical in ("v0.1.0", "v0.1.1", "v0.1.2"):
            self.assertNotIn("verify-asset", standard.metadata(historical, SHA)[1])

    def test_publication_receipt_is_a_job_summary_without_issue_write(self):
        summary = self.root / "summary"
        build = {
            **self.build,
            "source_tree": "b" * 40,
            "build_run_id": "12",
            "artifact_id": "34",
            "artifact_sha256": "c" * 64,
        }
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)):
            standard.record_publication(TAG, build, "56", "d" * 64)
        report = summary.read_text(encoding="utf-8")
        self.assertIn(f"/releases/tag/{TAG}", report)
        self.assertIn("c" * 64, report)
        self.assertIn("d" * 64, report)
        for item in build["release_files"]:
            self.assertIn(item["sha256"], report)
        self.run.assert_not_called()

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

    def test_perth_calendar_transition(self):
        allocate = build_version.calendar_version
        midnight = 1798588800 - 8 * 3600
        tags = ["v0.1.20", "v26.12.29.7", "v26.12.29.11"]
        self.assertEqual(allocate(midnight - 1, tags, []), "26.12.29.12")
        self.assertEqual(allocate(midnight, tags, []), "26.12.30.1")
        self.assertEqual(allocate(midnight, tags, tags[1:2]), "26.12.29.7")
        with self.assertRaisesRegex(RuntimeError, "Multiple"):
            allocate(midnight, tags, tags)
        with self.assertRaises(ValueError):
            allocate(midnight, ["v26.2.30.1"], [])

    def test_patch_allocation_from_real_history(self):
        root = self.root
        marker = root / ".github/release-base"
        marker.parent.mkdir(exist_ok=True)
        marker.write_text("0.1.1")
        project = root / "pyproject.toml"
        project.write_text('[project]\ndynamic = ["version"]\n')

        def git(*args):
            subprocess.check_call(
                [
                    "git",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=test@example.org",
                    "-c",
                    "commit.gpgsign=false",
                    *args,
                ],
                cwd=root,
            )

        with patch.object(preview, "ROOT", root), patch.object(subprocess, "run", self.real_run):
            git("init", "-q")
            git("add", ".")
            git("commit", "-qm", "Cutover")
            self.assertEqual(preview.release_version(root), "0.1.1")
            git("tag", "v0.1.1")
            clean_version = build_version.distribution_version(root)
            self.assertRegex(clean_version, r"^0\.1\.1\+g[0-9a-f]{12}$")
            project.write_text(project.read_text() + "# modified")
            self.assertEqual(build_version.distribution_version(root), clean_version + ".dirty")
            git("restore", "pyproject.toml")
            git("commit", "--allow-empty", "-qm", "Next merge")
            self.assertTrue(build_version.distribution_version(root).startswith("0.1.2+g"))
            self.assertEqual(preview.release_version(root), "0.1.2")
            self.assertEqual(preview.release_version(root), "0.1.2")
            git("commit", "--allow-empty", "-qm", "Another merge")
            preview.stamp_version()
            self.assertIn('version = "0.1.3"', project.read_text())
            with self.assertRaises(RuntimeError):
                preview.release_version(root)

    def test_unavailable_source_history(self):
        self.assertEqual(build_version.distribution_version(self.root), "0+unknown")
        (self.root / ".git").mkdir()
        with patch.object(build_version, "_git", side_effect=["a" * 40, "", "true"]):
            self.assertEqual(build_version.distribution_version(self.root), "0+gaaaaaaaaaaaa.shallow")
        (self.root / ".github").mkdir()
        (self.root / ".github/release-base").write_text("0.1.1")
        (self.root / "pyproject.toml").write_text('[project]\ndynamic = ["version"]')
        with patch.object(build_version, "_git", return_value="true"), self.assertRaisesRegex(RuntimeError, "Full"):
            preview.release_version(self.root)

    def test_source_distribution_uses_frozen_version(self):
        info = self.root / "PKG-INFO"
        info.write_text("Name: pmp-toolkit\nVersion: 0.1.3+g123456789abc\n")
        self.assertEqual(build_version.distribution_version(self.root), "0.1.3+g123456789abc")
        info.write_text("Name: other\nVersion: 1.0\n")
        with self.assertRaises(ValueError):
            build_version.distribution_version(self.root)

    def test_selection(self):
        source = {"head_sha": SHA, "id": 42, "run_attempt": 1}

        with (
            patch.object(preview, "ROOT", self.root),
            patch.object(preview, "checked_trigger", return_value=source),
            patch.object(preview, "checked_build") as checked,
            patch.object(preview, "release_version", side_effect=AssertionError("must not reallocate")),
            patch.object(preview, "api") as api,
            patch.object(preview, "release_for_tag", return_value=None),
            patch.object(preview, "exact_tag", return_value=None),
            patch.object(preview, "check_tag_policy"),
            patch.object(preview, "approved_merge", return_value=True),
            patch.object(preview, "outputs") as out,
        ):
            for version, mode in [("26.12.30.1", "standard"), ("0.1.0", "standard"), ("0.1.0.dev5", "new")]:
                (self.root / "pyproject.toml").write_text(f'[project]\nversion = "{version}"')
                api.side_effect = [
                    {"object": REF},
                    [{"merged_at": "today", "merge_commit_sha": SHA, "base": {"ref": "main"}}],
                ]
                checked.return_value = version, "sha256:" + "b" * 64
                preview.select()
                self.assertEqual(out.call_args.kwargs["version"], version)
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
        run = {
            "head_repository": {"full_name": standard.REPO},
            "head_sha": SHA,
            "head_branch": "main",
            "path": ".github/workflows/auto-publish.yml",
            "event": "workflow_run",
            "conclusion": "success",
            "status": "completed",
            "run_attempt": 3,
        }
        self.api.side_effect = lambda endpoint: self.recovery_response(endpoint, run)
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
            run["head_sha"] = "old"
            with self.assertRaises(RuntimeError):
                standard.approval(SHA, TAG)

    def recovery_response(self, endpoint, run):
        prefix = f"repos/{standard.REPO}/actions/runs/2"
        artifact = {"name": "pmp-release-acceptance-3", "expired": False, "digest": "sha256:" + "b" * 64}
        job = {
            "name": "acceptance / Hydrology Datapack v2 installed release acceptance (Windows 3.11 and 3.14)",
            "status": "completed",
            "conclusion": "success",
            "head_sha": SHA,
            "run_attempt": 3,
        }
        return {
            prefix: run,
            f"{prefix}/artifacts?per_page=100": {"artifacts": [artifact]},
            f"{prefix}/attempts/3/jobs?per_page=100": {"jobs": [job]},
        }[endpoint]

    def test_recover_after_only_publication_failed(self):
        for outcome in ("failure", "cancelled"):
            run = {"conclusion": outcome, "run_attempt": 4}
            with patch.object(standard, "completed_run", return_value=run):
                self.api.side_effect = lambda endpoint: self.recovery_response(endpoint, run)
                self.assertEqual(standard.accepted_attempt("2", SHA, "b" * 64), "3")
                with self.assertRaises(RuntimeError):
                    standard.accepted_attempt("2", SHA, "a" * 64)
                with self.assertRaises(RuntimeError):
                    standard.successful_run("2", SHA, "ci", "push")
                for key, value in (("conclusion", "failure"), ("run_attempt", 2), ("head_sha", "wrong")):

                    def invalid(endpoint):
                        result = self.recovery_response(endpoint, run)
                        if "jobs" in result:
                            result["jobs"][0][key] = value
                        return result

                    self.api.side_effect = invalid
                    with self.assertRaises(RuntimeError):
                        standard.accepted_attempt("2", SHA, "b" * 64)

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

    def test_created_draft_never_visible(self):
        self.ref.return_value = None
        self.api.return_value = {"object": REF}
        with (
            patch.object(standard, "release_for_tag", return_value=None),
            patch.object(standard.time, "sleep") as sleep,
            self.assertRaisesRegex(RuntimeError, "Inspect the draft"),
        ):
            standard.publish(self.root, TAG, self.build, main_sha=SHA)
        self.assertEqual(sum(call.args[0] for call in sleep.call_args_list), 60)
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][:3], ["gh", "release", "create"])
        self.download.assert_not_called()

    def test_created_draft_mismatch_stops_without_retry(self):
        self.ref.return_value = None
        self.api.return_value = {"object": REF}
        wrong = dict(self.release, draft=True, target_commitish="b" * 40)
        with (
            patch.object(standard, "release_for_tag", side_effect=[None, wrong]),
            patch.object(standard.time, "sleep") as sleep,
            self.assertRaisesRegex(RuntimeError, "Unexpected release identity"),
        ):
            standard.publish(self.root, TAG, self.build, main_sha=SHA)
        sleep.assert_not_called()
        self.run.assert_called_once()
        self.download.assert_not_called()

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
            with (
                patch.object(standard, "release_for_tag", side_effect=[draft] if resume else [None, None, None, draft]),
                patch.object(standard.time, "sleep") as sleep,
            ):
                standard.publish(self.root, TAG, self.build, main_sha=SHA)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [] if resume else [1, 2])
            saved = draft["body"]
            commands = [c.args[0] for c in self.run.call_args_list]
            self.assertEqual(sum("create" in cmd for cmd in commands), int(not resume))
            self.assertEqual(sum("PATCH" in cmd for cmd in commands), 1)


class MergeApprovalTests(unittest.TestCase):
    merge = "e" * 40

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(preview, "ROOT", root))
        (root / "pyproject.toml").write_text(f'[project]\nversion = "{TAG[1:]}"')
        self.change = {"commit": {"message": "Implement feature"}}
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
        self.responses = {
            f"commits/{self.merge}": self.change,
            f"commits/{self.merge}/pulls?per_page=100": [self.pr],
            "pulls/7": self.pr,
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

    def test_merge_decision(self):
        self.change["commit"] = {"message": "Implement feature"}
        self.pr["labels"] = []
        self.assertTrue(preview.approved_merge(self.merge))
        self.pr["labels"] = [{"name": "Skip-Release"}]
        self.assertFalse(preview.approved_merge(self.merge))
        self.pr["labels"] = []
        self.change["commit"]["message"] = "Docs [SKIP RELEASE]"
        self.assertFalse(preview.approved_merge(self.merge))
        self.pr["merged_by"]["login"] = "other"
        with self.assertRaises(RuntimeError):
            preview.approved_merge(self.merge)
        self.pr["merged"] = False
        with self.assertRaises(RuntimeError):
            preview.approved_merge(self.merge)

    def test_publish_current_merge_from_same_run(self):
        files = [
            {"filename": "pmp_toolkit-0.1.0-py3-none-any.whl", "sha256": "a" * 64},
            {"filename": "pmp_toolkit-0.1.0.tar.gz", "sha256": "b" * 64},
            {"filename": "receipt.json", "sha256": "c" * 64},
        ]
        build = {"source_commit": self.merge, "source_tree": "c" * 40, "release_files": files}
        with (
            patch.dict(
                os.environ,
                GITHUB_RUN_ID="57",
                RELEASE_VERSION=TAG[1:],
                ACCEPTANCE_NAME="pmp-release-acceptance-1",
                GITHUB_RUN_ATTEMPT="2",
                ACCEPTANCE_DIGEST="sha256:" + "d" * 64,
            ),
            patch.object(standard.sys, "argv", ["script", "publish-merge"]),
            patch.object(standard, "trusted_main_ci", return_value={"head_sha": self.merge, "id": 56}),
            patch.object(standard, "approved_merge", return_value=True) as approved,
            patch.object(standard, "verify_candidate", return_value=build) as verify,
            patch.object(standard, "publish") as publish,
            patch.object(standard, "record_publication") as receipt,
            patch.object(standard, "outputs") as outputs,
        ):
            standard.main()
            self.assertEqual(verify.call_args.args[1:], (self.merge, TAG, "56", "57", "1", "d" * 64))
            publish.assert_called_once_with(verify.call_args.args[0], TAG, build, main_sha=self.merge)
            receipt.assert_called_once_with(TAG, build, "57", "d" * 64)
            approved.return_value = False
            with self.assertRaises(RuntimeError):
                standard.main()
            approved.return_value = True
            self.responses["git/ref/heads/main"] = {"object": REF}
            with self.assertRaises(RuntimeError):
                standard.main()
            publish.assert_called_once()
            receipt.assert_called_once()
            outputs.assert_called_once_with(wheel="a" * 64, sdist="b" * 64)

    def test_obsolete_commands_cannot_publish(self):
        for command in ("check-record", "publish-record", "rehearse"):
            with (
                patch.object(standard.sys, "argv", ["script", command]),
                self.assertRaisesRegex(RuntimeError, "Unexpected arguments"),
            ):
                standard.main()


if __name__ == "__main__":
    unittest.main()
