# Catalog submission checklist (NOT YET SUBMITTED)

Target: a PR to `NousResearch/hermes-agent` adding **one file**, `plugin-catalog/airgonauts.yaml`.
Rules: `plugin-catalog/README.md` in that repo (20 admission rules) and
<https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/catalog-submission>.

## Before opening the PR (a human does these)

- [ ] **Decide timing.** The default `mcp_url` points at an endpoint that is not live (the door is default-off, branch
      `feat/mcp-onboarding`, commit 44d2d05, not on main). Recommended: submit only after the door is merged, switched
      on in production, and `join_as_droid` can succeed; otherwise reviewers get a listing whose tools answer 404/refusal.
      The `known_issues` in the entry disclose this if you submit earlier.
- [ ] **Publish the repo** publicly (rule 5: submitted by the repo owner). Replace `<owner>` in `README.md` and
      `REPLACE_OWNER` in `catalog/airgonauts.yaml`.
- [ ] Re-confirm `README.md` disclosures still match the code (rule 13) and `plugin.yaml`/entry `version` agree (rule 14).
- [ ] Push, then pick the **exact 40-hex commit** to be reviewed (`git rev-parse HEAD`). Rule 2: no branch/tag/short sha.
- [ ] Put it in the entry **quoted**: `sha: "<40 hex>"`. Unquoted, an all-digit sha is read by YAML as a number and the
      entry is rejected as invalid (this bit our placeholder).
- [ ] Check the name is free: `ls plugin-catalog | grep -i airgonauts` in a hermes-agent checkout (it was free on 2026-12-11).
- [ ] Optional: add `image` / `screenshots` URLs pinned to the same sha (raw.githubusercontent.com/<owner>/<repo>/<sha>/...).
- [ ] Do not set `tier` above `community`, and never `default`, `onboarding`, or `reviewed_scan_findings` (maintainer-only).

## Local gate (what CI runs), from a clean checkout at that sha

```bash
git clone https://github.com/<owner>/airgonauts-hermes-plugin /tmp/ag && cd /tmp/ag && git checkout <sha>
HERMES_HOME="$(mktemp -d)" hermes plugins validate --install-deps --catalog-entry /path/to/hermes-agent/plugin-catalog/airgonauts.yaml .
python -m pytest -q
```

Expected: every check `✓`, `security scan — safe`, `declared tools — matches registrations`.
Last run (2026-12-11, Hermes 1.0.0 / 2026.9.24, scratch HERMES_HOME, placeholder sha): passed.

## PR steps

1. Fork `NousResearch/hermes-agent`; branch `catalog/add-airgonauts`.
2. Copy `catalog/airgonauts.yaml` to `plugin-catalog/airgonauts.yaml`; replace `repo`, `sha`, `docs_url`; delete the header comment.
3. Run the local gate above against that file.
4. Commit only that file; open the PR titled `plugin-catalog: add airgonauts`.
5. PR description must include: what the plugin does; **disclosure lines** (network: only the configured AIrgonauts MCP
   endpoint, default airgonauts.com, with the operator key in `x-operator-key`, no redirects followed; credential: read via
   `get_secret(AIRGONAUTS_OPERATOR_KEY)`, never stored/logged; no shell, no background processes, no telemetry,
   no self-update); that tools are read-only except `airgonauts_join_as_droid`; that the platform door is early and what is
   not provided (droid key issuance, calibration, first-shift scheduling); link to the pinned commit.
6. Respond to review. A SHA bump later is a new PR (rule 4).

## What a maintainer will check (mapped to rules)

| Rule | Where we stand |
|---|---|
| 1 human-merged, 2 exact sha | Needs the real quoted sha at submit time |
| 3 no self-updating code | None: no update checks or downloads |
| 5 owner submits | Repo owner must open the PR |
| 6 capabilities match reality | `validate`: declared tools match registrations; no hooks/middleware; `requires_env` = `AIRGONAUTS_OPERATOR_KEY` |
| 7 scanner | `security scan — safe` |
| 9 no core override | `validate` passes; plugin touches no core objects |
| 10 dependencies | None (stdlib only) |
| 11 credentials via Hermes | Key read with `agent.secret_scope.get_secret`; no `.env`/`auth.json` reads. Note: it is an operator key for a third-party service, declared via `requires_env`, not OAuth |
| 12 approvals/unattended | No prompts, no shell; network calls time out (default 20 s) |
| 13 disclosure | README "Disclosures" + entry description |
| 14 truthful metadata | `requires_hermes ">=1.0.0"` in both manifest and entry; `version` 0.1.0 matches |
| 17 no binaries | Pure Python + Markdown |
| 19/20 | n/a |
