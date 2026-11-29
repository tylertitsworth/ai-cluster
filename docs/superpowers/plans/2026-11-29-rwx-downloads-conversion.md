# RWX conversion of the servarr `downloads` volume Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. **Not applicable here:** this repo forbids live mutations from an agent session. Every command below is human-run.

**Goal:** Convert the existing Longhorn volume `downloads` from RWO to RWX in place, keeping its 350 GiB of data and the PVC name, so six servarr pods can run on more than one node.

**Architecture:** Stop all six writers, pause Argo CD self-heal, unbind the static PVC/PV without deleting the Longhorn volume CR, patch the volume `accessMode` to `rwx`, let Longhorn start a share-manager, recreate a static RWX PV/PVC with the same names, verify multi-node access, then restore workloads and Argo automation. No git manifests change.

**Tech Stack:** `kubectl`, Kubernetes static PV/PVC, Longhorn v1.13.0 CSI + share-manager (NFSv4.1), Argo CD Applications, Projectsveltos Cleaner, host `nfs-common`.

**Spec:** `docs/superpowers/specs/2026-11-29-rwx-downloads-design.md`

## Global Constraints

- No live mutations from an agent session. Human runs every command; agent does not apply, delete, patch, or sync anything.
- Ask before touching PVCs, storage classes, `syncPolicy`, `manifests/`, or anything that deletes data. The user approved this specific operation; deviations are stop-and-ask.
- Never delete the Longhorn volume CR `downloads` in namespace `longhorn`. Hard stop.
- Volume CR `downloads`: `spec.size=375809638400`, `spec.accessMode=rwo`, `numberOfReplicas=1`. Do not change size or replicas.
- PV `downloads`: static, `storageClassName: longhorn-static`, `volumeHandle: downloads`, `fsType: ext4`, `persistentVolumeReclaimPolicy: Retain`.
- PVC `servarr/downloads`: keep name and namespace; old UID `2c18306a-3045-4276-b6d9-6ddf4735b4ee` is not reused.
- Six consumers: Deployments `sonarr`, `radarr`, `bazarr`, `bookshelf`, `qbittorrent-vpn`; StatefulSet `plex`.
- Save exact current Argo `automated` objects and restore them exactly. Current values: `sonarr` has `automated.enabled=false`; the other five omit `enabled` but have `prune=true` and `selfHeal=true`.
- All relevant nodes need host `nfs-common`/`mount.nfs`. Rechecked 2026-11-29: Orins, `framework-desktop`, and `framework-13-laptop` all have it; Task 1 re-verifies before conversion.
- No Longhorn backup target; accepted rollback is an in-volume snapshot. The snapshot does not survive deletion of the volume CR.
- Projectsveltos Cleaner `deployment-with-zero-replicas` deletes zero-replica Deployments hourly at minute 0. Decision: no Cleaner change; finish inside one hour. If a Deployment is deleted, restore it from git and re-sync before continuing.
- Restoring Argo automation will self-heal Sonarr's live `orinnx01.local` nodeSelector back to the tracked `framework-13-laptop` value. Keeping Sonarr on Orin is a separate approved tracked change, not part of this plan.

## Review Focus

- **Hourly zero-replica Cleaner deletes Deployments during the detach window.** Test: Task 2 Step 1 checks the UTC clock and waits if minute 55 or later; Task 2 Step 3 verifies all five Deployments still exist.
- **Argo self-heal restarts a scaled-down workload and prevents detach.** Test: Task 2 Step 2 verifies `.spec.syncPolicy.automated` is empty on all six Applications before scaling; Task 7 Step 4 verifies restored objects match the saved files.
- **Stale `VolumeAttachment` keeps `downloads` attached to the old node.** Test: Task 2 Step 5 checks no `VolumeAttachment` for PV `downloads` reports `attached=true`; a positive result is stop-and-ask, not a delete.
- **A node without `nfs-common` cannot mount the RWX share, breaking probe pods and consumers.** Test: Task 1 Step 1 verifies `mount.nfs` is visible through the node-exporter host mount before any conversion.
- **New PVC UID in the recreated PV `claimRef` prevents binding.** Test: Task 5 Step 1 uses a `claimRef` with name/namespace only; Task 5 Step 3 verifies PVC `Bound` to PV `downloads`.

---

### Task 1: Preflight and safety net

