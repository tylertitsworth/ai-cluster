# Servarr Authentik SSO — design

Phase 3 of the Authentik rollout. Protects the servarr web UIs with required SSO, exposes Authentik publicly via Funnel, and adds GitHub as a login method with self-registration disabled.

## Intent

Kavita and the arr UIs are reachable on the tailnet (Kavita and Overseerr also on the public internet via Funnel) with only their own login screens. The goal is a single Authentik sign-in in front of all of them: a user lands on `kavita.tail79a5c8.ts.net`, is redirected to Authentik, signs in (GitHub or password), and lands back in the app. The app's own login screen is hidden.

Plex and Foundry keep their own auth. Flaresolverr, arr-media-guard, and restart-operator-crds have no web UI and are untouched.

## Goals

- Required SSO for the protected apps: no session → redirect to Authentik → back to the app.
- Public access to Authentik via Funnel so the login redirect works from outside the tailnet.
- GitHub as a login method on Authentik.
- Self-registration disabled: only accounts provisioned in Authentik can log in.
- One pattern, replicated across the protected apps.

## Non-goals

- Plex, Foundry, flaresolverr, arr-media-guard, restart-operator-crds.
- Per-app role mapping (the arr apps have no role concept; access is all-or-nothing).
- A dedicated outpost Deployment or a token Secret in git.

## Constraints

- Tailscale is the only ingress controller; it has no forward-auth annotations. Authentik's forward-auth modes are unusable.
- The embedded outpost runs on `authentik-server:9000` (Service port 80). It proxies requests whose `Host` matches a Proxy Provider's `external_host`.
- A Kubernetes Ingress backend must reference a Service in the same namespace. The app Services live in `servarr`; the outpost Service lives in `authentik`. The Ingress therefore lives in `authentik`.
- Proxy Providers, Applications, the GitHub provider, and the signup setting are live-only in the Authentik UI, matching how the Grafana provider was created.

## Approaches

1. **Embedded outpost** (chosen). The outpost is already on `authentik-server:9000`. Per-app Proxy Providers are created in the UI; the app's Tailscale ingress is repointed to `authentik-server:80`. No new Deployment, no token Secret.
2. Dedicated outpost in git. A pinned `ghcr.io/goauthentik/proxy` Deployment + Service, live-only `AUTHENTIK_TOKEN` Secret. More reproducible, but adds a Deployment and a secret to rotate, and the providers are still live-only.
3. oauth2-proxy sidecars per app. No outpost; each app gets a sidecar using Authentik OIDC. Different mechanism from Grafana, ~12 values files, and no benefit over the embedded outpost.

The embedded outpost is the smallest change that fully works: the outpost already exists, and the only tracked change is the ingress repoint plus the Funnel annotation.

## Design

### Tracked changes

1. `apps/platform/values/authentik.yaml`: add `tailscale.com/funnel: "true"` to the server ingress annotations.
2. For each protected app, set `ingress.enabled: false` in its values file. The app's Service remains; the outpost proxies to it.
3. A new directory `apps/servarr/authentik-ingress/` with one Ingress per protected app, in namespace `authentik`:
   - `host`: the app's Tailscale host (e.g. `kavita`).
   - `tailscale.com/proxy-class`: the app's existing proxy class (e.g. `pin-orinnx02`).
   - backend: `authentik-server:80`.
   - `tls`: the app's host.
4. A new Application `apps/servarr/authentik-ingress.yaml` pointing at that directory, namespace `authentik`, manual sync.

### Live-only changes (Authentik UI)

1. For each protected app: create a Proxy Provider (mode **Proxy**) with `external_host` = `https://<host>.tail79a5c8.ts.net` and `internal_host` = `http://<service>.servarr.svc.cluster.local:<port>`, and an Application bound to it, assigned to the embedded outpost.
2. Create a GitHub OAuth app, add a GitHub provider to Authentik.
3. Disable self-registration.
4. Access policy: any authenticated user. No group binding.

### Protected apps

sonarr, radarr, prowlarr, bazarr, bookshelf, overseerr, kavita, maintainerr, profilarr, tautulli, fileflows.

qBittorrent is excluded from this phase (not an arr UI); it can be added in phase 4 with the same pattern.

## Settled details

Verified against the live cluster (kavita as the reference):

- **Ingress host**: the short name (`kavita`), matching the existing app ingress. Tailscale serves it as `kavita.tail79a5c8.ts.net`.
- **`external_host`**: the full tailnet host (`https://kavita.tail79a5c8.ts.net`), matching the `Host` header the outpost receives.
- **`internal_host`**: `http://<app>.servarr.svc.cluster.local:<port>`. The app Service is named after the app (e.g. `kavita`), not `main`. Port is the app's `http` port (kavita: 5000).
- **Proxy class**: the app's existing proxy class (e.g. `pin-orinnx02`). The outpost is a ClusterIP Service reachable from any node, so the class only controls where the Tailscale proxy pod lands.
- **GitHub redirect URI**: `https://authentik.tail79a5c8.ts.net/if/github/`.
- **Access policy**: any authenticated user, no group binding.

The first app (kavita) is a test: verify the redirect and login before replicating to the rest.

## What's left to the builder

- The exact Ingress manifests (host, proxy class, TLS) per app.
- The `ingress.enabled: false` edits per values file.
- The Funnel annotation on the Authentik ingress.
- The live-only instructions for the Proxy Providers, GitHub provider, and signup setting.
