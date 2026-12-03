# Servarr Authentik SSO Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put required Authentik SSO in front of the servarr web UIs, expose Authentik publicly via Funnel, and add GitHub login with self-registration disabled.

**Architecture:** The embedded outpost on `authentik-server:9000` acts as the reverse proxy. Each app's Tailscale ingress is repointed from the app Service to `authentik-server:80`; the outpost checks auth on the `Host` header and forwards to the app Service. The Ingresses live in namespace `authentik` because an Ingress backend must reference a Service in the same namespace.

**Tech Stack:** Kubernetes Ingress (Tailscale ingress class), Argo CD Applications, Helm values overlays, Authentik Proxy Provider (live-only).

**Spec:** `docs/superpowers/specs/2026-12-03-servarr-authentik-sso-design.md`

## Global Constraints

- No live cluster mutations from an agent session: no `kubectl apply` without `--dry-run=client`, no Argo CD sync. A human syncs after merge.
- Never inline secrets, tokens, or passwords. The GitHub OAuth client secret and the outpost token are live-only.
- Work on a feature branch and open a PR; no push to `main`.
- Commit subjects use scoped prefixes (`feat(servarr):`, `feat(authentik):`).
- `git commit -s` for DCO sign-off.
- The app Service is named after the app (e.g. `kavita`), not `main`.
- The Ingress host is the short name (e.g. `kavita`); Tailscale serves it as `kavita.tail79a5c8.ts.net`.
- The Proxy Provider `external_host` is the full tailnet host (e.g. `https://kavita.tail79a5c8.ts.net`).

## Review Focus

- **Host header mismatch:** the Tailscale proxy must forward the full tailnet host as the `Host` header so the outpost matches `external_host`. If it sends the short host or the Service name, the redirect fails for every app. Pinned by the live-verification step in Task 4.
- **Outpost unreachable from the proxy pod:** the Tailscale proxy pod must reach `authentik-server` (ClusterIP). If the proxy class lands the proxy on a node that cannot reach it, the app is unreachable. Pinned by the live-verification step in Task 4.
- **Public Authentik misconfiguration:** Funnel exposes the login publicly; if the GitHub provider is misconfigured or signup is not disabled, public users cannot log in or can create accounts. Pinned by the live-verification step in Task 4.
- **Wrong `internal_host`:** if the Service name or port is wrong, the outpost cannot proxy to the app. Pinned by the live-verification step in Task 4.
- **Partial sync:** disabling the app ingress without the new Ingress present leaves the app unreachable. Pinned by keeping Tasks 2 and 3 in the same PR.

---

### Task 1: Expose Authentik via Funnel

**Files:**
- Modify: `apps/platform/values/authentik.yaml` (server.ingress.annotations)

**Interfaces:**
- Produces: the `authentik` Tailscale host reachable from the public internet, so the SSO redirect works for Funnel-exposed apps.

- [ ] **Step 1: Add the Funnel annotation**

In `apps/platform/values/authentik.yaml`, under `server.ingress.annotations`, add `tailscale.com/funnel: "true"` alongside the existing `tailscale.com/proxy-class`.

- [ ] **Step 2: Render and verify the annotation**

Pull the chart if not present: `helm pull authentik --repo https://charts.goauthentik.io --version 2026.8.7 --untar`. Then:

Run: `helm template authentik <extracted-chart-dir> -n authentik -f apps/platform/values/authentik.yaml | grep -A3 'tailscale.com/funnel'`
Expected: `tailscale.com/funnel: "true"` on the `authentik-server` Ingress.

- [ ] **Step 3: Lint**

Run: `git diff --check && pre-commit run --files apps/platform/values/authentik.yaml`
Expected: no whitespace errors, hooks pass.

- [ ] **Step 4: Commit**

```bash
git add apps/platform/values/authentik.yaml
git commit -s -m "feat(authentik): expose the server over Tailscale Funnel"
```

---

### Task 2: Create the per-app Authentik Ingresses and Application

**Files:**
- Create: `apps/servarr/authentik-ingress/<app>.yaml` for each of the 11 protected apps
- Create: `apps/servarr/authentik-ingress.yaml`

**Interfaces:**
- Consumes: the `authentik-server` Service in namespace `authentik` (port 80).
- Produces: one Ingress per app in namespace `authentik`, routing the app host to `authentik-server:80` with the app's proxy class.

Per-app values (host, proxy class, app Service port):

| App | Host | Proxy class | Port |
|---|---|---|---|
| sonarr | sonarr | pin-orinnx02 | 8989 |
| radarr | radarr | pin-orinnx01 | 7878 |
| prowlarr | prowlarr | pin-orinnx01 | 9696 |
| bazarr | bazarr | pin-framework-13-laptop | 6767 |
| bookshelf | bookshelf | pin-orinnx01 | 8787 |
| overseerr | overseerr | pin-framework-13-laptop | 5055 |
| kavita | kavita | pin-orinnx02 | 5000 |
| maintainerr | maintainerr | pin-framework-13-laptop | 6246 |
| profilarr | profilarr | pin-framework-13-laptop | 6868 |
| tautulli | tautulli | pin-framework-13-laptop | 8181 |
| fileflows | fileflows | pin-framework-desktop | 5000 |

