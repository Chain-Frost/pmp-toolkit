"""Rehearse a standard candidate or publish it on a fresh, pinned owner dispatch."""

import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from release_acceptance import (
    REPO,
    api,
    artifact,
    exact_tag,
    read_acceptance,
    read_json,
    require,
    stage_software,
    trusted_main_ci,
)
from release_publish import ROOT, check_tag_policy, download_and_verify, release_for_tag, verify_release


def check_main(sha: str) -> None:
    require(api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] == sha, "Main moved")


def successful_run(run_id: str, sha: str, workflow: str, event: str) -> dict[str, Any]:
    require(bool(re.fullmatch("[0-9]+", run_id)), "Expected numeric run ID")
    run = api(f"repos/{REPO}/actions/runs/{run_id}")
    require(
        run["head_repository"]["full_name"] == REPO
        and run["head_sha"] == sha
        and run["head_branch"] == "main"
        and run["path"] == f".github/workflows/{workflow}.yml"
        and run["event"] == event
        and run["conclusion"] == "success"
        and run["status"] == "completed",
        "Untrusted run or stale approval",
    )
    return run


def approval(sha: str, tag: str) -> tuple[str, str, str, str]:
    owner = REPO.split("/")[0]
    require(
        os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
        and os.environ["GITHUB_ACTOR"] == os.environ["GITHUB_TRIGGERING_ACTOR"] == owner
        and os.environ["GITHUB_RUN_ATTEMPT"] == "1",
        "Fresh owner dispatch required",
    )
    inputs = read_json(Path(os.environ["GITHUB_EVENT_PATH"]))["inputs"]
    require(inputs["candidate_sha"] == sha and inputs["confirm_tag"] == tag, "Approval differs from checkout")
    run_id = inputs["acceptance_run"]
    run = successful_run(run_id, sha, "auto-publish", "workflow_run")
    return inputs["build_run"], run_id, str(run["run_attempt"]), inputs["acceptance_sha256"]


def verify_candidate(
    root: Path, sha: str, tag: str, build_id: str, run_id: str, attempt: str, digest: str
) -> dict[str, Any]:
    source = successful_run(build_id, sha, "ci", "push")
    name = f"pmp-software-{sha}-{source['run_attempt']}"
    (root / "receipts").mkdir()
    item = artifact(build_id, name, root / "software.zip")
    stage_software(root, source, item)
    build, _ = read_acceptance(
        root / "accepted", run_id, f"pmp-release-acceptance-{attempt}", sha, build_id, item["digest"][7:], digest
    )
    require(build == read_json(root / "receipts/build.json") and tag == f"v{build['version']}", "Build mismatch")
    check_main(sha)
    check_tag_policy()
    return build


def metadata(tag: str, sha: str) -> tuple[str, str]:
    title = f"PMP Toolkit {tag}"
    notes = (
        f"Standard release from {sha}. Windows 3.11 and 3.14 installed checks passed with Hydrology Datapack v1.2. "
        f"See https://github.com/{REPO}/blob/{sha}/docs/RELEASE_READINESS.md for scientific limits. "
        "Preliminary rainfall results require engineering review."
    )
    return title, notes


def publish(root: Path, tag: str, build: dict[str, Any]) -> None:
    sha = build["source_commit"]
    title, notes = metadata(tag, sha)
    release = release_for_tag(tag)
    if release is None:
        require(exact_tag(tag) is None, "Tag already exists")
        check_main(sha)
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                "--repo",
                REPO,
                "--target",
                sha,
                "--draft",
                "--title",
                title,
                "--notes",
                notes,
                *map(str, sorted((root / "stage").iterdir())),
            ],
            check=True,
        )
        release = release_for_tag(tag)
    if release is None:
        raise RuntimeError("Missing standard release")
    verify_release(release, build, prerelease=False)
    if release["draft"]:
        require(release["name"] == title and release["body"] == notes, "Draft metadata differs")
        download_and_verify(root / "before", tag, build)
        endpoint = f"repos/{REPO}/releases/{release['id']}"
        current = api(endpoint)
        verify_release(current, build, prerelease=False)
        require(current["draft"] and current["name"] == title and current["body"] == notes, "Draft changed")
        require(exact_tag(tag) is None, "Draft tag already exists")
        check_tag_policy()
        check_main(sha)
        subprocess.run(
            ["gh", "api", "--method", "PATCH", endpoint, "-F", "draft=false"], stdout=subprocess.DEVNULL, check=True
        )
        release = api(endpoint)
    verify_release(release, build, prerelease=False)
    require(release["name"] == title and release["body"] == notes, "Published metadata differs")
    ref = exact_tag(tag)
    require(
        not release["draft"]
        and release["immutable"]
        and release["published_at"]
        and ref is not None
        and ref["type"] == "commit"
        and ref["sha"] == sha,
        "Unexpected public release",
    )
    after = root / "after"
    download_and_verify(after, tag, build)
    subprocess.run(["gh", "release", "verify", tag, "--repo", REPO], check=True)
    for path in sorted(after.iterdir()):
        subprocess.run(["gh", "release", "verify-asset", tag, str(path), "--repo", REPO], check=True)


def main() -> None:
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main", "Main only")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    tag = f"v{version}"
    require(sha == os.environ["GITHUB_SHA"] and bool(re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}", tag)), "Invalid checkout")
    rehearsal = sys.argv[1:] == ["rehearse"]
    if rehearsal:
        source = trusted_main_ci()
        require(sha == source["head_sha"], "Wrong trigger")
        build_id = str(source["id"])
        run_id = os.environ["GITHUB_RUN_ID"]
        attempt = os.environ["GITHUB_RUN_ATTEMPT"]
        digest = os.environ["ACCEPTANCE_DIGEST"].removeprefix("sha256:")
    else:
        require(not sys.argv[1:], "Unexpected arguments")
        build_id, run_id, attempt, digest = approval(sha, tag)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build = verify_candidate(root, sha, tag, build_id, run_id, attempt, digest)
        if rehearsal:
            require(exact_tag(tag) is None and release_for_tag(tag) is None, "Already staged or tagged")
        else:
            publish(root, tag, build)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as report:
            print("Rehearsal passed" if rehearsal else "Publication verified", tag, file=report)
            for key, value in (
                ("candidate_sha", sha),
                ("build_run", build_id),
                ("acceptance_run", run_id),
                ("acceptance_sha256", digest),
                ("confirm_tag", tag),
                ("tree", build["source_tree"]),
            ):
                print(f"- {key} `{value}`", file=report)
            for item in build["release_files"]:
                print(f"- {item['filename']} `{item['sha256']}`", file=report)


if __name__ == "__main__":
    main()
