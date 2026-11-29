# kagent context compaction — design

## Intent

Long `local-halogen-admin` chats grow until their prompt exceeds Halogen's hard 200,000-token limit (`HALOGEN_CTX=200000`), after which the next turn returns `OpenAI API error: 400 Bad Request`. The kagent Harness `kagent-default` currently has `spec.kagent: {}` and reports `context compaction not configured`. Enable compaction so sessions stay bounded without manual intervention.

## Goals

- Keep both agents on the `kagent-default` Harness within Halogen's context window as conversations grow.
- Keep the change in GitOps: tracked chart template + values overlay, no live-only patches.
- Leave Codex and Claude Harnesses upstream-managed and unchanged.

## Non-goals / anti-goals

- Do not raise `HALOGEN_CTX` or change KV pool sizing; the 400 is correct enforcement of a fixed memory budget.
- Do not add a new Secret, egress rule, provider, or `syncPolicy` change.
- Do not rewrite or delete existing chat sessions; an already-oversized session may still need a fresh chat.

## Constraints

- Upstream kagent chart 1.0.1 hardcodes `spec.kagent: {}` in `templates/harnesses.yaml` and exposes only on/off flags per adapter (`kagent.harnesses.kagent.enabled`). It has no compaction values knob.
- Compaction is a Harness `spec.kagent.compaction` setting; neither ModelConfig nor AgentTemplate can enable it. The live CRD accepts `tokenThreshold`, `eventRetentionSize`, `compactionInterval`, and `overlapSize`.
- Repo rules: feature branch, DCO commits, PR only; a human syncs Argo CD after merge.

## Approaches considered

1. **Tracked Harness (chosen).** Set `kagent.harnesses.kagent.enabled: false` in `apps/platform/values/kagent.yaml` and add `charts/kagent-stack/templates/harnesses.yaml` recreating `kagent-default` with compaction. Codex/Claude flags stay true. Smallest diff, fully tracked, survives chart upgrades of the other adapters.
2. **Patch upstream Harness in place.** Argo CD post-render patch or `ignoreDifferences`. Avoids taking ownership but is brittle against chart upgrades and harder to attribute in GitOps.
3. **Live-only `kubectl patch`.** Rejected: not tracked, drifts on next sync.
4. **Raise Halogen context.** Rejected: fixes the symptom by spending memory that is not available.

## Design

- `apps/platform/values/kagent.yaml`: under `kagent.harnesses`, change `kagent.enabled` from `true` to `false`; leave `codex` and `claude` enabled and `snapshotLocation` unchanged.
- New `charts/kagent-stack/templates/harnesses.yaml`: one `Harness` named `kagent-default` in namespace `kagent`, preserving the upstream spec (`substrate.workerPoolRef.name: kagent-default`, `substrate.snapshotPolicy.location: s3://ate-snapshots/kagent/`) and adding:

  ```yaml
  spec:
    kagent:
      compaction:
        tokenThreshold: 120000
        eventRetentionSize: 10
  ```

- Tail retention only. 120,000 leaves ~80,000 tokens of headroom under the 200,000 limit for tool schemas and generated output; keeping the 10 most recent events uncompacted preserves immediate context. The agent's own ModelConfig is the summarizer, so no new credentials or egress paths are needed.
- No sliding window: it summarizing every N invocations adds work without solving the token-limit failure on its own.
- Verification: `helm template kagent charts/kagent-stack -f apps/platform/values/kagent.yaml` must show exactly one `kagent-default` Harness with compaction and unchanged Codex/Claude Harnesses; client-side dry-run on the rendered manifests; `git diff --check`; relevant repo tests.

## Left to the builder

- Implement the two file changes, verify, commit signed off, push a feature branch, and open a PR.
- PR body must state that a human syncs the `kagent` Argo Application after merge and should start a fresh chat for any already-oversized session.
