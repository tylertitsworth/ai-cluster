# Sandbox environment for agents

This runbook records why the kagent-stack sandbox configuration looks the
way it does. Each change maps to a failure observed in real agent sessions
on this cluster.

## Why these changes exist

| Change | Observed failure |
|---|---|
| `allow-devtool-downloads` EgressPolicy (`charts/kagent-stack/templates/egress-policies.yaml`) | Agent sessions could not reach `get.helm.sh`, GitHub release asset hosts, or Ubuntu/Debian package repos, so they could not install or download standard devtools (helm, kubectl, git, curl, python3, jq). |
| `devtools` SandboxTemplate (`charts/kagent-stack/templates/sandbox-template.yaml`) | The `python` template image is minimal: no shell tooling beyond python, no git, no helm/kubectl, so agents could not render Helm charts or validate manifests before contributing them. A plain Ubuntu base with runtime apt bootstrap also failed: https apt cannot verify certificates (no CA store), http apt is denied by the egress gateway, and apt privilege-drop fails under gVisor. |
| `allow-devtool-downloads` attached to `local-halogen-admin` (`charts/kagent-stack/templates/agents.yaml`) | The same download failures occurred in the admin agent's actor shell, not only in sandboxes. |
| Guardrail text in both system prompts | (a) Large files (README.md, AGENTS.md) exceed the GitHub contents API practical write size and broke full-file writes; (b) `fsGroup` on a PVC makes the kubelet recursively chmod, which loosened a gateway secret file from 0600 to 0660 and crashlooped the app. |
| Engram gateway volume ownership (`charts/engram-gateway/values.yaml`) | `fsGroup` was removed because its recursive chmod loosened the gateway's secret file modes. Ownership was instead fixed with a one-time manual `chown -R 1001:1001 /data` (verified live); the chart keeps `runAsUser`/`runAsGroup: 1001` and no init container. |

## The devtools sandbox: baked image, no bootstrap

Runtime apt bootstrap inside the sandbox does not work: https apt fails
certificate verification (no CA store), http apt is denied by the egress
gateway (policy origins are https), and apt privilege-drop fails under
gVisor without `APT::Sandbox::User=root`. The devtools template therefore
uses a purpose-built image, `ghcr.io/tylertitsworth/sandbox-devtools`,
defined in `sandbox/devtools/Dockerfile` and built by
`.github/workflows/build-sandbox-devtools.yaml`.

Preinstalled in the image: **git, curl, python3, jq, helm, kubectl,
yamllint, check-jsonschema** (plus ca-certificates and tar). No apt
bootstrap is needed; agents can use the tools immediately, and the
`allow-devtool-downloads` origins cover downloads and public repo clones
from the sandbox instead of package installation.

### Sequencing (image availability)

1. Merge this change; the `build-sandbox-devtools` workflow builds and
   publishes `ghcr.io/tylertitsworth/sandbox-devtools` to GHCR.
2. The `devtools` SandboxTemplate (currently on the `:latest` tag) becomes
   usable only after that first CI build.
3. A follow-up PR pins the template image by digest, per the digest-pinning
   convention used by the `python` template.

## Actor (agent shell) tool downloads

`local-halogen-admin` has `allow-devtool-downloads` attached, so its actor
shell can download helm/kubectl binaries and clone public repos directly.
`local-halogen` (the coding agent) intentionally does **not** have it — it
should use sandboxes for tooling.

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
