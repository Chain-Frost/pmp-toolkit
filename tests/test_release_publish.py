"""Synthetic publication boundary controls; never contact GitHub."""

from __future__ import annotations

import hashlib
import importlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / ".github" / "scripts"


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(sys, "path", [str(SCRIPTS), *sys.path])
    return importlib.import_module("release_publish")


@pytest.fixture
def accepted() -> tuple[dict[str, Any], dict[str, Any]]:
    build: dict[str, Any] = {
        "version": "0.1.0.dev2",
        "source_commit": "a" * 40,
        "release_files": [
            {"filename": name, "bytes": size, "sha256": str(size) * 64}
            for size, name in enumerate(("build-receipt.json", "SHA256SUMS.txt", "x.whl", "x.tar.gz"), 1)
        ],
    }
    release: dict[str, Any] = {
        "tag_name": "v0.1.0.dev2",
        "target_commitish": build["source_commit"],
        "prerelease": True,
        "assets": [
            {
                "name": item["filename"],
                "size": item["bytes"],
                "digest": f"sha256:{item['sha256']}",
                "state": "uploaded",
            }
            for item in build["release_files"]
        ],
    }
    return release, build


def test_verified_assets(publisher: Any, accepted: tuple[dict[str, Any], dict[str, Any]]) -> None:
    release, build = accepted
    publisher.verify_release(release, build)


@pytest.mark.parametrize(
    "defect", ["wrong_target", "wrong_tag", "stable", "extra", "missing", "digest", "size", "state"]
)
def test_refuse_changed_draft(publisher: Any, accepted: tuple[dict[str, Any], dict[str, Any]], defect: str) -> None:
    release, build = accepted
    if defect == "wrong_target":
        release["target_commitish"] = "b" * 40
    elif defect == "wrong_tag":
        release["tag_name"] = "v0.1.0.dev3"
    elif defect == "stable":
        release["prerelease"] = False
    elif defect == "extra":
        release["assets"].append(release["assets"][0])
    elif defect == "missing":
        release["assets"].pop()
    elif defect == "digest":
        release["assets"][0]["digest"] = "sha256:" + "f" * 64
    elif defect == "size":
        release["assets"][0]["size"] += 1
    else:
        release["assets"][0]["state"] = "open"
    with pytest.raises(RuntimeError):
        publisher.verify_release(release, build)


@pytest.mark.parametrize("event", ["pull_request", "workflow_dispatch", "workflow_run"])
def test_trusted_event(publisher: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, event: str) -> None:
    payload: dict[str, Any] = {
        "workflow_run": {
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "head_branch": "main",
            "head_repository": {"full_name": publisher.REPO},
            "status": "completed",
            "conclusion": "success",
            "head_sha": "a" * 40,
        }
    }
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_REPOSITORY", publisher.REPO)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    if event == "workflow_run":
        assert publisher.trusted_main_ci()["head_sha"] == "a" * 40
        payload["workflow_run"]["event"] = "pull_request"
        path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError):
        publisher.trusted_main_ci()


