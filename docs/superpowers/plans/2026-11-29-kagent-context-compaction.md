# kagent Context Compaction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the upstream-generated `kagent-default` Harness with a tracked one that enables tail-retention compaction, so long chats stay under Halogen's 200,000-token limit.

**Architecture:** The upstream kagent chart 1.0.1 hardcodes `spec.kagent: {}` and only exposes an on/off flag per Harness adapter. Turn off just the `kagent` adapter in the values overlay and render an equivalent Harness from `charts/kagent-stack/templates/`, adding `spec.kagent.compaction`. Codex and Claude Harnesses stay upstream-managed.

**Tech Stack:** Helm chart `charts/kagent-stack` (upstream subchart `kagent` 1.0.1), Argo CD `Application kagent`, kagent CRD `api.kagent.dev/v1alpha3 Harness`, `kubectl` client-side dry-run.

**Spec:** `docs/superpowers/specs/2026-11-29-kagent-context-compaction-design.md`

## Global Constraints

- Feature branch only; never push to `main`; DCO sign-off on every commit.
- No live cluster mutations: no `kubectl apply` without `--dry-run=client --validate=false`, no Argo sync, no restart.
- No inline secrets; no `syncPolicy`, CRD Application, PVC, finalizer or Tailscale changes.
- `targetRevision: main` stays unchanged on all git values sources.
- Compaction values verbatim: `tokenThreshold: 120000`, `eventRetentionSize: 10`.
- Snapshot location verbatim: `s3://ate-snapshots/kagent/`; worker pool verbatim: `kagent-default`.

## Review Focus

- Duplicate `kagent-default` Harness: exactly one must exist in the rendered manifests — pinned by Task 1's rendered-name count.
- Missing compaction: the single `kagent-default` Harness must contain `tokenThreshold: 120000` and `eventRetentionSize: 10` — pinned by Task 1's grep assertions.
- Collateral damage to Codex/Claude Harnesses: both must still render with their original empty runtime specs — pinned by Task 1's rendered-spec check.
- Lost upstream spec fields: `workerPoolRef.name` and `snapshotPolicy.location` must survive the replacement — pinned by Task 1's grep assertions.
- Diff scope creep: only the design doc, plan, values overlay, new template and PR body may change — pinned by Task 2's changed-file list.

---

### Task 1: Replace the kagent-default Harness

**Files:**
- Modify: `apps/platform/values/kagent.yaml` (`kagent.harnesses.kagent.enabled`)
- Create: `charts/kagent-stack/templates/harnesses.yaml`

**Interfaces:**
- Consumes: upstream chart value `kagent.harnesses.kagent.enabled` and `harnesses.snapshotLocation` from `apps/platform/values/kagent.yaml`.
- Produces: one `Harness api.kagent.dev/v1alpha3` named `kagent-default` in namespace `kagent` with `spec.kagent.compaction.tokenThreshold: 120000` and `spec.kagent.compaction.eventRetentionSize: 10`.

- [ ] **Step 1: Write the failing check**

Run:

```bash
helm dependency build charts/kagent-stack >/dev/null
helm template kagent charts/kagent-stack -f apps/platform/values/kagent.yaml > /tmp/opencode/kagent-compaction-rendered.yaml
grep -q 'tokenThreshold: 120000' /tmp/opencode/kagent-compaction-rendered.yaml
```

Expected: exit 1 — the rendered chart has no compaction.

- [ ] **Step 2: Disable only the upstream kagent Harness**

In `apps/platform/values/kagent.yaml`, under `kagent.harnesses`, change `kagent.enabled: true` to `kagent.enabled: false`. Leave `codex.enabled`, `claude.enabled` and `snapshotLocation` unchanged.

- [ ] **Step 3: Add the tracked Harness template**

Create `charts/kagent-stack/templates/harnesses.yaml` with exactly:

```yaml
apiVersion: api.kagent.dev/v1alpha3
kind: Harness
metadata:
  name: kagent-default
  namespace: kagent
  labels:
    app.kubernetes.io/name: kagent-stack
    app.kubernetes.io/managed-by: Helm
    app.kubernetes.io/part-of: kagent
spec:
  kagent:
    compaction:
      tokenThreshold: 120000
      eventRetentionSize: 10
  substrate:
    workerPoolRef:
      name: kagent-default
    snapshotPolicy:
      location: s3://ate-snapshots/kagent/
```

- [ ] **Step 4: Verify the render**

Run:

```bash
helm template kagent charts/kagent-stack -f apps/platform/values/kagent.yaml > /tmp/opencode/kagent-compaction-rendered.yaml
python3 - <<'PY'
import re
text = open('/tmp/opencode/kagent-compaction-rendered.yaml').read()
docs = [d for d in text.split('\n---\n') if '\nkind: Harness\n' in d]
names = [re.search(r'\n  name: (\S+)', d).group(1) for d in docs]
assert sorted(names) == ['claude-default', 'codex-default', 'kagent-default'], names
kagent = [d for d in docs if '\n  name: kagent-default\n' in d][0]
assert 'tokenThreshold: 120000' in kagent
assert 'eventRetentionSize: 10' in kagent
assert 'workerPoolRef:\n      name: kagent-default' in kagent
assert 'location: s3://ate-snapshots/kagent/' in kagent
assert '  kagent: {}\n' not in kagent
for d in docs:
    if 'name: codex-default' in d:
        assert '  codex: {}\n' in d
    if 'name: claude-default' in d:
        assert '  claude: {}\n' in d
print('render ok: one compacting kagent Harness, codex/claude unchanged')
PY
```

Expected: `render ok: one compacting kagent Harness, codex/claude unchanged`.

- [ ] **Step 5: Client-side YAML check**

Run: `kubectl apply --dry-run=client --validate=false -f /tmp/opencode/kagent-compaction-rendered.yaml`

Expected: no parse errors; `harness.api.kagent.dev/kagent-default configured (dry run)`.

- [ ] **Step 6: Commit**

```bash
git add apps/platform/values/kagent.yaml charts/kagent-stack/templates/harnesses.yaml
git commit -s -m "fix(kagent): compact long sessions before Halogen context limit"
```

### Task 2: Final checks and draft PR

**Files:** none (branch checks + PR).

- [ ] **Step 1: Run checks**

Run: `git diff --check`; `pre-commit run --all-files` if installed (rerun until clean; if absent, check changed files for EOF newline, trailing whitespace and conflict markers); `python3 jetson-exporter/test_probe_version.py`; `(cd npu-device-plugin && go test ./...)`; `git status --short`; `git log --oneline origin/main..HEAD`.

Expected: no whitespace errors; `ok`; `[no test files]`; only intended files changed.

- [ ] **Step 2: Push and open a draft PR**

Push `fix/kagent-context-compaction`. PR body must explain: the 200k Halogen limit and the single-session 400 evidence, why the fix is on the Harness rather than ModelConfig/Halogen, that only the kagent Harness is replaced while Codex/Claude stay upstream-managed, the exact compaction values, and that a human must sync the `kagent` Argo Application after merge and start a fresh chat for any already-oversized session.

- [ ] **Step 3: Confirm**

Run: `gh pr view <number> --json state,isDraft,url,headRefName`

Expected: open draft on `fix/kagent-context-compaction`.

## Self-Review

- Spec coverage: values flag + tracked Harness -> Task 1; verification and PR handoff -> Task 2; non-goals (no Halogen/Secret/syncPolicy changes) pinned by Review Focus and diff-scope check.
- Proportion: plan is shorter than the YAML it produces plus PR text; no transcripts.
- Review focus items each pinned by a rendered-manifest assertion or diff check.