**Files:**
- Create: `/tmp/opencode/downloads-pv.yaml` — clean rollback manifest for original PV
- Create: `/tmp/opencode/downloads-pvc.yaml` — clean rollback manifest for original PVC
- Create: `/tmp/opencode/downloads-snapshot-name.txt` — snapshot CR name
- Create: `/tmp/opencode/downloads-before.txt` — baseline listing checksum and sample

**Interfaces:**
- Consumes: nothing.
- Produces: saved manifests and snapshot used by Task 8; baseline used by Task 6.

- [ ] **Step 1: Verify NFS clients on all RWX mount nodes**

`nfs-common` was rechecked on 2026-11-29 and is installed on `framework-13-laptop`, `framework-desktop`, `orinnx01.local`, and `orinnx02.local`. Do not install anything unless this check fails.

Verify from a workstation:

```bash
for NODE in framework-13-laptop framework-desktop orinnx01.local orinnx02.local; do
  POD=$(kubectl -n grafana get pods -o json | jq -r --arg node "$NODE" '.items[] | select(.spec.nodeName==$node) | select(.metadata.name|contains("node-exporter")) | .metadata.name' | head -1)
  printf '%s: ' "$NODE"
  if [ -n "$POD" ]; then
    kubectl -n grafana exec "$POD" -- sh -c 'ls /host/root/sbin/mount.nfs /host/root/usr/sbin/mount.nfs 2>/dev/null | head -1' || true
  else
    echo 'no node-exporter pod found'
  fi
done
```

Expected: one `/host/root/.../mount.nfs` path per node. Stop if any node is empty; reinstall `nfs-common` on that host before continuing.

- [ ] **Step 2: Save clean rollback manifests**

```bash
kubectl get pv downloads -o json | jq 'del(.status, .metadata.uid, .metadata.resourceVersion, .metadata.creationTimestamp, .metadata.managedFields, .metadata.finalizers, .spec.claimRef.uid, .spec.claimRef.resourceVersion, .metadata.annotations["pv.kubernetes.io/bound-by-controller"], .metadata.annotations["kubectl.kubernetes.io/last-applied-configuration"], .metadata.annotations["longhorn.io/volume-scheduling-error"])' > /tmp/opencode/downloads-pv.yaml
kubectl -n servarr get pvc downloads -o json | jq 'del(.status, .metadata.uid, .metadata.resourceVersion, .metadata.creationTimestamp, .metadata.managedFields, .metadata.finalizers, .metadata.annotations["pv.kubernetes.io/bind-completed"], .metadata.annotations["kubectl.kubernetes.io/last-applied-configuration"])' > /tmp/opencode/downloads-pvc.yaml
```

Verify:

```bash
jq -e '.spec.accessModes == ["ReadWriteOnce"] and .spec.csi.volumeHandle == "downloads" and .spec.persistentVolumeReclaimPolicy == "Retain" and (.spec.claimRef.uid == null)' /tmp/opencode/downloads-pv.yaml
jq -e '.spec.accessModes == ["ReadWriteOnce"] and .spec.volumeName == "downloads"' /tmp/opencode/downloads-pvc.yaml
```

Expected: both print `true`.

- [ ] **Step 3: Create and verify a pre-change Longhorn snapshot**

```bash
SNAP=downloads-pre-rwx-$(date -u +%Y%m%d%H%M%S)
printf '%s\n' "$SNAP" > /tmp/opencode/downloads-snapshot-name.txt
cat <<EOF | kubectl -n longhorn apply -f -
apiVersion: longhorn.io/v1beta2
kind: Snapshot
metadata:
  name: $SNAP
  namespace: longhorn
spec:
  volume: downloads
  createSnapshot: true
EOF
```

Verify (may take a minute):

```bash
SNAP=$(cat /tmp/opencode/downloads-snapshot-name.txt)
kubectl -n longhorn get snapshot "$SNAP" -o jsonpath='{.status.readyToUse}{"\n"}{.status.creationTime}{"\n"}{.status.size}{"\n"}'
```

Expected: `true`, then an ISO timestamp, then a positive size. Stop if `false` or empty.

- [ ] **Step 4: Record baseline contents**

