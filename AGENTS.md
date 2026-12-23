# AGENTS.md

This repository is the GitOps source of truth for a home k3s cluster (Turing Pi 2.5.2 ARM nodes, two Jetsons, and two amd64 Framework machines). `README.md` is the build narrative; this file is the current-state brief for agents. When they disagree, tracked manifests and values win — verify against the repo and say so in the PR if you find drift.

## Scope and source of truth

- `apps/**` is desired state: Argo CD `Application` objects in namespace `argocd`, grouped by `labels.stack` (`ai`, `games`, `gpu`, `home`, `monitoring`, `platform`, `servarr`).
- Most apps use a pinned chart plus a git values overlay (`$values/apps/<stack>/values/<app>.yaml`); git values sources use `targetRevision: main`, while upstream git chart sources can be pinned (as the Kubernetes MCP apps do). `apps/README.md` documents the layout.
- Values come in four shapes: external chart + git values, local chart + git values (`halogen`, `vllm`, `kagent`, `foundry`), inline `valuesObject` (device plugins, KubeRay, substrate), and mixed (`monitoring`). Match the app's existing shape.
- Sync policy is per-Application: exporters, garden-map, the NPU plugin, Ollama and llama.cpp have automated sync; Halogen, vLLM and Terraria set `automated.enabled: false` despite declaring prune/selfHeal; kagent, substrate, foundry and most servarr apps are manual. Do not enable `automated` without asking.
- `charts/` holds local Helm charts; `charts/foundry/charts/foundry-vtt/` is vendored upstream. Do not hand-edit vendored content without reason.
- `manifests/` holds bootstrap and ops resources applied directly with `kubectl`, not managed by Argo CD: Tailscale CRs, kube-vip, etcd backups, image updaters, CoreDNS config, cleaners.
- `grafana/` holds importable dashboard JSON; `jetson-exporter/` and `npu-device-plugin/` are standalone Python and Go projects with their own build workflows.
- Some state exists only in the live cluster (secrets, LoRA adapters, a service for `argocd-mcp`). Never invent a tracked equivalent; label it as live-only.
- Foundry's player roster — the `userMap` (Authentik email → Foundry user) and `adminUsers` list — lives in the `foundry-players` Secret, not in git values, so user emails stay out of the repo. It is operator-managed live state: change it by editing the Secret, not via a PR. `userMap` is `email=FoundryName` pairs split on `;`; repeating an email maps one identity to several users and the first is the join-page default. `adminUsers` is a comma-separated email allowlist. Both keys are required — the foundry-sso pod will not start without them.

## Non-negotiables

- Never push to `main` or to any branch named in `targetRevision` under `apps/**` (currently all git values sources use `main`). Work on a feature branch and open a PR. No force-push.
- No live cluster mutations from an agent session: no `kubectl apply`, Argo CD sync, rollout restart, or resource deletion. A human syncs after merge. Use client-side dry-runs for validation.
- Never inline secrets, tokens, or passwords in YAML or docs. Use pre-created Secrets such as `ollama-dummy-key`, `github-mcp-pat`, `ghcr-pull`, `synology-csi-client-info`, and the `kagent-postgres-*` refs. The literal password in `apps/platform/kagent-postgres.yaml` is legacy debt — do not copy it.
- `.opencode/`, `.claude/`, `.cursor/`, `.worktrees/`, and `files/` are gitignored. Use worktrees under `.worktrees/` and scratch files under `/tmp/opencode`; stage explicit paths and never run `git add -A`.
- Never commit `docs/superpowers/` (brainstorming/planning skill specs and plans). They are local scratch only (gitignored); put the rationale in the PR body instead.
- Do not co-schedule heavy work on `framework-desktop`: Halogen has 56Gi Guaranteed memory, one GPU, and locked weights. Do not scale the parked inference engines up without a human decision.
- Ask first before touching CRD Applications, `syncPolicy`, finalizers or `ignoreDifferences`, PVCs and storage classes, Tailscale ProxyClasses or connectors, etcd backup jobs, `manifests/`, or anything that deletes data.
- Keep PRs scoped to one stack where possible; unrelated cleanups make GitOps syncs harder to attribute and revert.

## Verify before you finish

