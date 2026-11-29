# RWX conversion of the servarr `downloads` volume

## Intent and why

Sonarr cannot move off `framework-13-laptop` because `downloads` is a 350 GiB `ReadWriteOnce` Longhorn volume shared with five other servarr pods. A pod on another node stays in `FailedAttachVolume` until all current users detach. The user chose to convert the existing Longhorn volume to `ReadWriteMany` **in place**, so the data and the PVC name stay the same and no app values need editing.

## Size

Medium live operation: six Applications, one PVC/PV, one Longhorn volume. No application code or chart changes. All steps are executed by a human; no agent applies, copies, or deletes anything.

## Goals

- Convert Longhorn volume `downloads` from `rwo` to `rwx` without copying or restoring 350 GiB.
- Keep PVC name `downloads`, namespace `servarr`, so `existingClaim: downloads` references in six values files and `claimName: downloads` in `apps/servarr/plex.yaml` keep working.
- Preserve every byte and all ownership/modes/timestamps in the volume.
- Leave all six Applications Synced and Healthy at the end.

## Non-goals

- Moving Sonarr to a particular node, fixing the Sonarr SIGSEGV, or changing nodeSelectors.
- Changing qBittorrent configuration or torrent state.
- Adding a new storage class, Synology NAS volume, or any git-managed PVC manifest.
- Enabling automated sync on anything it is not already enabled on.

## Anti-goals (what would make this a failure)

- Losing any file in `/downloads`, or losing the Longhorn volume `downloads`.
- Leaving a pod stuck in `ContainerCreating`/`FailedAttachVolume`.
- Silently reverting replicas because Argo CD self-heal restarted a workload during the detach window.

## Current state (verified 2026-11-29)

- Longhorn v1.13.0; volume CR `downloads` in namespace `longhorn`: `accessMode: rwo`, `size: 375809638400` (350 GiB), `state: attached`, `robustness: healthy`, no share-manager.
- PV `downloads`: static, driver `driver.longhorn.io`, `volumeHandle: downloads`, `fsType: ext4`, `volumeAttributes: numberOfReplicas=1, staleReplicaTimeout=30`, `persistentVolumeReclaimPolicy: Retain`, `storageClassName: longhorn-static`, capacity 350 GiB.
- PVC `servarr/downloads`: Bound, RWO, `volumeName: downloads`, request 375809638400.
- Consumers of the claim: `sonarr`, `radarr`, `bazarr`, `bookshelf`, `qbittorrent-vpn` (Deployments) and `plex` (StatefulSet, pod `plex-0`).
- Five Applications have `spec.syncPolicy.automated` enabled with `selfHeal: true`; Sonarr is currently `{"enabled":false,"prune":true,"selfHeal":true}` from live debugging. Save exact values before freezing and restore them exactly.
- Tracked `charts/servarr/sonarr/values.yaml` pins `kubernetes.io/hostname: framework-13-laptop`, but the live Sonarr Deployment currently pins `orinnx01.local`. When automation and self-heal are restored, Argo CD will revert it to the tracked laptop value unless a separate approved tracked change is made first.
- All four framework/Orin nodes have `nfs`/`nfs4` in host `/proc/filesystems`. Orin nodes, `framework-desktop`, and (as rechecked 2026-11-29) `framework-13-laptop` have `nfs-common` installed with `mount.nfs`; `synology-csi-node` runs on all nodes. Longhorn setting `endpoint-network-for-rwx-volume=true`, `rwx-volume-fast-failover=false`, backup target empty. No `longhorn-rwx` class or share-manager exists yet.
- Projectsveltos `Cleaner` CR `deployment-with-zero-replicas` in namespace `cleaner` runs at `* 0 * * *` (hourly) and deletes Deployments whose `spec.replicas == 0`. StatefulSet `plex` is unaffected, but the five scaled-down Deployments are at risk if the operation crosses an hour boundary.
- `sonarr-7d46cc5b7-xrzt6` is currently `Pending`/`ContainerCreating` on `orinnx01.local` with `FailedAttachVolume` on `downloads`.

## Constraints