```bash
POD=$(kubectl -n servarr get pods -o json | jq -r '.items[] | select(any(.spec.volumes[]?; .persistentVolumeClaim?.claimName=="downloads")) | select(.metadata.name|startswith("qbittorrent-vpn")) | .metadata.name' | head -1)
{
  echo "checksum:"
  kubectl -n servarr exec "$POD" -c qbittorrent -- sh -c 'find /downloads -maxdepth 3 | LC_ALL=C sort | sha256sum'
  echo "sample:"
  kubectl -n servarr exec "$POD" -c qbittorrent -- sh -c 'ls -la /downloads | head -40'
} | tee /tmp/opencode/downloads-before.txt
```

Expected: a sha256 line and a directory listing. No writes to the volume.

### Task 2: Freeze Argo CD and stop all writers

**Files:**
- Create: `/tmp/opencode/<app>-automated.json` for each of the six Applications

**Interfaces:**
- Consumes: nothing new.
- Produces: saved `automated` objects used by Task 7 Step 4 and Task 8; a quiet volume for Task 3.

- [ ] **Step 1: Check the clock against the hourly Cleaner**

```bash
date -u '+%Y-%m-%dT%H:%M:%SZ'
```

If UTC minute is 55 or later, wait until minute 5 of the next hour before continuing. The Cleaner runs at minute 0.

- [ ] **Step 2: Save and clear Argo automation**

```bash
for a in sonarr radarr bazarr bookshelf plex qbittorrent-vpn; do
  kubectl -n argocd get app "$a" -o json | jq -c '.spec.syncPolicy.automated // empty' > "/tmp/opencode/$a-automated.json"
  kubectl -n argocd patch app "$a" --type=merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
done
```

Verify:

```bash
for a in sonarr radarr bazarr bookshelf plex qbittorrent-vpn; do
  printf '%s: ' "$a"
  kubectl -n argocd get app "$a" -o jsonpath='{.spec.syncPolicy.automated}'
  echo
done
```

Expected: six lines with empty values after the colon. Stop if any still shows `map[...]` or JSON.

- [ ] **Step 3: Scale all six workloads to zero**

```bash
kubectl -n servarr scale deploy sonarr radarr bazarr bookshelf qbittorrent-vpn --replicas=0
kubectl -n servarr scale sts plex --replicas=0
```

Verify:

```bash
kubectl -n servarr get deploy sonarr radarr bazarr bookshelf qbittorrent-vpn -o custom-columns=NAME:.metadata.name,DESIRED:.spec.replicas,CURRENT:.status.replicas
kubectl -n servarr get sts plex -o custom-columns=NAME:.metadata.name,DESIRED:.spec.replicas,CURRENT:.status.replicas
```

Expected: `DESIRED` 0 for all six; wait until `CURRENT` is 0. If any Deployment has disappeared, the Cleaner ran: restore it from git, re-sync, then re-apply the automation patch and scale down again.

- [ ] **Step 4: Wait for detach**

```bash
kubectl -n servarr get pods -o json | jq -r '.items[] | select(any(.spec.volumes[]?; .persistentVolumeClaim?.claimName=="downloads")) | .metadata.name'
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.status.state}{"\n"}{.status.robustness}{"\n"}{.status.attachments}{"\n"}'
```

Expected: empty pod list; then `detached`, `healthy`, and empty attachments. Investigate stragglers; do not force detach.

- [ ] **Step 5: Check for a still-attached VolumeAttachment**

```bash
kubectl get volumeattachments -o json | jq -r '.items[] | select(.spec.source.persistentVolumeName=="downloads") | "\(.metadata.name) attached=\(.spec.attached // false) node=\(.spec.nodeName)"'
```

Expected: no output, or entries with `attached=false`. If any says `attached=true`, stop and ask before deleting that object.

### Task 3: Unbind the PVC and PV without deleting data

**Files:**
- Consumes: `/tmp/opencode/downloads-pv.yaml`, `/tmp/opencode/downloads-pvc.yaml` from Task 1.

**Interfaces:**
- Consumes: detached volume from Task 2.
- Produces: unbound Longhorn volume ready for `accessMode` patch.

- [ ] **Step 1: Delete the PVC and verify the PV is Released**

```bash
kubectl -n servarr delete pvc downloads
kubectl get pv downloads -o jsonpath='{.status.phase}{"\n"}'
```

Expected: `Released` after a short wait. Stop if the Longhorn volume CR disappears or the PV does not release.

- [ ] **Step 2: Verify the Longhorn volume still holds the data**

```bash
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.metadata.name}{"\n"}{.spec.size}{"\n"}{.status.state}{"\n"}{.status.robustness}{"\n"}'
```