- Run the checks relevant to what you changed, and report the commands and results:
  - `python3 jetson-exporter/test_probe_version.py` → prints `ok`.
  - `(cd npu-device-plugin && go test ./...)` → currently reports `[no test files]`; a build error is a failure.
  - `kubectl apply --dry-run=client --validate=false -f <changed.yaml>` → client-side YAML check only; never drop the dry-run flags.
  - `git diff --check` → no whitespace errors.
  - `pre-commit run --all-files` → config in `.pre-commit-config.yaml` (markdownlint, shellcheck, actionlint, shfmt, black/isort, Go hooks). Install `pre-commit`, `golangci-lint`, and `golang-golang-x-tools` first; hooks can rewrite files, so rerun until clean.
  - `git commit -s` → DCO sign-off. Commit subjects use scoped prefixes such as `feat(kagent):`, `fix(plex):`, `docs(agents):`.
- Markdown is checked with `.github/linters/.markdown-lint.yml` (long lines and duplicate headings are allowed); there is no YAML schema checker in CI.
- For Application changes, compare the rendered chart against the values overlay you edited; no CI job renders Helm templates.
- There is no Helm/Kubernetes lint job and no Go unit-test job in CI; validation is local plus review.
- The full apply is human-run after merge: `rg -l '^kind:\s*(Application|ApplicationSet)$' apps --glob '*.yaml' | xargs -r -n1 kubectl apply -f`. Do not run it from an agent session.

## Repo map

- `apps/` — Argo CD Applications by stack, with optional `values/` overlays.
- `charts/` — local Helm charts, including `halogen`, `kagent-stack`, `garden-map`, `foundry`, and the servarr family. Check each Application's `spec.source` before editing: several apps use external charts instead.
- `.github/` — reusable container build workflow, path-scoped Jetson/NPU image builds, linters config, and monthly Dependabot updates.
- `manifests/` — cluster bootstrap and operations applied outside Argo CD.
- `grafana/` — K3s, Jetson, and Halogen dashboard JSON.
- `jetson-exporter/` — Python Prometheus exporter with DaemonSet, Service, and ServiceMonitor.
- `npu-device-plugin/` — Go Rockchip NPU device plugin and privileged DaemonSet.
- `scripts/` — one-off operations scripts (Tailscale relay IP updater).
- `README.md`, `JETSON.md` — build narrative and Jetson flashing/kernel setup; useful history, not current-state authority.

## Cluster quick facts

- Control plane: `npu01`, `npu02` (Rockchip NPU nodes), plus `orinnx01` (Jetson) as the third etcd voter; `orinnx02` is another Jetson worker. `framework-desktop` has an AMD Radeon gfx1151 and 64 GB RAM; `framework-13-laptop` is the other amd64 worker.
- Static node addresses from README: `npu01.local` 192.168.0.41, `npu02.local` 192.168.0.44, `orinnx01.local` 192.168.0.15, `orinnx02.local` 192.168.0.14.
- The Kubernetes version is a live-only observation: no manifest pins it and README's node/version table predates the cluster. kube-vip provides the API VIP `10.0.0.253:6443`; there is no MetalLB.
- Tailscale is the ingress controller; hosts live under `*.tail79a5c8.ts.net`. `pin-*` ProxyClasses co-locate ingress proxies with backends: Halogen and kagent on `framework-desktop`, Plex/servarr on `framework-13-laptop`, Grafana on `orinnx01`, and Argo CD on `npu01`. There is one peer relay and a CronJob that updates its WAN IP.
- Device plugins are split by accelerator: NVIDIA for Jetsons, AMD/ROCm for `framework-desktop`, and the Rockchip plugin for the NPU nodes with toleration `npu=enabled:NoSchedule`.
- The Tailscale connector advertises `10.42.0.0/15`, `10.43.0.0/16`, `192.168.0.0/24` and `192.168.0.245/32`; CoreDNS forwards `ts.net` to the operator service.
- Longhorn is the default StorageClass (`defaultDataPath: /storage`, `-b 4096` mkfs, network policies disabled). Synology CSI classes are `synology-csi-nfs-retain/-delete` and `iscsi-retain`; SMB and `iscsi-delete` are disabled. Jetson Longhorn PVCs need the rebuilt `iscsi_tcp.ko` described in `JETSON.md`.
- etcd backups run as per-node CronJobs in `manifests/etcd-snapshot-backup.yaml` with seven-day retention. The restore procedure (k3s cluster reset) has never been rehearsed; treat it as human-only.

## LLM inference: Halogen (Qwen4)