- Repo rule: no live mutations from an agent session. Every command below is run by the human.
- Repo rule: ask before touching PVCs, storage classes, or `syncPolicy`. Those touches are part of this design and need explicit approval before execution.
- The volume is statically provisioned with one replica. Do not change replica count during conversion.
- Conversion requires the volume to be detached: all six workloads must stop and stay stopped until rebind.
- Deleting the PVC and PV is safe only because the PV reclaim policy is `Retain` and the Longhorn volume CR is not deleted. Verify this rather than assume it.
- Every node that mounts the RWX volume needs host `nfs-common`. Rechecked 2026-11-29: all relevant nodes have it, including `framework-13-laptop`. If that regresses, a human must reinstall it on the host.
- Longhorn's configured backup target is empty. An in-volume snapshot is a file-level rollback aid, not a backup that survives deletion of the volume CR. Decision: snapshot only is accepted; this design never deletes the volume CR, and that prohibition is a hard stop.

## Approaches considered

1. **Synology NFS RWX claim + full copy** — create a new RWX PVC on `synology-csi-nfs-retain`, stop six apps, `rsync` 350 GiB preserving metadata, repoint six claim references, verify, then delete the old claim. Safest against metadata mistakes, but needs ~350 GiB NAS space, a long copy, git edits in six files, and an Argo sync. Rejected by the user.
2. **In-place Longhorn RWX conversion** (chosen) — unbind the PVC/PV, patch the Longhorn volume `accessMode` to `rwx`, recreate a static RWX PV/PVC with the same name, restart apps. No copy, no git edits, but a higher-risk window while unbound and a hard dependency on pausing Argo self-heal.
3. **Move all six consumers together to one node** — avoids conversion entirely but does not solve multi-node placement and is a large rescheduling change. Rejected: user wants RWX.

## Design: the chosen sequence

All commands are human-run. `kubectl` contexts/namespaces are explicit.

### 0. Preflight and safety net

1. Verify `mount.nfs` exists on every node that will mount the volume, especially `framework-13-laptop`; reinstall `nfs-common` on the host if missing.
2. Save the current PV and PVC YAML to a file outside the cluster, e.g. `kubectl get pv downloads -o yaml > /tmp/opencode/downloads-pv.yaml` and `kubectl -n servarr get pvc downloads -o yaml > /tmp/opencode/downloads-pvc.yaml`. These are the rollback source.
3. Take and verify a Longhorn snapshot of volume `downloads` before any change. Do not proceed until the snapshot reports complete/healthy. Remember this is in-volume only: there is no Longhorn backup target configured, so the snapshot does not protect against deletion of the volume CR.
4. Record the current mount contents for later comparison (file count and a sample directory listing from inside a consumer pod, e.g. `qbittorrent-vpn`). No writes during recording.

### 1. Freeze Argo and stop all writers

1. For each of the six Applications (`sonarr`, `radarr`, `bazarr`, `bookshelf`, `plex`, `qbittorrent-vpn`), patch `spec.syncPolicy.automated` to null so self-heal cannot restart workloads. Save the prior value of `automated` for restore.
2. Scale all six workloads to 0: the five Deployments plus StatefulSet `plex`. Scaling the Deployment `sonarr` to 0 also removes the stuck pod on `orinnx01.local`.
3. Wait until no pod references the `downloads` claim and the Longhorn volume reports `state: detached`. Investigate any stragglers; do not force detach. If a stale `VolumeAttachment` from the stuck Sonarr pod keeps the volume attached, stop and ask before deleting that object.

### 2. Unbind without deleting data

1. Delete PVC `servarr/downloads`. Because the PV is `Retain`, the PV should move to `Released` and the Longhorn volume CR must remain present with its data.
2. Verify the Longhorn volume still exists, is 350 GiB, and is healthy. Stop if it does not.
3. Delete PV `downloads`.

### 3. Convert the volume to RWX

1. Patch the Longhorn volume: `kubectl -n longhorn patch volumes.longhorn.io downloads --type=merge -p '{"spec":{"accessMode":"rwx"}}'`.
2. Wait for Longhorn to create `share-manager-downloads` in namespace `longhorn` and for it to become Ready. Confirm volume `accessMode: rwx`, no scheduling error, health stable. The share-manager is a single point of failure (`rwx-volume-fast-failover=false`) and must land on a node with a working NFS client.
3. If the share-manager fails to schedule or become Ready, stop and diagnose; do not continue to rebind.