Expected: `downloads`, `375809638400`, `detached`, `healthy`.

- [ ] **Step 3: Delete the PV and verify both objects are gone**

```bash
kubectl delete pv downloads
kubectl get pv downloads 2>&1 || true
kubectl -n servarr get pvc downloads 2>&1 || true
```

Expected: `NotFound` for both. Do not issue any `kubectl -n longhorn delete volume ...` command.

### Task 4: Convert the Longhorn volume to RWX

**Files:** none.

**Interfaces:**
- Consumes: unbound volume from Task 3.
- Produces: RWX volume with a running share-manager for Task 5.

- [ ] **Step 1: Patch the volume access mode**

```bash
kubectl -n longhorn patch volumes.longhorn.io downloads --type=merge -p '{"spec":{"accessMode":"rwx"}}'
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.spec.accessMode}{"\n"}'
```

Expected: `rwx`.

- [ ] **Step 2: Wait for the share-manager**

```bash
kubectl -n longhorn get sharemanagers.longhorn.io downloads -o jsonpath='{.status.state}{"\n"}{.status.endpoint}{"\n"}'
kubectl -n longhorn get pod share-manager-downloads -o jsonpath='{.status.phase}{"\n"}'
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.status.shareState}{"\n"}{.status.shareEndpoint}{"\n"}{.status.robustness}{"\n"}'
```

Expected: share-manager state `running` with an `nfs://` endpoint, pod `Running`, volume `shareState=running` with an endpoint, robustness `healthy`. This can take several minutes. If it fails to schedule or become Ready, stop and diagnose; do not continue.

### Task 5: Recreate the static RWX PV/PVC

**Files:**
- Create: `/tmp/opencode/downloads-rwx.yaml` — PV and PVC manifests

**Interfaces:**
- Consumes: RWX volume and running share-manager from Task 4.
- Produces: PVC `servarr/downloads` Bound RWX, unchanged claim name for all six charts.

- [ ] **Step 1: Write the static RWX manifests**

```bash
cat > /tmp/opencode/downloads-rwx.yaml <<'EOF'
apiVersion: v1
kind: PersistentVolume
metadata:
  name: downloads
spec:
  accessModes:
    - ReadWriteMany
  capacity:
    storage: 350Gi
  claimRef:
    apiVersion: v1
    kind: PersistentVolumeClaim
    name: downloads
    namespace: servarr
  csi:
    driver: driver.longhorn.io
    fsType: ext4
    volumeAttributes:
      numberOfReplicas: "1"
      staleReplicaTimeout: "30"
    volumeHandle: downloads
  persistentVolumeReclaimPolicy: Retain
  storageClassName: longhorn-static
  volumeMode: Filesystem
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: downloads
  namespace: servarr
  labels:
    recurring-job-group.longhorn.io/default: enabled
spec:
  accessModes:
    - ReadWriteMany
  resources:
    requests:
      storage: 375809638400
  storageClassName: longhorn-static
  volumeMode: Filesystem
  volumeName: downloads
EOF
```

Check the critical no-UID rule:

```bash
grep -n -A6 '^  claimRef:' /tmp/opencode/downloads-rwx.yaml
```

Expected: `name: downloads` and `namespace: servarr`, with no `uid` line in the following six lines.

- [ ] **Step 2: Apply the manifests**

```bash
kubectl apply -f /tmp/opencode/downloads-rwx.yaml
```

Expected: `persistentvolume/downloads created` and `persistentvolumeclaim/downloads created`.

- [ ] **Step 3: Verify binding**

```bash
kubectl get pv downloads -o custom-columns=NAME:.metadata.name,STATUS:.status.phase,ACCESS:.spec.accessModes,CLAIM:.spec.claimRef.name
kubectl -n servarr get pvc downloads -o custom-columns=NAME:.metadata.name,STATUS:.status.phase,VOLUME:.spec.volumeName,ACCESS:.spec.accessModes
```

Expected: PV `Bound` with `ReadWriteMany` and claim `downloads`; PVC `Bound` to volume `downloads` with `ReadWriteMany`.

### Task 6: Verify multi-node RWX access before restoring traffic

**Files:**
- Create: `/tmp/opencode/downloads-rwx-probe.yaml` — two temporary probe pods

**Interfaces:**
- Consumes: Bound RWX PVC from Task 5 and baseline from Task 1.
- Produces: proof that two nodes can write/read the same volume, and restored baseline.

