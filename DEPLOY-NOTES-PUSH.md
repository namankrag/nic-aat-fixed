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
