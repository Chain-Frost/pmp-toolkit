"""Verify and publish standard builds from approved main merges or recovery pins."""

import json
import os
import re
import subprocess
import sys
import tempfile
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
from release_publish import (
    ROOT,
    approval_file,
    approval_parent,
    approved_merge,
    check_tag_policy,
    download_and_verify,
    release_for_tag,
    release_version,
    verify_release,
)


def check_main(sha: str) -> None:
    require(api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] == sha, "Main moved")


def completed_run(run_id: str, sha: str, workflow: str, event: str) -> dict[str, Any]:
    require(bool(re.fullmatch("[0-9]+", run_id)), "Expected numeric run ID")
    run = api(f"repos/{REPO}/actions/runs/{run_id}")
    require(
        run["head_repository"]["full_name"] == REPO
        and run["head_sha"] == sha
        and run["head_branch"] == "main"
        and run["path"] == f".github/workflows/{workflow}.yml"
        and run["event"] == event
        and run["status"] == "completed",
        "Untrusted run or stale approval",
    )
    return run


def successful_run(run_id: str, sha: str, workflow: str, event: str) -> dict[str, Any]:
    run = completed_run(run_id, sha, workflow, event)
    require(run["conclusion"] == "success", "Unsuccessful workflow")
    return run


def accepted_attempt(run_id: str, sha: str, digest: str) -> str:
    """Recovery pins the successful acceptance attempt even if publication later failed."""
    run = completed_run(run_id, sha, "auto-publish", "workflow_run")
    require(run["conclusion"] in {"success", "failure", "cancelled", "timed_out"}, "Unexpected release outcome")
    endpoint = f"repos/{REPO}/actions/runs/{run_id}"
    artifacts = api(f"{endpoint}/artifacts?per_page=100")["artifacts"]
    matches = [item for item in artifacts if not item["expired"] and item["digest"] == f"sha256:{digest}"]
    require(len(matches) == 1, "Expected exactly one matching acceptance ZIP")
    attempt = acceptance_attempt(matches[0]["name"], int(run["run_attempt"]))
    jobs = api(f"{endpoint}/attempts/{attempt}/jobs?per_page=100")["jobs"]
    name = "acceptance / Hydrology Datapack v2 installed release acceptance (Windows 3.11 and 3.14)"
    checks = [job for job in jobs if job["name"] == name]
    require(
        len(checks) == 1
        and checks[0]["head_sha"] == sha
        and str(checks[0]["run_attempt"]) == attempt
        and checks[0]["status"] == "completed"
        and checks[0]["conclusion"] == "success",
        "Expected successful Windows acceptance for the exact artifact attempt",
    )
    return attempt


def acceptance_attempt(name: str, latest: int) -> str:
    match = re.fullmatch(r"pmp-release-acceptance-([1-9][0-9]*)", name)
    if not match or int(match[1]) > latest:
        raise RuntimeError("Invalid acceptance attempt")
    return match[1]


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
    digest = inputs["acceptance_sha256"]
    return inputs["build_run"], run_id, accepted_attempt(run_id, sha, digest), digest


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    require(len(dict(pairs)) == len(pairs), "Duplicate approval field")
    return dict(pairs)


