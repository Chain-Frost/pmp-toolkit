"""Select the release path and publish only verified development previews."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from release_acceptance import REPO, api, exact_tag, read_acceptance, require, trusted_main_ci, verify_file

ROOT = Path(__file__).resolve().parents[2]


def release_for_tag(tag: str) -> dict[str, Any] | None:
    pages = json.loads(
        subprocess.check_output(["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"])
    )
    matches = [release for page in pages for release in page if release["tag_name"] == tag]
    require(len(matches) <= 1, "Duplicate release")
    return matches[0] if matches else None


def check_tag_policy() -> None:
    rulesets = api(f"repos/{REPO}/rulesets?per_page=100")
    require(
        not any(rule["id"] == 28392532 and rule["enforcement"] == "active" for rule in rulesets),
        "Disable the owner-only tag creation ruleset 28392532; retain tag immutability",
    )
    rule = api(f"repos/{REPO}/rulesets/28392533")
    require(
        rule["enforcement"] == "active"
        and rule["target"] == "tag"
        and "refs/tags/v*" in rule["conditions"]["ref_name"]["include"]
        and not rule["conditions"]["ref_name"]["exclude"]
        and not rule.get("bypass_actors")
        and {"deletion", "non_fast_forward", "update"} <= {item["type"] for item in rule["rules"]},
        "Version tag immutability must remain active",
    )


def checked_trigger() -> dict[str, Any]:
    trigger = trusted_main_ci()
    checkout = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    require(checkout == trigger["head_sha"], "Checkout differs from successful main CI")
    return trigger


def outputs(**values: str) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        for key, value in values.items():
            stream.write(f"{key}={value}\n")


def release_version(root: Path) -> str:
    """Reproduce the build version from the checked-out first-parent history."""
    base = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    marker = root / ".github/release-base"
    if not marker.exists() or ".dev" in base:
        return base
    require(marker.read_text(encoding="utf-8").strip() == base, "Release base differs from pyproject")

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    require(git("rev-parse", "--is-shallow-repository") == "false", "Full history required")
    anchor = git("log", "--first-parent", "-1", "--format=%H", "--", ".github/release-base")
    require(bool(anchor), "Missing release base commit")
    distance = int(git("rev-list", "--first-parent", "--count", f"{anchor}..HEAD"))
    series, patch = base.rsplit(".", 1)
    return f"{series}.{int(patch) + distance}"


def stamp_version() -> None:
    """Only modify the disposable build checkout, before building either distribution."""
    path = ROOT / "pyproject.toml"
    version = release_version(ROOT)
    text, count = re.subn(r'^version = "[^"]+"', f'version = "{version}"', path.read_text(encoding="utf-8"), flags=re.M)
    require(count == 1 and tomllib.loads(text)["project"]["version"] == version, "Cannot stamp release version")
    path.write_text(text, encoding="utf-8")
    print(f"Building PMP Toolkit {version}")


def approved_merge(sha: str) -> bool:
    """The owner's protected main merge is the release decision."""
    prs = api(f"repos/{REPO}/commits/{sha}/pulls?per_page=100")
    (number,) = [
        pr["number"]
        for pr in prs
        if pr["merged_at"]
        and pr["merge_commit_sha"] == sha
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == REPO
    ]
    pr = api(f"repos/{REPO}/pulls/{number}")
    require(
        pr["merged"]
        and pr["merge_commit_sha"] == sha
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == REPO
        and pr["merged_by"]["login"] == REPO.split("/")[0],
        "Expected an owner-merged main PR",
    )
    message = api(f"repos/{REPO}/commits/{sha}")["commit"]["message"]
    return "[skip release]" not in message.casefold() and all(
        label["name"].casefold() != "skip-release" for label in pr["labels"]
    )


def select() -> None:
    source = checked_trigger()
    sha = source["head_sha"]
    if api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] != sha:
        print("Superseded main CI; no release.")
        outputs(mode="skip")
        return
    prs = api(f"repos/{REPO}/commits/{sha}/pulls?per_page=100")
    require(
        any(pr["merged_at"] and pr["merge_commit_sha"] == sha and pr["base"]["ref"] == "main" for pr in prs),
        "Only an integrated main PR may select a release",
    )
    version = release_version(ROOT)
    standard = bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", version))
    require(standard or bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}\.dev[0-9]+", version)), "Unexpected version")
    tag = f"v{version}"
    release = release_for_tag(tag)
    ref = exact_tag(tag)
    if release is not None and not release["draft"]:
        require(
            release["immutable"]
            and release["prerelease"] is (not standard)
            and ref is not None
            and ref["type"] == "commit",
            "Existing version is not the expected immutable release",
        )
        require(ref["sha"] == release["target_commitish"], "Published tag target differs")
        print(f"{tag} is already published; no replacement or replay.")
        outputs(mode="skip")
        return
    if standard and not approved_merge(sha):
        print("Release skipped by merge message or PR label.")
        outputs(mode="skip")
        return
    check_tag_policy()
    require(release is None and ref is None, "Version already staged or tagged; never replace it")
    run_id = str(source["id"])
    artifacts = api(f"repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")["artifacts"]
    name = f"pmp-software-{sha}-{source['run_attempt']}"
    (item,) = [record for record in artifacts if record["name"] == name and not record["expired"]]
    digest = item["digest"]
    require(bool(re.fullmatch(r"sha256:[0-9a-f]{64}", digest)), "Missing checked artifact digest")
    outputs(
        mode="standard" if standard else "new",
        version=version,
        candidate_sha=sha,
        build_run_id=run_id,
        artifact_sha256=digest[7:],
    )