- [ ] **Step 1: Create probe pods on two different nodes**

```bash
cat > /tmp/opencode/downloads-rwx-probe.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: downloads-rwx-probe-a
  namespace: servarr
spec:
  nodeName: framework-13-laptop
  restartPolicy: Never
  containers:
    - name: probe
      image: alpine:3.20
      imagePullPolicy: IfNotPresent
      command: ["sh", "-c", "sleep 3600"]
      volumeMounts:
        - name: downloads
          mountPath: /downloads
  volumes:
    - name: downloads
      persistentVolumeClaim:
        claimName: downloads
---
apiVersion: v1
kind: Pod
metadata:
  name: downloads-rwx-probe-b
  namespace: servarr
spec:
  nodeName: orinnx01.local
  restartPolicy: Never
  containers:
    - name: probe
      image: alpine:3.20
      imagePullPolicy: IfNotPresent
      command: ["sh", "-c", "sleep 3600"]
      volumeMounts:
        - name: downloads
          mountPath: /downloads
  volumes:
    - name: downloads
      persistentVolumeClaim:
        claimName: downloads
EOF
kubectl apply -f /tmp/opencode/downloads-rwx-probe.yaml
kubectl -n servarr wait --for=condition=Ready pod/downloads-rwx-probe-a pod/downloads-rwx-probe-b --timeout=300s
```

Expected: both pods Ready. If either stays Pending, check `kubectl -n servarr describe pod <name>` for mount errors before continuing.

- [ ] **Step 2: Cross-node sentinel test**

```bash
SENTINEL=rwx-probe-$(date -u +%s)
kubectl -n servarr exec downloads-rwx-probe-a -- sh -c "echo $SENTINEL > /downloads/.rwx-sentinel"
kubectl -n servarr exec downloads-rwx-probe-b -- cat /downloads/.rwx-sentinel
```

Expected: the exact `SENTINEL` string printed from pod B. Stop if missing or empty.

- [ ] **Step 3: Clean up sentinel and probes, then compare baseline**

```bash
kubectl -n servarr exec downloads-rwx-probe-a -- rm -f /downloads/.rwx-sentinel
kubectl delete -f /tmp/opencode/downloads-rwx-probe.yaml
POD=$(kubectl -n servarr get pods -o json | jq -r '.items[] | select(any(.spec.volumes[]?; .persistentVolumeClaim?.claimName=="downloads")) | select(.metadata.name|startswith("qbittorrent-vpn")) | .metadata.name' | head -1)
if [ -n "$POD" ]; then
  kubectl -n servarr exec "$POD" -c qbittorrent -- sh -c 'find /downloads -maxdepth 3 | LC_ALL=C sort | sha256sum'
fi
printf 'baseline:\n'
grep -A1 '^checksum:' /tmp/opencode/downloads-before.txt
```

Expected: the new checksum matches the baseline checksum. It is normal for no qBittorrent pod to exist yet at this point; if empty, repeat this check in Task 7 Step 2 after qBittorrent is back.

### Task 7: Restore traffic and Argo automation

**Files:**
- Consumes: `/tmp/opencode/<app>-automated.json` from Task 2.

**Interfaces:**
- Consumes: verified RWX PVC from Task 6.
- Produces: six healthy Applications with their original automation settings.

- [ ] **Step 1: Restore qBittorrent first and verify contents**

```bash
kubectl -n servarr scale deploy qbittorrent-vpn --replicas=1
kubectl -n servarr rollout status deploy/qbittorrent-vpn --timeout=300s
POD=$(kubectl -n servarr get pods -o json | jq -r '.items[] | select(.metadata.name|startswith("qbittorrent-vpn")) | select(.status.phase=="Running") | .metadata.name' | head -1)
kubectl -n servarr exec "$POD" -c qbittorrent -- sh -c 'find /downloads -maxdepth 3 | LC_ALL=C sort | sha256sum'
```

Expected: rollout complete; checksum matches Task 1 baseline. Also spot-check the qBittorrent UI/API that torrent resume state is intact.

- [ ] **Step 2: Restore the remaining five workloads**

```bash
kubectl -n servarr scale deploy radarr bazarr bookshelf sonarr --replicas=1
kubectl -n servarr scale sts plex --replicas=1
for d in radarr bazarr bookshelf sonarr; do
  kubectl -n servarr rollout status "deploy/$d" --timeout=300s
done
kubectl -n servarr rollout status sts/plex --timeout=300s
```