- [ ] **Step 1: Create one Ingress per app**

For each app, create `apps/servarr/authentik-ingress/<app>.yaml` with this shape (kavita shown):

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: kavita-authentik
  namespace: authentik
  labels:
    stack: servarr
  annotations:
    tailscale.com/proxy-class: "pin-orinnx02"
spec:
  ingressClassName: tailscale
  rules:
    - host: kavita
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: authentik-server
                port:
                  number: 80
  tls:
    - hosts:
        - kavita
```

Substitute the host, proxy class, and Ingress name (`<app>-authentik`) per the table. The backend is always `authentik-server:80`.

- [ ] **Step 2: Create the Application**

Create `apps/servarr/authentik-ingress.yaml`:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: servarr-authentik-ingress
  namespace: argocd
  labels:
    stack: servarr
  finalizers:
    - resources-finalizer.argocd.argoproj.io
spec:
  project: default
  source:
    repoURL: https://github.com/tylertitsworth/ai-cluster.git
    targetRevision: main
    path: apps/servarr/authentik-ingress
  destination:
    server: https://kubernetes.default.svc
    namespace: authentik
  syncPolicy:
    syncOptions:
      - CreateNamespace=true
```

- [ ] **Step 3: Dry-run each Ingress and the Application**

Run: `for f in apps/servarr/authentik-ingress/*.yaml apps/servarr/authentik-ingress.yaml; do kubectl apply --dry-run=client --validate=false -f "$f"; done`
Expected: `ingress/<app>-authentik created (dry run)` for each app and `application/servarr-authentik-ingress created (dry run)`.

- [ ] **Step 4: Lint**

Run: `git diff --check && pre-commit run --files apps/servarr/authentik-ingress apps/servarr/authentik-ingress.yaml`
Expected: no whitespace errors, hooks pass.

- [ ] **Step 5: Commit**

```bash
git add apps/servarr/authentik-ingress apps/servarr/authentik-ingress.yaml
git commit -s -m "feat(servarr): route the arr UIs through the Authentik outpost"
```

---

### Task 3: Disable the app ingresses

**Files:**
- Modify: `charts/servarr/<app>/values.yaml` for each of the 11 protected apps (set `ingress.main.enabled: false`)

**Interfaces:**
- Consumes: the per-app Ingresses from Task 2 (the apps remain reachable through them).
- Produces: the app Services no longer exposed directly; only the outpost Ingresses route to them.

- [ ] **Step 1: Set `ingress.main.enabled: false` in each values file**

In each of the 11 `charts/servarr/<app>/values.yaml`, change `ingress.main.enabled` from `true` to `false`. Leave the rest of the ingress block (host, annotations, tls) in place; it is inert when disabled.

- [ ] **Step 2: Render and verify no app Ingress is emitted**

Run: `for app in sonarr radarr prowlarr bazarr bookshelf overseerr kavita maintainerr profilarr tautulli fileflows; do helm template $app charts/servarr/$app -n servarr | grep -c 'kind: Ingress'; done`
Expected: `0` for each app.

- [ ] **Step 3: Lint**

Run: `git diff --check && pre-commit run --files charts/servarr`
Expected: no whitespace errors, hooks pass.

- [ ] **Step 4: Commit**

```bash
git add charts/servarr
git commit -s -m "feat(servarr): disable the direct app ingresses"
```

---

### Task 4: Create the PR with the live-only setup instructions

**Files:**
- Create: the PR (no tracked files)

**Interfaces:**
- Consumes: the tracked changes from Tasks 1-3.
- Produces: a PR whose body carries the exact live-only Authentik setup, so a human can complete the rollout after merge.

- [ ] **Step 1: Write the PR body**

The body must state that a human must sync Argo CD after merge, and include the live-only setup:

1. For each protected app, create a Proxy Provider (mode **Proxy**) and an Application on the embedded outpost:
   - `external_host`: `https://<host>.tail79a5c8.ts.net`
   - `internal_host`: `http://<app>.servarr.svc.cluster.local:<port>`
   - Use the host and port from the Task 2 table.
2. Create a GitHub OAuth app and add a GitHub provider to Authentik with redirect URI `https://authentik.tail79a5c8.ts.net/if/github/`.
3. Disable self-registration.
4. Access policy: any authenticated user, no group binding.

- [ ] **Step 2: Push and open the PR**

```bash
git push -u origin <branch>
gh pr create --title "feat(servarr): put the arr UIs behind Authentik SSO" --body-file <body> --base main
```

- [ ] **Step 3: Live verification (human, after sync)**

The human syncs Argo CD, performs the live-only setup, then verifies:
- `kavita.tail79a5c8.ts.net` redirects to Authentik and returns to Kavita after login.
- GitHub login works from outside the tailnet (Funnel).
- Self-registration is disabled.
- The remaining apps behave the same.

If the redirect fails, check the `Host` header the outpost receives against `external_host`, and the outpost's reachability of the app Service.
