# Sandbox environment for agents

This runbook records why the kagent-stack sandbox configuration looks the
way it does. Each change maps to a failure observed in real agent sessions
on this cluster.

## Why these changes exist

| Change | Observed failure |
|---|---|
| `allow-devtool-downloads` EgressPolicy (`charts/kagent-stack/templates/egress-policies.yaml`) | Agent sessions could not reach `get.helm.sh`, GitHub release asset hosts, or Ubuntu/Debian package repos, so they could not install or download standard devtools (helm, kubectl, git, curl, python3, jq). |
| `devtools` SandboxTemplate (`charts/kagent-stack/templates/sandbox-template.yaml`) | The `python` template image is minimal: no shell tooling beyond python, no git, no helm/kubectl, so agents could not render Helm charts or validate manifests before contributing them. |
| `allow-devtool-downloads` attached to `local-halogen-admin` (`charts/kagent-stack/templates/agents.yaml`) | The same download failures occurred in the admin agent's actor shell, not only in sandboxes. |
| Guardrail text in both system prompts | (a) Large files (README.md, AGENTS.md) exceed the GitHub contents API practical write size and broke full-file writes; (b) `fsGroup` on a PVC makes the kubelet recursively chmod, which loosened a gateway secret file from 0600 to 0660 and crashlooped the app. |
| Engram gateway volume ownership (`charts/engram-gateway/values.yaml`) | `fsGroup` was removed because its recursive chmod loosened the gateway's secret file modes. Ownership was instead fixed with a one-time manual `chown -R 1001:1001 /data` (verified live); the chart keeps `runAsUser`/`runAsGroup: 1001` and no init container. |

## Bootstrapping the devtools sandbox

The `devtools` template ships plain Ubuntu 24.04 with no tools. Bootstrap
at runtime inside a sandbox (or actor shell with the policy attached):

```sh
apt-get update
apt-get install -y git curl python3 jq
curl -fsSL https://get.helm.sh/helm-v3.22.2-linux-amd64.tar.gz | tar xz
install -m 0755 linux-amd64/helm /usr/local/bin/helm
curl -fsSL -o /usr/local/bin/kubectl \
  "https://dl.k8s.io/release/$(curl -fsSL https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
chmod 0755 /usr/local/bin/kubectl
```

Notes:

- Pick the right architecture; cluster nodes are arm64 (Jetson NPU/Orin),
  but sandboxes run on the `kagent-default` worker pool — check
  `uname -m` in the sandbox first and use the matching download.
- GitHub release binaries are served from `objects.githubusercontent.com`
  after redirect, so both hosts must be in the egress policy.
- Package repos (archive/security.ubuntu.com, deb.debian.org) are needed
  for `apt-get install`.

## Actor (agent shell) tool downloads

`local-halogen-admin` has `allow-devtool-downloads` attached, so its actor
shell can perform the same bootstrap as above. `local-halogen` (the coding
agent) intentionally does **not** have it — it should use sandboxes for
tooling.

## Remaining limitations (by design)

- **Git push auth is MCP-only.** No git credentials exist in sandboxes or
  actor shells; all GitHub writes go through the GitHub MCP tools. This
  keeps tokens out of process environments.
- **No docker builds in the sandbox.** The sandbox substrate has no
  container runtime; images must be built in CI (GitHub Actions) and
  pushed to a registry.
- **No cluster write access by design.** The admin agent's Kubernetes MCP
  server is read-only; cluster mutations happen through ArgoCD/GitOps
  (commit to git, let ArgoCD sync) or by a human operator.
- Sandbox files live under `/data/workspace` only; paths outside that root
  are rejected.
