# ThinkingCap Heretic Halogen weights — design

Date: 2026-12-10
Status: approved approach (side-by-side subdir, model id kept)

## Intent

Swap the Halogen-served Qwen4-35B-A3B weights from peonist's stock HT4 pack
(`peonist-ai/halogen-qwen4-35b-a3b-ht4`) to
`johnlockejrr/ThinkingCap-Qwen4-35B-A3B-Heretic-ht4-HGN`: the bottlecapai
ThinkingCap finetune with yanauto's Heretic `edit_basis` abliteration applied
at BF16, converted to the same Halogen HT4/pk16 `.hgn` layout.

## Why (evidence)

Basalt leaderboard (DGX Spark, one run per scenario): Heretic-ThinkingCap
scores 94.5% quality vs stock 97.3% (state tracking 89.9 vs 100, MMLU-Pro
82 vs 87.3); prefill/decode are tied (64k prefill 3044 vs 3015 tok/s, decode
×1 104 vs 106 tok/s). The reason to switch is behavior — ThinkingCap token
efficiency and Heretic's reduced refusals — not quality or throughput.
Operator accepted that trade-off when picking this approach.

## Goals

- Halogen serves ThinkingCap-Heretic weights after a human Argo CD sync.
- Instant rollback: the stock pack stays on the PVC untouched; reverting is
  a two-env-value flip (or PR revert), no re-download.
- No downstream changes: kagent ModelConfigs and provider keep using model
  id `halogen-qwen4-35b-a3b`.

## Non-goals

- No Halogen version bump (stays 0.22.4; draft-head v2 needs 0.22.4+).
- No sizing changes (CTX/KV pool/slots/memory unchanged — same 18.4 GiB
  weights class, same HT4 layout).
- No model-id rename, no kagent changes.
- No live-cluster mutation by an agent (no sync, no PVC writes). A human
  syncs after merge and handles any manual file copies noted below.

## Constraints (verified)

- Filenames in the new repo are identical to peonist's
  (`qwen4-35b-a3b-ht4.hgn`, `-ngram`, `qwen4-35b-a3b-drafter-v2.hgn`,
  `qwen4-35b-a3b-vision.hgn`, `tokenizer/`).
- Halogen 0.22.4 entrypoint (`deploy/entrypoint.sh`, `maybe_download`):
  if `HALOGEN_CHECKPOINT` exists, only missing companions are fetched.
  Replacing in place therefore requires deleting the old files first or
  it silently keeps serving stock weights. `HALOGEN_DOWNLOAD` writes into
  `dirname(HALOGEN_CHECKPOINT)`, including `tokenizer/` beside it.
- `ollama-data` PVC is tracked at 200Gi
  (`apps/ai/llamacpp/pvc.yaml`), shared with the 64 GiB Halogen disk cache
  cap and the parked llama.cpp GGUF. Live inventory 2026-12-10 found only
  33G free — less than the new pack (~38 GiB) — with 22G of it the orphaned
  swift-qwen3.8-27b GGUF blob. Per explicit operator instruction that blob
  (and its stale HF cache metadata) was deleted first, leaving 54G free;
  re-verify headroom at sync time. The tracked ollama values no longer
  reference that model, so it cannot be re-pulled by unparking ollama.
- First start in a fresh directory downloads ~40 GB: the pod stays unready
  until done (readiness tolerates ~6 min, liveness ~20 min, then the pod
  restarts and `hf download` resumes). Expect a long first start.
- 0.22.4's qwen4a3 download plan lists checkpoint + n-gram only; the
  vision tower and drafter-v2 may not be fetched into a fresh directory.
  Vision file is byte-identical stock (Heretic edit skipped vision), so a
  human can copy it (and the drafter, if absent) from the stock directory
  after first download completes — or leave vision off if the startup log
  shows it is not required.

## Approaches considered

1. **Replace in place** — change only `HALOGEN_DOWNLOAD`; same checkpoint
   path. Smallest diff, but a no-op until a human deletes the old `.hgn`
   files on the PVC, and rollback means re-downloading 40 GB.
2. **Side-by-side subdir (chosen)** — point `HALOGEN_CHECKPOINT` and
   `HALOGEN_TOKENIZER` into `/root/.ollama/thinkingcap-heretic/`, set
   `HALOGEN_DOWNLOAD` to the new repo. Entrypoint fresh-downloads there;
   stock pack remains for rollback. Costs ~40 GB extra PVC space until
   the stock pack is deleted post-validation.
3. **Keep stock** — Basalt's quality leader; rejected by the operator.

## Changes

- `charts/halogen/values.yaml` (config section only):
  - `HALOGEN_DOWNLOAD` → `johnlockejrr/ThinkingCap-Qwen4-35B-A3B-Heretic-ht4-HGN`
  - `HALOGEN_CHECKPOINT` → `/root/.ollama/thinkingcap-heretic/qwen4-35b-a3b-ht4.hgn`
  - `HALOGEN_TOKENIZER` → `/root/.ollama/thinkingcap-heretic/tokenizer`
  - Comments updated (weights provenance, rollback note, PVC size 200Gi).
  - `HALOGEN_MODEL_ID`, sizing, image tag 0.22.4 unchanged.
- `AGENTS.md` LLM-inference bullet + `README.md` model sentence updated to
  match (per AGENTS.md definition of done).
- No Application, kagent, or values-overlay changes.

## Verification

- `helm template` render of `charts/halogen` with
  `apps/ai/values/halogen.yaml` (needs app-template 3.5.1 dependency);
  confirm env values in the rendered ConfigMap.
- `git diff --check`; YAML parse of the edited values.
- Post-sync (human): startup log shows the download into
  `thinkingcap-heretic/`, `working memory` / `host memory left` lines
  sane, `/v1/models` serves `halogen-qwen4-35b-a3b`, vision present or
  consciously dropped, PVC headroom checked before deleting stock pack.

## Rollback

Revert the PR (or flip the three env values back to the stock paths);
Halogen restarts on the untouched stock pack. Delete
`/root/.ollama/thinkingcap-heretic/` only after deciding to stay.