Expected: all rollouts complete. Verify no `FailedAttachVolume` events:

```bash
kubectl -n servarr get events --sort-by=.lastTimestamp | grep FailedAttachVolume || true
```

Expected: no recent `FailedAttachVolume` for `downloads`.

- [ ] **Step 3: Record the current Sonarr node before automation returns**

```bash
kubectl -n servarr get pods -o custom-columns=NAME:.metadata.name,NODE:.spec.nodeName | grep '^sonarr-'
```

Expected: note the node. If it is `orinnx01.local`, understand that the next step will self-heal it back to `framework-13-laptop` because tracked values still pin that host.

- [ ] **Step 4: Restore exact Argo automation settings**

```bash
for a in sonarr radarr bazarr bookshelf plex qbittorrent-vpn; do
  auto=$(cat "/tmp/opencode/$a-automated.json")
  if [ -n "$auto" ]; then
    kubectl -n argocd patch app "$a" --type=merge -p "{\"spec\":{\"syncPolicy\":{\"automated\":$auto}}}"
  fi
done
```

Verify against saved values:

```bash
for a in sonarr radarr bazarr bookshelf plex qbittorrent-vpn; do
  now=$(kubectl -n argocd get app "$a" -o json | jq -c '.spec.syncPolicy.automated // empty')
  saved=$(cat "/tmp/opencode/$a-automated.json")
  if [ "$now" = "$saved" ]; then echo "$a ok"; else echo "$a MISMATCH now=$now saved=$saved"; fi
done
```

Expected: six `ok` lines. Stop on any `MISMATCH`.

- [ ] **Step 5: Final health check**

```bash
kubectl -n argocd get app sonarr radarr bazarr bookshelf plex qbittorrent-vpn
kubectl -n servarr get pods
kubectl -n servarr get pvc downloads
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.spec.accessMode}{"\n"}{.status.shareState}{"\n"}{.status.robustness}{"\n"}'
kubectl -n longhorn get pod share-manager-downloads -o jsonpath='{.status.phase}{"\n"}'
```

Expected: six Applications Synced/Healthy; six consumer pods Running; PVC `Bound` `RWX`; volume `rwx`, `running`, `healthy`; share-manager `Running`.

### Task 8: Rollback

**Files:**
- Consumes: all saved files from Tasks 1 and 2.

**Interfaces:**
- Consumes: whatever state the cutover reached.
- Produces: original RWO state if stopped before traffic restore.

- [ ] **Step 1: Before the `accessMode` patch (Task 4), roll back to the original objects**

```bash
kubectl apply -f /tmp/opencode/downloads-pv.yaml
kubectl apply -f /tmp/opencode/downloads-pvc.yaml
kubectl -n servarr get pvc downloads -o jsonpath='{.status.phase}{"\n"}{.spec.accessModes}{"\n"}'
```

Expected: `Bound`, `ReadWriteOnce`. Then scale the six workloads back to 1 and restore automation as in Task 7 Steps 2 and 4.

- [ ] **Step 2: After the `accessMode` patch, reverse it before rebinding**

Scale all six workloads to 0 again, wait for the share-manager to detach the volume, then:

```bash
kubectl -n longhorn patch volumes.longhorn.io downloads --type=merge -p '{"spec":{"accessMode":"rwo"}}'
kubectl -n longhorn get volumes.longhorn.io downloads -o jsonpath='{.spec.accessMode}{"\n"}{.status.shareState}{"\n"}'
```

Expected: `rwo`, empty share state. Do not do this while a share-manager or consumer pod is mounted.

- [ ] **Step 3: Restore original PV/PVC and traffic**

```bash
kubectl apply -f /tmp/opencode/downloads-pv.yaml
kubectl apply -f /tmp/opencode/downloads-pvc.yaml
kubectl -n servarr get pvc downloads -o jsonpath='{.status.phase}{"\n"}{.spec.accessModes}{"\n"}'
```

Expected: `Bound`, `ReadWriteOnce`. Then scale the six workloads to 1 and restore automation as in Task 7 Steps 2 and 4.

- [ ] **Step 4: If data looks wrong at any point**

Stop. Keep the volume unbound, do not delete the Longhorn volume CR, and use the snapshot name in `/tmp/opencode/downloads-snapshot-name.txt` as the in-volume rollback aid. Escalate to a human before any restore operation.