- `halogen` is the inference engine. Application `apps/ai/halogen.yaml` with the local chart in `charts/halogen`, namespace `ollama`; one replica on `framework-desktop` using `ghcr.io/peonist-ai/halogen-flash-server`. Automated sync is disabled on its Application, so a human syncs it; the single GPU means Halogen and the parked engines can never run at once. Its native `/metrics` counts generated and prompt tokens mid-request, so the log-parsing inflight-exporter sidecar was removed — do not re-add it. Qwen4 drafts through a block drafter (`qwen4-35b-a3b-dflash2-mixed.hgn`) beside the draft head; the file ships in peonist's stock repo but not in the johnlockejrr finetune repo, so it does not auto-fetch here — copy it from peonist-ai/halogen-qwen4-35b-a3b-ht4; as of 2026-12-22 it has not been dropped on framework-desktop. Note also that the file alone is not enough: the draft head drafts alone unless `HALOGEN_DRAFTER=block` picks the block drafter. Sampling uses coupled Gumbel-Max draws: replies follow the same distribution, but a fixed seed gives different text than the older sampler (`HALOGEN_SAMPLED_GUMBEL=0` restores the old draws). Watch for regressions of a past Qwen4 crash (`joint_commit: segment N keep 0 outside [1, 1]`; clients see a 502) that struck concurrent sampled tool-calling sessions under load — the kagent path. Release history lives in the upstream repo's `CHANGELOG.md`; this brief records behavior, not versions.
- `HALOGEN_DOWNLOAD=johnlockejrr/AtomicChat-Qwen4-35B-A3B-Uncensored-ht4-HGN` (AtomicChat uncensored finetune, same HT4/pk16 layout as peonist's stock pack) fetches the checkpoint (18.4 GB), its 20.5 GB n-gram lookup table, the draft head and the vision tower onto the `ollama-data` PVC on first start (`HALOGEN_CHECKPOINT=/root/.ollama/atomicchat/qwen4-35b-a3b-ht4.hgn`). Picked over ThinkingCap-Heretic via johnlockejrr/benchmark-qwen4-halogen (96.2% vs 94.5% quality; benchmarks run on a DGX Spark via Basalt, so treat deltas as approximate). The stock peonist pack and the old ThinkingCap-Heretic pack (`/root/.ollama/thinkingcap-heretic/`) stay on the PVC for rollback — flip CHECKPOINT/TOKENIZER/DOWNLOAD back to revert; never change `HALOGEN_DOWNLOAD` alone while a same-named checkpoint exists, or the entrypoint skips the download. Three packs now share the 200 Gi PVC; pruning the old ones is a human decision. It serves the OpenAI-compatible API at `http://halogen.ollama.svc.cluster.local:8731/v1` (Tailscale host `halogen`), model id `halogen-qwen4-35b-a3b`. The kagent provider points at it. Vision is on via `HALOGEN_VISION_TOWER=1` (the tower file sits beside the checkpoint; the download plan does not fetch it into a fresh dir — copy from the stock pack if missing). The old swift-qwen3.8-27b GGUF was deleted from the PVC 2026-12-10 to make room for the second pack.
- Sizing for the 64 GB box (61.1 GiB MemTotal, 56 GiB GTT cap): 524,288-token context cap and KV pool (`HALOGEN_CTX` = pool; flash_serve requires pool ≥ ctx) at 16-bit KV (~24.7 KiB/position → ~12.3 GiB pool; `HALOGEN_KV8` reverted after showing no decode benefit at our context depths), ~18 GiB weights locked in RAM, 8.9 GiB working memory measured at `HALOGEN_MAX_TOK=32768`, ~39 GiB total and ~15-17 GiB host RAM left (15.4 GiB measured under the earlier 1M KV8 pool). Eight slots (env `HALOGEN_KV_SLOTS` unset to use upstream's default, which grows over releases; speculative decoding serves up to 64 sessions at once and only pays past 8 — `HALOGEN_SPEC_GROUP=4` keeps ≤4 speculating at a time, so raise both together on evidence of concurrent load); slots cost ~57 MB each, the pool is the memory knob; under memory pressure a long reply can end early with `finish_reason` `length` instead of waiting to start. Thinking is bounded (low effort, 8192-token cap) with `HALOGEN_THINK_PRESENCE_PENALTY=1.5` applied inside the think block only, for sampled requests that send no `presence_penalty` of their own. The server auto-lowers the pool at startup if the fit fails (`LOWERING THE POOL TO N` in the log) — check the startup `working memory` / `host memory left` lines after a version bump. One large session (e.g. a 332k prompt plus budget reserves ~348k positions) fills most of the pool; a second large session waits or evicts the least-recently-used conversation cold (the disk prompt cache mitigates). To go back: pool 1,048,576 + `HALOGEN_KV8=1`. Memory requests/limits are 56Gi Guaranteed.
- Model artifacts live on the `ollama-data` PVC at `/root/.ollama`. Do not resize the PVC or raise memory without checking the 56 GB GTT cap, and remember that GTT bypasses cgroup accounting so a pod memory limit alone will not stop a host OOM.
- Parked for rollback, not active: llama.cpp (`apps/ai/llamacpp/deployment.yaml` replicas 0; its `ggml-org/Qwen4-35B-A3B-GGUF:Q4_K_M` stayed on the PVC under `/root/.ollama/llamacpp` — it ran one slot at 524,288 context, 52Gi), `apps/ai/ollama.yaml` (replicaCount 0), and vLLM (automated sync disabled). `manifests/cleaners.yaml` prunes zero-replica Deployments nightly, so the llama-cpp Deployment is deleted until a human syncs its Application to re-enable it.

## In-cluster agents: kagent

- Deployed from `apps/platform/values/kagent.yaml` through the local `charts/kagent-stack` wrapper (upstream chart pulled from an OCI registry), namespace `kagent`; UI exposed as `kagent-ui` over Tailscale.
- Default provider is OpenAI-compatible pointing at Halogen `/v1`, key from `ollama-dummy-key`, model `halogen-qwen4-35b-a3b`. A gVisor worker pool `kagent-default` runs harnesses for kagent, Codex, and Claude; the database is CNPG with `kagent-postgres-*` Secrets and snapshots go to S3.
- `charts/kagent-stack/templates/agents.yaml` defines two agents: `local-halogen` (GitHub MCP only) and `local-halogen-admin` (Context7, GitHub, Kubernetes read-only, and Argo CD MCPs). Both use the `qwen4-35b-a3b` ModelConfig and literally hardcoded namespace `kagent`.
- `examples.enabled` (set in the overlay) ships the example **platform-agent** plus six specialist subagent templates (`platform-kubernetes`, `platform-helm`, `platform-istio`, `platform-argo-rollouts`, `platform-kubescape`, `platform-prometheus`) and the built-in skills surface: `kagent-builtin-prompts` carries the skills-usage prompt and `kagent-ui` advertises `KAGENT_UI_BUILTIN_SKILLS`. It required re-enabling `harnesses.kagent`; the tools-server Prometheus URL points at `monitoring-kube-prometheus-prometheus.grafana.svc.cluster.local:9090`, grafana's own datasource. `config.sessions.automaticRecovery` and `incrementalArtifactSaves` are on — the 1.1.0 features adopted 2026-12-22.
- Tooling is coupled: adding an MCP tool means updating the RemoteMCPServer, the AgentTemplate tool list, and the matching EgressPolicy together. Policies cover Halogen (`halogen.ollama.svc:8731`), `mcp.context7.com`, `api.githubcopilot.com`, `github.com`, the Kubernetes MCP and Argo CD MCP origins; missing egress is the usual reason a tool fails.
- PR-producing agent sessions must include the DCO sign-off in every commit message (blank line, then `Signed-off-by: Tyler Titsworth <titswortht@gmail.com>`); the GitHub MCP contents API has no sign-off flag, so the trailer must be part of the message text. Both systemPrompts in `agents.yaml` carry this instruction; a session only gets the updated template after a human syncs `kagent`.
- ModelConfigs are the base chatCompletions definition (7200s timeout, streaming) and a responses-API variant. The `:terse` LoRA alias was dropped; there is no Qwen4 adapter.
- Remote MCP servers use `STREAMABLE_HTTP` with a 30s timeout and `terminateOnClose`; GitHub auth comes from the `github-mcp-pat` Secret.
- Separate Applications provide Kubernetes MCP read-only and read-write access in namespace `kubernetes-mcp`; the read-write one has no ingress. Do not grant it to an agent without a human decision.
- CRD Applications (`kagent-crds`, `substrate-crds`, `substrate-atelet`, `substrate`) must sync before workloads; several use `ServerSideApply`.
- Live-only state, not in git: the (now unused) `:terse` LoRA adapter installed on the `ollama-data` PVC, the `argocd-mcp-server` Service, and the `github-mcp-pat` Secret. A fresh cluster will not have them automatically.

## Stale docs and traps

- README still describes the removed OpenCode app and chart, an old Tailscale `egress` ProxyGroup, and a stale node/version table; it also links to nonexistent `apps/longhorn-app.yaml` and `manifests/samba-shares.yaml`. `apps/README.md` still suggests a MetalLB LoadBalancer patch. Trust the manifests.
- `charts/servarr/sabnzbd/` and its restart schedule remain even though the Application was deleted. `charts/servarr/plex/values.yaml` pins Plex's nodeSelector to `framework-desktop`; the active Plex Application overrides both nodeSelector and Tailscale proxy-class to `framework-13-laptop`. The Application wins.
- `apps/ai/llama-cpp.yaml` has a finalizer string missing the `argocd.` prefix. Do not copy it into new Applications.
- Git values sources must stay on `targetRevision: main`; several past fixes were for pinned drift. Grafana is deliberately pinned rather than floating: a past upgrade across the alert-rule schema migration dropped `guid` values.
- Argo CD ImageUpdater CRs write digest changes back for garden-map, servarr and platform apps; check the updater before hand-editing those image tags.
- `charts/vllm/values.yaml` notes that ConfigMap key order must match the live object to avoid sync churn. The Jetson exporter image only rebuilds when its Dockerfile, `exporter.py`, or `requirements.txt` changes — changes to its helper scripts do not trigger a build.
- Dashboard JSON is imported into Grafana; editing a file here does not change the live dashboard until a human re-imports it.
- Authentik server (platform stack) runs one replica holding the RWO `authentik-media` Longhorn PVC, but the goauthentik chart defaults to `RollingUpdate 25%/25%`: any `rollout restart` or values-only change surges onto another control-plane node and wedges forever on `FailedAttachVolume` (2026-12-13: stuck >8 h after a 21:18 PST rollout restart; fixed by deleting the stale holder pod). The overlay now pins `server.deploymentStrategy.type: Recreate` — keep it, and watch for the same pattern on any single-replica app mounting an RWO PVC.
- Trawl (`charts/servarr/trawl`) replaced FlareSolverr in December 2026 — chart, Application, controller and ImageUpdater entry all renamed in place. Prowlarr's FlareSolverr proxy URL (`http://trawl.servarr.svc.cluster.local:8191`) is live-only state edited in Prowlarr's UI (Settings → Indexers), never in git. The dashboard is behind an Authentik reverse-proxy gate: `trawl-authentik` in `apps/platform/values/authentik.yaml` hijacks the `trawl.tail79a5c8.ts.net` host into `authentik-server:80` (upstream configured per-provider in Authentik's UI), and the chart's own Tailscale Ingress stays disabled in favor of the gate — same convention as bazarr's. Prowlarr talks to the ClusterIP Service directly and bypasses the wall. `/data` rides an emptyDir: metrics history survives restarts but not `Recreate` rollouts; mint a PVC if you want it to. Sized 2Gi request / 4Gi limit after a day-one OOM loop at 1Gi/2Gi — Camoufox plus tmpfs-charged `/dev/shm` blow through a 2Gi cgroup limit under load.

- Applications that pin an upstream chart version directly (`substrate*`, `kagent-crds`) bake the pin into the Application object itself. After merging a PR that changes those `targetRevision`s, re-apply the manifests (`rg -l '^kind:\s*(Application|ApplicationSet)$' apps --glob '*.yaml' | xargs -r -n1 kubectl apply -f`) *before* syncing, or Argo keeps rendering the previous pin. 2026-12-22: PR #240 merged and synced, but Substrate workloads stayed on v1.0.0 images because the Application manifests were never re-applied; the kagent stack updated itself only because its pin lives in git (`Chart.yaml` via the path source). It bit twice on upgrade day: the same silent skip recurred after #242's merge — merge-and-sync refreshes only git-sourced Applications; OCI-pinned ones move only when the Application manifests themselves are re-applied.
- Tracked values overlays carry no explanatory comments — rationale belongs in the PR body. A commented-out key that is functionally dormant (`incrementalArtifactSaves` during PR #240's post-merge window) is payload, not commentary.

## Definition of done

- Relevant checks above pass, with results reported; the commit is signed off and stages only intended files.
- No secrets, no live cluster changes, and no new pins to branches other than `main`.
- The PR explains what changed and states that a human must sync Argo CD after merge. If you changed behavior described in README, update both files in the same PR.
- Keep this file alive: add a line when an agent repeats a mistake or a review finds missing context, and remove claims that stop being true.
- When cluster state is ambiguous or an action is destructive, stop and ask instead of guessing.
