# ThinkingCap Heretic Halogen Swap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Point Halogen at the ThinkingCap-Heretic HGN pack in a new PVC subdirectory, leaving the stock pack in place for rollback and the model id unchanged.

**Architecture:** Three env values in `charts/halogen/values.yaml` (`HALOGEN_DOWNLOAD`, `HALOGEN_CHECKPOINT`, `HALOGEN_TOKENIZER`) move together into `/root/.ollama/thinkingcap-heretic/`; the 0.22.4 entrypoint fresh-downloads there on first start after a human sync. Docs (`AGENTS.md`, `README.md`) updated in the same PR.

**Tech Stack:** Helm (app-template 3.5.1), Argo CD Application `halogen` (manual sync), YAML.

**Spec:** `docs/superpowers/specs/2026-12-10-thinkingcap-heretic-design.md`

## Global Constraints

- Stack scope: `ai` only — no kagent, Application, or overlay changes.
- `HALOGEN_MODEL_ID` stays `halogen-qwen4-35b-a3b`; image stays `0.22.4`.
- No live-cluster mutation from the agent; a human syncs after merge.
- Commit signed off (`git commit -s`), subject scoped `feat(halogen):`.
- Stage explicit paths only (untracked `images/` is not ours — never `git add -A`).

## Review Focus

- Old checkpoint file still present at the stock path → entrypoint skips download and silently serves stock weights. Pinned by Task 1 Step 1 asserting the new checkpoint is in a different directory.
- `HALOGEN_TOKENIZER` not under `dirname(HALOGEN_CHECKPOINT)` → tokenizer not found after fresh download. Pinned by Task 1 Step 1.
- Vision tower / drafter-v2 absent in a fresh directory (0.22.4 qwen4a3 download plan lists checkpoint + n-gram only) → vision or speculative decode missing post-sync. Human check named in Task 2; not fixable in git.
- Second ~40 GB pack exceeding `ollama-data` (200Gi tracked) headroom alongside the 64 GiB cache cap → download fails at first start. Live inventory found 33G free; the orphaned 22G swift-qwen3.8 blob was deleted 2026-12-10 (54G free after). Human re-checks before sync in Task 2.
- Model-id drift → kagent provider breakage. Pinned by Task 1 Step 1 asserting the id is unchanged.

---

### Task 1: Halogen values swap + doc updates

**Files:**

- Modify: `charts/halogen/values.yaml:1-3,196-222,243`
- Modify: `apps/ai/values/ollama.yaml` (remove swift-qwen3.8 model; weights already deleted from PVC)
- Modify: `AGENTS.md:67` (LLM inference bullet)
- Modify: `README.md:322`
- Test: inline python YAML assertions (Step 1)

**Interfaces:**

- Consumes: spec decisions above (subdir `/root/.ollama/thinkingcap-heretic/`, repo `johnlockejrr/ThinkingCap-Qwen4-35B-A3B-Heretic-ht4-HGN`).
- Produces: env contract for Task 2 — `HALOGEN_CHECKPOINT=/root/.ollama/thinkingcap-heretic/qwen4-35b-a3b-ht4.hgn`, `HALOGEN_TOKENIZER=/root/.ollama/thinkingcap-heretic/tokenizer`, `HALOGEN_DOWNLOAD` = new repo, `HALOGEN_MODEL_ID=halogen-qwen4-35b-a3b`.

- [ ] **Step 1: Write the failing check**

```python
import yaml
cfg = dict((e['key'], e['value']) for e in yaml.safe_load(open('charts/halogen/values.yaml'))['config'])
assert cfg['HALOGEN_DOWNLOAD'] == 'johnlockejrr/ThinkingCap-Qwen4-35B-A3B-Heretic-ht4-HGN'
assert cfg['HALOGEN_CHECKPOINT'] == '/root/.ollama/thinkingcap-heretic/qwen4-35b-a3b-ht4.hgn'
assert cfg['HALOGEN_TOKENIZER'] == '/root/.ollama/thinkingcap-heretic/tokenizer'
assert cfg['HALOGEN_MODEL_ID'] == 'halogen-qwen4-35b-a3b'
print('ok')
```

- [ ] **Step 2: Run it, verify it fails**

Run: `python3 -c "<Step 1 code>"`
Expected: FAIL (AssertionError on current stock values).

- [ ] **Step 3: Edit `charts/halogen/values.yaml`**

Set the three env values per Interfaces; update adjacent comments (weights provenance, download writes `tokenizer/` under the new dir, rollback = flip back to stock paths). Fix the stale "150 GiB" PVC comment to 200Gi. Update `AGENTS.md:67` and `README.md:322` model sentences to the new repo/path, noting the stock pack retained for rollback.

- [ ] **Step 4: Run checks, verify pass**

Run: Step 1 command → `ok`; `git diff --check` → clean; if helm available: `helm dependency build charts/halogen && helm template charts/halogen -f apps/ai/values/halogen.yaml | grep -A2 -B2 thinkingcap` → new repo/path/tokenizer in rendered ConfigMap. (`kubectl apply --dry-run=client` does not apply to a values file.)

- [ ] **Step 5: Commit**

```bash
git add charts/halogen/values.yaml AGENTS.md README.md docs/superpowers/specs/2026-12-10-thinkingcap-heretic-design.md docs/superpowers/plans/2026-12-10-thinkingcap-heretic.md
git commit -s -m "feat(halogen): serve ThinkingCap-Heretic weights from side-by-side dir"
```

### Task 2: Push branch + open PR

**Files:** none (git/gh only)

**Interfaces:**

- Consumes: Task 1 commit on branch `feat/halogen-thinkingcap-heretic` based on `origin/main`.
- Produces: PR for human review/sync.

- [ ] **Step 1: Branch, push, PR**

```bash
git fetch origin && git checkout -b feat/halogen-thinkingcap-heretic origin/main
git push -u origin feat/halogen-thinkingcap-heretic
gh pr create --fill  # body must state: human must sync Argo CD after merge;
# first start downloads ~40GB into thinkingcap-heretic/ (long unready window);
# check PVC headroom, startup working-memory lines, vision/drafter presence;
# rollback = flip env back to stock paths, stock pack untouched.
```

- [ ] **Step 2: Report**

Report branch/PR, checks run with results, and the human post-merge steps. No cluster mutation.