def verify_release(release: dict[str, Any], build: dict[str, Any], *, prerelease: bool = True) -> None:
    require(
        release["tag_name"] == f"v{build['version']}"
        and release["target_commitish"] == build["source_commit"]
        and release["prerelease"] is prerelease,
        "Unexpected release identity",
    )
    assets = release["assets"]
    expected = {item["filename"]: (item["bytes"], f"sha256:{item['sha256']}") for item in build["release_files"]}
    actual = {item["name"]: (item["size"], item["digest"]) for item in assets if item["state"] == "uploaded"}
    require(len(assets) == len(expected) == 4 and actual == expected, "Release asset identities differ")


def download_and_verify(root: Path, tag: str, build: dict[str, Any]) -> None:
    subprocess.run(
        ["gh", "release", "download", tag, "--repo", REPO, "--pattern", "*", "--dir", str(root)],
        check=True,
    )
    require(
        {path.name for path in root.iterdir()} == {item["filename"] for item in build["release_files"]},
        "Unexpected downloaded asset inventory",
    )
    for item in build["release_files"]:
        verify_file(root / item["filename"], item["bytes"], item["sha256"])


def publish() -> None:
    source = checked_trigger()
    version = os.environ["RELEASE_VERSION"]
    sha = os.environ["CANDIDATE_SHA"]
    build_run = os.environ["BUILD_RUN_ID"]
    build_digest = os.environ["ARTIFACT_SHA256"]
    accepted_run = os.environ["ACCEPTANCE_RUN_ID"]
    accepted_name = os.environ["ACCEPTANCE_ARTIFACT_NAME"]
    accepted_digest = os.environ["ACCEPTANCE_ARTIFACT_SHA256"].removeprefix("sha256:")
    tag = f"v{version}"
    require(bool(re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}\.dev[0-9]+", tag)), "Invalid development tag")
    require(
        sha == source["head_sha"] and build_run == str(source["id"]) and accepted_run == os.environ["GITHUB_RUN_ID"],
        "New release must use this successful main build and acceptance job",
    )
    require(
        api(f"repos/{REPO}/compare/{sha}...main")["status"] in {"ahead", "identical"},
        "Selected candidate is not in main history",
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        build, _ = read_acceptance(
            root / "accepted", accepted_run, accepted_name, sha, build_run, build_digest, accepted_digest
        )
        require(build["version"] == version, "Accepted version differs")
        release = release_for_tag(tag)
        if release is None and api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] != source["head_sha"]:
            print("Superseded main CI; no release.")
            return
        require(release is not None, "No accepted draft")
        assert release is not None
        verify_release(release, build)
        download_and_verify(root / "before", tag, build)
        ref = exact_tag(tag)
        if ref is not None:
            require(ref["type"] == "commit" and ref["sha"] == sha, "Existing tag points elsewhere")
        if release["draft"]:
            check_tag_policy()
            if api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] != source["head_sha"]:
                print("Superseded main CI; no release.")
                return
            # Publishing the existing draft creates its tag at target_commitish if absent.
            subprocess.run(
                ["gh", "api", "--method", "PATCH", f"repos/{REPO}/releases/{release['id']}", "-F", "draft=false"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        published = api(f"repos/{REPO}/releases/{release['id']}")
        verify_release(published, build)
        ref = exact_tag(tag)
        require(
            not published["draft"]
            and published["immutable"]
            and bool(published["published_at"])
            and ref is not None
            and ref["type"] == "commit"
            and ref["sha"] == sha,
            "Publication did not produce the exact immutable tagged release",
        )
        download_and_verify(root / "after", tag, build)
    body = [
        f"## Automated publication — {tag}",
        "",
        f"Verified immutable GitHub prerelease: {published['html_url']}",
        f"Source and tag: {sha}",
        f"Original build: https://github.com/{REPO}/actions/runs/{build_run}",
        f"Installed acceptance: https://github.com/{REPO}/actions/runs/{accepted_run}",
        f"Publication: https://github.com/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']}",
        "All four exact assets were re-downloaded before and after publication; no rebuild or PyPI upload.",
        "Installed release checks do not establish new scientific qualification or engineering adoption.",
        "",
    ]
    body.extend(f"- {item['filename']}: {item['bytes']} bytes, {item['sha256']}" for item in build["release_files"])
    subprocess.run(
        ["gh", "api", "--method", "POST", f"repos/{REPO}/issues/1/comments", "-f", "body=" + "\n".join(body)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    print(f"Verified immutable prerelease: {published['html_url']}")


if __name__ == "__main__":
    if sys.argv[1:] == ["select"]:
        select()
    elif sys.argv[1:] == ["stamp"]:
        stamp_version()
    elif sys.argv[1:] == ["publish"]:
        publish()
    else:
        raise SystemExit("Expected select, stamp or publish")
