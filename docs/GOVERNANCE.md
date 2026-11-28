# Repository governance and local handoff

Initial documentation and licence may be committed directly to empty main as the bootstrap exception. All subsequent development should proceed through focused PRs with independent review. No scientific qualification or PyPI publishing on bootstrap.

## Comparison (read back 2026-11-28)
ryan-tools, pyrorb and ryan-culverts are public, default main, allow squash and auto-merge, disable merge commits and rebase, delete merged branches. PyRORB and ryan-culverts allow update-branch; ryan-tools does not. All have active main rulesets requiring PR, squash-only, review thread resolution, no branch deletion or force push, strict checks and owner PR-only bypass. PyRORB additionally requires linear history and extra approval for unattributed changes. ryan-tools and ryan-culverts protect v* tags; PyRORB currently has only the main ruleset. Their required status names differ, and must not be copied verbatim.

Current pmp-toolkit was created empty, public, main, all three merge modes on, auto-merge and auto-delete off, no rulesets. Connector can write files and issues but does not expose repository settings/ruleset/Actions variable mutations. Local owner action required (#22).

## Target settings (proposed common style, owner verify)
- Keep public repo and default branch main; enable issues/projects; disable wiki unless needed; description: Australian probable maximum precipitation assessment and design rainfall toolkit.
- Enable squash only, auto-merge, branch auto-delete and update-branch; PR title as squash title consistent with PyRORB.
- Main ruleset active, default/main only: deletion and non-fast-forward protection, linear history, PR required, squash only, review conversations resolved, owner PR-only bypass consistent with existing repos; verify extra-approval setting and independent review practice. Zero mandatory approvals is consistent with owner-operated reference repos, but scientific PRs require recorded independent review.
- Require strict actual PMP CI checks after workflow is created and observed green, not unrelated copied contexts; no stale/unavailable check. Do not lock the bootstrap branch before workflow exists.
- Prefer small hosted Python 3.11 PR quality lane; 3.14 and full wheel checks on integration/release; explicit local 3.11/3.14 checks. Name checks stably; use least privileges and pinned actions where feasible.
- Protect release tags v* before publication: prohibit deletion, force push and updates, require actual release checks, narrowly scoped bypass. Set PYPI_PUBLISH_ENABLED=false if publishing infrastructure is introduced; no PyPI trusted publisher, release upload or workflow activation before explicit owner approval.
- Use Sustainable Use License 1.0 copied verbatim from PyRORB. Third-party data remains separately licensed.
- Keep credentials, restricted references, real project inputs, private logs and data out of Git, CI and builds.

## Local agent assignment
1. Re-read GitHub settings and rulesets for ryan-tools, pyrorb and ryan-culverts and the target; save a redacted before/after comparison. Implement the target merge options and rulesets using authenticated GitHub CLI/API or UI, with owner review of differences. Establish CI under #2 before requiring its observed status checks. Verify API readback and rules enforcement. Keep publication disabled; do not touch source repositories.
2. Locate user-held PMP archive outside repo. Inventory without executing contents; safely extract to a private directory (guard against traversal/symlinks, macros/executables); hash each member; inspect copyright/README/acquisition terms including nested files. Review official BoM copyright and dataset-specific terms. Distinguish personal/internal, commercial, cloud access, adaptation and redistribution rights. Hold unknown items. Do not upload raw or derived restricted material or private metadata into this public repository. If authorised, retain locally or private storage with appropriately limited access. Return redacted item-level admission decisions and unresolved permissions to #3/#22.
3. Record exact operations, check names, readbacks, local validation and blockers; do not close #22 until verified. No software release/publishing. No reference redistribution until item-specific admission. Any approved original copy must preserve original bytes and notices. Separately qualify prepared numerical JSON resources for public redistribution, preserve their provenance and applicable data terms, and keep them outside the software licence.