### 4. Recreate the claim with the same name

1. Recreate static PV `downloads` with:
   - `accessModes: [ReadWriteMany]`
   - `capacity.storage: 350Gi`
   - `persistentVolumeReclaimPolicy: Retain`
   - `storageClassName: longhorn-static`
   - `volumeMode: Filesystem`
   - `csi.driver: driver.longhorn.io`, `csi.fsType: ext4`, `csi.volumeHandle: downloads`
   - `csi.volumeAttributes: {numberOfReplicas: "1", staleReplicaTimeout: "30"}`
   - `claimRef` pointing at `servarr/downloads` by name only — do not copy the old PVC UID; the new PVC gets a new UID
   - no `mountOptions` initially; add Longhorn NFS options only if the mount fails, since defaults are supplied by the share-manager.
2. Recreate PVC `servarr/downloads` with `accessModes: [ReadWriteMany]`, `storageClassName: longhorn-static`, `volumeMode: Filesystem`, `volumeName: downloads`, request `375809638400`.
3. Verify PVC is `Bound` with RWX. No values files change because the claim name is unchanged.

### 5. Verify before restoring traffic

1. Optional but recommended: create two throwaway pods on different nodes (for example `framework-13-laptop` and `orinnx01.local`) that mount PVC `downloads`, write a uniquely named sentinel file from one and read it from the other, then remove the sentinel and both pods. This proves true multi-node RWX access.
2. Compare the directory listing/file count from preflight step 3.

### 6. Restore traffic and Argo

1. Scale up `qbittorrent-vpn` first; confirm its `/downloads` contents and that torrent resume state is intact.
2. Scale up `radarr`, `bazarr`, `bookshelf`, `plex`, then `sonarr` last, on whatever node is desired. Verify no `FailedAttachVolume` events.
3. Restore the saved `automated` settings on all six Applications. Since replicas are back to 1, self-heal should see no drift.
4. Confirm all six Applications are Synced/Healthy, all pods Running, PVC RWX Bound, and `share-manager-downloads` Ready.

## Rollback

- Before step 3: recreate the original RWO PV/PVC from the saved YAML, restore replicas, then restore `automated`. No data touched.
- After step 3 but before step 5: patch the Longhorn volume back to `rwo` only after all pods are stopped and no PVC is bound; recreate the saved PV/PVC. Do not do this while a share-manager is serving clients.
- If data looks wrong at any point: stop, keep the volume unbound, and use the preflight snapshot. Do not delete the Longhorn volume.

## Risks and open operational details

- Unbinding a PVC is deletion-shaped even with `Retain`. A mistaken deletion of the Longhorn volume CR would destroy 350 GiB. The preflight snapshot is mandatory but is not an off-cluster backup; there is no backup target configured.
- All six Applications self-heal; skipping step 1 will restart pods and prevent detach.
- The hourly zero-replica Cleaner can delete the five Deployments before step 6 restores them. Decision: no Cleaner change; accept the timing risk and finish inside one hour. If a Deployment is deleted, a human restores it from git and re-syncs. This is an accepted risk, not a hidden step.
- All nodes that will mount the volume need a host NFS client. Rechecked 2026-11-29: Orins, `framework-desktop`, and `framework-13-laptop` all have `nfs-common`/`mount.nfs`; a regression would break mounts.
- Longhorn RWX puts one share-manager in the data path (`rwx-volume-fast-failover=false`), so it is a single point of failure. qBittorrent I/O may behave differently over NFSv4.1 than over local block storage.
- The volume has one replica; conversion does not add redundancy.
- The Sonarr SIGSEGV on `framework-13-laptop` is a separate issue. RWX only removes the PVC placement blocker; it does not fix that crash.
- Restoring Argo automation will self-heal Sonarr's live `orinnx01.local` nodeSelector back to the tracked `framework-13-laptop` value. If the goal is to keep Sonarr on Orin after conversion, that is a separate tracked change with human approval, not part of this storage operation.

## Left to the implementer

- Exact command invocations and timing, based on the sequence above.
- Where to store the saved PV/PVC YAML and snapshot ID.
- Whether to add a tracked manifest for the RWX PV/PVC under `manifests/` — out of scope here and needs separate approval, because `manifests/` changes require an explicit ask.
