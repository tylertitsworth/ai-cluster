# Engram Gateway runbook (Path B: cluster-hosted memory MCP)

Engram memory served from the k3s cluster as a remote MCP server
(`https://engram.tail79a5c8.ts.net/mcp`) by FullFran/engram-gateway, pinned at
commit `ef6638211a715ddd96f4d2070e7ff0fef9f22efe` (image tag `ef66382`).

**Secrets are live-only: never commit secret values to git.** The repo only
references Secret names (`engram-gateway-oauth`, `engram-gateway-backup-key`)
and never contains their contents.

## 1. After the PR merges

1. **Build the image first.** The push to main triggers
   `.github/workflows/build-engram-gateway.yaml`, which builds
   `ghcr.io/tylertitsworth/engram-gateway:ef66382`. Confirm it succeeded and
   the package is visible (make it public or grant the cluster pull access).
   Do not sync the Application before the image exists.
2. **Create the GitHub OAuth App** (Settings → Developer settings → OAuth
   Apps) and tick **Enable Device Flow**. Callback URL is unused; set it to
   `https://engram.tail79a5c8.ts.net`. Copy the (public) client ID.
3. **Create the secrets (live only, e.g. via kubectl/ArgoVault, never git):**
   - Secret `engram-gateway-oauth` in namespace `engram`, key `client-id` =
     the OAuth App client ID.
   - Secret `engram-gateway-backup-key` in namespace `engram`, key
     `backup.key` = `openssl rand -base64 32` output. Keep a copy of the key
     off-cluster; snapshots are unreadable without it. (Backups land in
     `/data/backups` on the same PVC — copy them off-node if you need
     off-site safety.)
4. **Sync the Application** `engram-gateway` (manual sync; no automation). The
   Deployment mounts both secrets; the pod should go Ready via its `/health`
   probe (the gateway's documented health route — its Dockerfile HEALTHCHECK
   uses `GET /health`).
5. **Later, the kagent PAT**: once kagent needs remote memory, create a
   service account (`kagent`) and a personal access token in the gateway web
   panel (`/ui`), stored in cluster config/Secrets — never in git. Wiring
   kagent agents (RemoteMCPServer + EgressPolicy) is a separate PR (step 4).

## 2. Memory migration (local PC → cluster)

1. **Quiesce local engram**: stop anything using the local engram MCP
   (Claude/agent sessions) so `~/.engram/engram.db` is not being written.
2. **Copy the database** from the PC (`~/.engram/engram.db`, plus `-wal`/
   `-shm` if present) into the PVC path `/data/engram/` in namespace `engram`
   (e.g. a debug pod mounting the `engram-data` PVC, or
   `kubectl cp` into the running pod while the gateway is scaled to 0).
   Ownership must be uid/gid 1001 (the image's `engram` user).
3. **Restart** the Deployment (rollout restart) so the child opens the copied
   DB.
4. **Verify stats parity**: call `mem_stats` through the remote MCP and check
   it reports **445 observations / 147 sessions**. Run a search smoke test
   (`mem_search` for a known phrase) and confirm sensible results.

## 3. PC cutover

- Replace the local stdio engram MCP config on the PC with the remote server:
  `https://engram.tail79a5c8.ts.net/mcp` with an `Authorization: Bearer
  egw_pat_...` header (personal access token created in the web panel; scope
  `read+write`, expiry 90 days initially).
- **Keep the local DB frozen as rollback**: do not delete `~/.engram/`; it is
  the fallback if the cluster gateway misbehaves (point clients back at local
  stdio engram).

## 4. Follow-up (separate PR)

Bind kagent agents to the gateway via `RemoteMCPServer` + `EgressPolicy`
using a service-account token (Secret ref, live only). Do this in its own PR,
not here.

**Do not merge or sync anything yourself as part of this PR's review — the
owner performs merges and syncs.**