def test_exact_tag_ignores_prefix_matches(publisher: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    target = {"type": "commit", "sha": "a" * 40}
    ref = {"ref": "refs/tags/v0.1.0.dev20", "object": target}

    def api(_: str) -> list[dict[str, Any]]:
        return [ref]

    monkeypatch.setattr(importlib.import_module("release_acceptance"), "api", api)
    assert publisher.exact_tag("v0.1.0.dev2") is None
    ref["ref"] = "refs/tags/v0.1.0.dev2"
    assert publisher.exact_tag("v0.1.0.dev2") == target


def test_creation_restriction_fails_closed(publisher: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def api(_: str) -> list[dict[str, str | int]]:
        return [{"id": 28392532, "enforcement": "active"}]

    monkeypatch.setattr(publisher, "api", api)
    with pytest.raises(RuntimeError, match="owner-only tag creation"):
        publisher.check_tag_policy()


def test_missing_tag_immutability_fails_closed(publisher: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def api(endpoint: str) -> Any:
        if endpoint.endswith("28392533"):
            return {"enforcement": "disabled"}
        return []

    monkeypatch.setattr(publisher, "api", api)
    with pytest.raises(RuntimeError, match="immutability"):
        publisher.check_tag_policy()


def test_main_advancing_during_acceptance_prevents_publication(
    publisher: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sha = "a" * 40
    version = "0.1.0.dev3"
    for key, value in {
        "RELEASE_VERSION": version,
        "CANDIDATE_SHA": sha,
        "BUILD_RUN_ID": "42",
        "ARTIFACT_SHA256": "b" * 64,
        "ACCEPTANCE_RUN_ID": "43",
        "ACCEPTANCE_ARTIFACT_NAME": "pmp-release-acceptance-1",
        "ACCEPTANCE_ARTIFACT_SHA256": "c" * 64,
        "GITHUB_RUN_ID": "43",
    }.items():
        monkeypatch.setenv(key, value)

    def read_acceptance(*_: Any) -> tuple[dict[str, str], list[dict[str, Any]]]:
        return {"version": version}, []

    def release_for_tag(_: str) -> dict[str, bool]:
        return {"draft": True}

    def no_op(*_: Any) -> None:
        pass

    monkeypatch.setattr(publisher, "checked_trigger", lambda: {"head_sha": sha, "id": 42})
    monkeypatch.setattr(publisher, "read_acceptance", read_acceptance)
    monkeypatch.setattr(publisher, "release_for_tag", release_for_tag)
    monkeypatch.setattr(publisher, "verify_release", no_op)
    monkeypatch.setattr(publisher, "download_and_verify", no_op)
    monkeypatch.setattr(publisher, "exact_tag", no_op)
    monkeypatch.setattr(publisher, "check_tag_policy", lambda: None)

    def api(endpoint: str) -> dict[str, Any]:
        if endpoint.endswith(f"compare/{sha}...main"):
            return {"status": "ahead"}
        assert endpoint.endswith("git/ref/heads/main")
        return {"object": {"sha": "d" * 40}}

    def unexpected_mutation(*_: Any, **__: Any) -> None:
        pytest.fail("Superseded run attempted to publish")

    monkeypatch.setattr(publisher, "api", api)
    monkeypatch.setattr(publisher.subprocess, "run", unexpected_mutation)
    publisher.publish()
    assert "Superseded main CI; no release." in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["draft", "new", "skip", "stale", "collision"])
def test_select_only_verified_main_version(
    publisher: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str
) -> None:
    sha = "b" * 40
    version = "0.1.0.dev3" if mode == "new" else "0.1.0.dev2"
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    monkeypatch.setattr(publisher, "ROOT", tmp_path)
    monkeypatch.setattr(publisher, "checked_trigger", lambda: {"head_sha": sha, "id": 42, "run_attempt": 1})
    calls: list[dict[str, str]] = []

    def outputs(**values: str) -> None:
        calls.append(values)

    monkeypatch.setattr(publisher, "outputs", outputs)

    def api(endpoint: str) -> Any:
        if endpoint.endswith("git/ref/heads/main"):
            return {"object": {"sha": "c" * 40 if mode == "stale" else sha}}
        if "/pulls?" in endpoint:
            return [{"merged_at": "now", "merge_commit_sha": sha, "base": {"ref": "main"}}]
        raise AssertionError(endpoint)

    monkeypatch.setattr(publisher, "api", api)
    monkeypatch.setattr(publisher, "check_tag_policy", lambda: None)

    def artifact(run_id: str, name: str, target: Path) -> dict[str, Any]:
        assert mode != "stale" and run_id == "42" and name == f"pmp-software-{sha}-1"
        files = [f"pmp_toolkit-{version}{suffix}" for suffix in ("-py3-none-any.whl", ".tar.gz")]
        receipt = {
            "schema_version": 1,
            "source_commit": sha,
            "source_tree": "e" * 40,
            "workflow_run_id": 42,
            "workflow_run_attempt": 1,
            "build_version": version,
            "event": "push",
            "distributions": [
                {"filename": file, "bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()} for file in files
            ],
        }
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("build-receipt.json", json.dumps(receipt))
            for file in files:
                archive.writestr(file, b"x")
        return {"id": 55, "digest": "sha256:" + "d" * 64}

    monkeypatch.setattr(publisher, "artifact", artifact)

    def git_tree(endpoint: str) -> dict[str, dict[str, str]]:
        assert endpoint.endswith(f"/git/commits/{sha}")
        return {"tree": {"sha": "e" * 40}}

    monkeypatch.setattr(importlib.import_module("release_acceptance"), "api", git_tree)
    target_sha = "a" * 40 if mode == "collision" else sha
    release = (
        None
        if mode in {"new", "stale"}
        else {
            "id": 42,
            "draft": mode == "draft",
            "immutable": mode in {"skip", "collision"},
            "prerelease": True,
            "target_commitish": target_sha,
        }
    )
    ref = {"type": "commit", "sha": target_sha} if mode in {"skip", "collision"} else None

    def release_for_tag(_: str) -> dict[str, Any] | None:
        return release

    def exact_tag(_: str) -> dict[str, Any] | None:
        return ref

    monkeypatch.setattr(publisher, "release_for_tag", release_for_tag)
    monkeypatch.setattr(publisher, "exact_tag", exact_tag)
    if mode == "collision":
        with pytest.raises(RuntimeError, match="another commit"):
            publisher.select()
        assert not calls
        return
    if mode == "draft":
        with pytest.raises(RuntimeError, match="never replace"):
            publisher.select()
        assert not calls
        return
    publisher.select()
    assert len(calls) == 1
    assert calls[0]["mode"] == ("skip" if mode == "stale" else mode)
    if mode == "new":
        assert calls[0]["candidate_sha"] == sha
        assert calls[0]["artifact_sha256"] == "d" * 64
