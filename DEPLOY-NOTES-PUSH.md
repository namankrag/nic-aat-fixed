# Deploy — Push BLOCKED: GitHub repo cannot be created via connector

Date: 2026-12-11. Step 1 of NIC v2 deploy (create private repo + push fixed copy).

## What was verified
- GitHub connected, authenticated as **namankrag** (Naman Kumar Agrawal, id 183130276) — confirmed via `get_me`.
- Fixed copy at `~/workspace/nic-project/v2/fixed-copy/` is at commit `52509e0` ("Deploy prep: runbook + D3 notes"), clean tree.

## Blocker
- `create_repository` (name `nic-aat-fixed`, private, no README init) failed **twice** with:
  `failed to create repository: POST https://glb-api.service.gc-cus-02.github.net/user/repos: 403 Resource not accessible by integration []`
  Tried both `auto_init` and schema-correct `autoInit` params — same 403.
- `search_repositories` confirms `nic-aat-fixed` does **not** exist under namankrag.
- Per the GitHub connector doc, GitHub App user tokens have no OAuth scopes to upgrade; access is the overlap of user permissions, App permissions, and repository selection. The connected integration lacks repository-creation permission.

## What was NOT done
- No repo created, nothing pushed, no files changed in the fixed copy.
- No alternative auth flow started (no `gh auth login`, no PATs, no device auth) — forbidden by the task.

## Needed to unblock
The empty private repo must be created outside the connector — e.g. the parent agent creates `namankrag/nic-aat-fixed` (private, no README) via github.com in the live browser, or Naman creates it himself. Once it exists and is confirmed empty, re-run steps 3–7 of the deploy task (confirm empty via list_commits/list_branches, build manifest, push-files, verify, record sync record).

---

## Push SUCCEEDED — 2026-12-11

- Repo: https://github.com/namankrag/nic-aat-fixed (private, created via browser; empty at push time — confirmed twice via list_commits "409 Git Repository is empty", rechecked immediately before push)
- Branch: `main`. Commit: `493f9bf7fc512e959b157e645ed26be3dd08a421`
- Message: "NIC AAT fixed copy: Waves 1-3 (PDF crash, shared-state, form, Step, FE budget, verdict gating, UI/UX, precision, cleanup, a11y) + Render deploy files"
- Files pushed: 42 (manifest `~/workspace/nic-project/v2/push-manifest.txt`, all UTF-8, 380,923 bytes). Excluded: 7 PNG screenshots (shots/, verify-shots-w3-1/) — push_files rejects non-UTF-8 content.
- Provider init note: GitHub created an "Initial commit" `bb30f47865e650b9d7eb5232487dd63c63a04c12` with an EMPTY README.md; the snapshot's README.md replaced it (verified: README.md on main is the NIC Lab README). Snapshot commit is the head.
- Verification (get_file_contents on main): README.md, app.py, Dockerfile, render.yaml, requirements.txt all present with correct content. list_commits confirms head = 493f9bf7 with the exact message, author namankrag.
- Sync record: `~/workspace/nic-project/v2/fixed-copy.muse-github-snapshot-sync.json` (sibling of source dir, NOT inside it) — 1 entry, 42 paths.
- Next step: Render deploy from this repo (see DEPLOY-RUNBOOK.md).
