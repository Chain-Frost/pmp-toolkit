"""Synthetic publication boundary controls; never contact GitHub."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / ".github" / "scripts"


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(SCRIPTS))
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


@pytest.mark.parametrize("defect", ["wrong_target", "wrong_tag", "stable", "extra", "missing", "digest", "size", "state"])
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
    monkeypatch.setattr(publisher, "api", lambda _: [{"ref": "refs/tags/v0.1.0.dev20", "object": target}])
    assert publisher.exact_tag("v0.1.0.dev2") is None
    monkeypatch.setattr(publisher, "api", lambda _: [{"ref": "refs/tags/v0.1.0.dev2", "object": target}])
    assert publisher.exact_tag("v0.1.0.dev2") == target


def test_creation_restriction_fails_closed(publisher: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(publisher, "api", lambda _: [{"id": 28392532, "enforcement": "active"}])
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