def recorded_approval(main_sha: str, tag: str) -> tuple[str, str, str, str, str]:
    """Revalidate the immutable owner decision in both the read and write jobs."""
    owner = REPO.split("/")[0]
    trigger = trusted_main_ci()
    require(
        trigger["head_sha"] == main_sha
        and os.environ["GITHUB_ACTOR"] == os.environ["GITHUB_TRIGGERING_ACTOR"] == owner,
        "Owner main CI required",
    )
    sha = approval_parent(main_sha, tag)
    if sha is None:
        raise RuntimeError("Expected a single approval change")
    fields = json.loads(approval_file(tag).read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    require(
        isinstance(fields, dict)
        and set(fields) == {"candidate_sha", "build_run", "acceptance_run", "acceptance_sha256", "confirm_tag"}
        and all(isinstance(value, str) for value in fields.values())
        and fields["candidate_sha"] == sha
        and fields["confirm_tag"] == tag
        and bool(re.fullmatch("[0-9a-f]{64}", fields["acceptance_sha256"])),
        "Approval differs from candidate or required schema",
    )
    prs = api(f"repos/{REPO}/commits/{main_sha}/pulls?per_page=100")
    (number,) = [pr["number"] for pr in prs if pr["merge_commit_sha"] == main_sha and pr["merged_at"]]
    pr = api(f"repos/{REPO}/pulls/{number}")
    require(
        pr["merged"]
        and pr["merge_commit_sha"] == main_sha
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == pr["head"]["repo"]["full_name"] == REPO
        and pr["user"]["login"] == pr["merged_by"]["login"] == owner
        and pr["changed_files"] == 1,
        "Expected an owner-authored and owner-merged approval PR",
    )
    run_id = fields["acceptance_run"]
    run = successful_run(run_id, sha, "auto-publish", "workflow_run")
    require(run["updated_at"] <= pr["merged_at"], "Approval predates the successful rehearsal")
    return sha, fields["build_run"], run_id, str(run["run_attempt"]), fields["acceptance_sha256"]


def verify_candidate(
    root: Path, sha: str, tag: str, build_id: str, run_id: str, attempt: str, digest: str, *, main_sha: str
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
    check_main(main_sha)
    check_tag_policy()
    return build


def metadata(tag: str, sha: str) -> tuple[str, str]:
    title = f"PMP Toolkit {tag}"
    notes = (
        f"Standard release from {sha}. Windows 3.11 and 3.14 installed checks passed with Hydrology Datapack v1.2. "
        f"See https://github.com/{REPO}/blob/{sha}/docs/RELEASE_READINESS.md for scientific limits. "
        "Preliminary rainfall results require engineering review."
    )
    # Preserve exact historical notes for verification and recovery of the cutover.
    if tag not in {"v0.1.0", "v0.1.1", "v0.1.2"}:
        wheel = f"pmp_toolkit-{tag[1:]}-py3-none-any.whl"
        url = f"https://github.com/{REPO}"
        notes += (
            f"\n\n[Download the wheel]({url}/releases/download/{tag}/{wheel})"
            f" · [Verified hashes]({url}/issues/1) · [Data installation]({url}/blob/{sha}/docs/DATAPACK.md)"
            "\n\nIn a fresh Python environment, verify the download before installing.\n\n```sh\n"
            f"gh release verify {tag} --repo {REPO}\n"
            f"gh release verify-asset {tag} {wheel} --repo {REPO}\n"
            f'python -m pip install "./{wheel}[gis,reports,models]"\n'
            "python -m pip check\npmp-toolkit --version\n```"
        )
    return title, notes


def publish(root: Path, tag: str, build: dict[str, Any], *, main_sha: str) -> None:
    sha = build["source_commit"]
    title, notes = metadata(tag, sha)
    release = release_for_tag(tag)
    if release is None:
        require(exact_tag(tag) is None, "Tag already exists")
        check_main(main_sha)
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
        check_main(main_sha)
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


def record_publication(tag: str, build: dict[str, Any], run_id: str, digest: str) -> None:
    url = f"https://github.com/{REPO}"
    body = [
        f"## [PMP Toolkit {tag}]({url}/releases/tag/{tag}) published and verified",
        "",
        f"Owner-merged commit `{build['source_commit']}`, tree `{build['source_tree']}`.",
        f"[Main build]({url}/actions/runs/{build['build_run_id']}) | "
        f"[Windows acceptance and publication]({url}/actions/runs/{run_id})",
        "",
        f"- Build ZIP {build['artifact_id']} SHA-256 `{build['artifact_sha256']}`",
        f"- Acceptance ZIP SHA-256 `{digest}`",
        "",
        "Verified immutable tag, release and four downloaded assets against the accepted build and attestations.",
        "Existing scientific limits remain in force. No engineering adoption or data publication.",
        "",
        "| Asset | Bytes | SHA-256 |",
        "|---|---:|---|",
    ]
    body.extend(f"| {item['filename']} | {item['bytes']} | `{item['sha256']}` |" for item in build["release_files"])
    subprocess.run(
        ["gh", "api", "--method", "POST", f"repos/{REPO}/issues/1/comments", "-f", "body=" + "\n".join(body)],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> None:
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main", "Main only")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    version = release_version(ROOT)
    tag = f"v{version}"
    require(sha == os.environ["GITHUB_SHA"] and bool(re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}", tag)), "Invalid checkout")
    main_sha = sha
    automatic = sys.argv[1:] == ["publish-merge"]
    rehearsal = sys.argv[1:] == ["rehearse"]
    checking_record = sys.argv[1:] == ["check-record"]
    if rehearsal or automatic:
        source = trusted_main_ci()
        require(sha == source["head_sha"], "Wrong trigger")
        if automatic:
            check_main(sha)
            require(approved_merge(sha), "Release opted out")
        build_id = str(source["id"])
        run_id = os.environ["GITHUB_RUN_ID"]
        attempt = os.environ["GITHUB_RUN_ATTEMPT"]
        if automatic:
            # Retrying only the write job reuses the successful acceptance job's artifact.
            attempt = acceptance_attempt(os.environ["ACCEPTANCE_NAME"], int(attempt))
        digest = os.environ["ACCEPTANCE_DIGEST"].removeprefix("sha256:")
    elif checking_record or sys.argv[1:] == ["publish-record"]:
        sha, build_id, run_id, attempt, digest = recorded_approval(main_sha, tag)
    else:
        require(not sys.argv[1:], "Unexpected arguments")
        build_id, run_id, attempt, digest = approval(sha, tag)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build = verify_candidate(root, sha, tag, build_id, run_id, attempt, digest, main_sha=main_sha)
        if rehearsal:
            require(exact_tag(tag) is None and release_for_tag(tag) is None, "Already staged or tagged")
        elif not checking_record:
            publish(root, tag, build, main_sha=main_sha)
            if automatic:
                record_publication(tag, build, run_id, digest)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as report:
            if main_sha != sha:
                print(f"Owner approval commit `{main_sha}`", file=report)
            print("Rehearsal passed" if rehearsal or checking_record else "Publication verified", tag, file=report)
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
