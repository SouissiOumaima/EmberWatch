# Model card (draft): M4 false alarms

Owner: member 2 (Wiem). Status: **draft, mostly not done**. This card says what exists and what
does not; nothing below should be read as a result that was not computed.

## Goal (specification)

Reduce false alarms per camera-day by 30 % at equal recall, with a taxonomy of false alarms,
hard-negative mining, and a comparison with the M3 predictions (I4 file shared by member 1 in
week 6).

## Taxonomy (proposed to the team, not yet adopted)

| Code | Meaning |
|---|---|
| `cloud` | Cloud |
| `fog_low_cloud` | Fog or low cloud |
| `haze` | Haze |
| `dust` | Dust (wind) |
| `sun_glare` | Sun glare, reflections |
| `lens_obstruction` | Dirt, drops or insects on the lens |
| `industrial_agricultural_smoke` | Industrial or agricultural smoke (not a wildfire) |
| `vehicle_dust` | Dust raised by vehicles |
| `other` | Anything else |

Where the list currently lives, and how far each place is from it:

| Place | State |
|---|---|
| `frontend/src/constants/dismissReasons.js` | The 9 codes above, in one constant (operator drop-down when dismissing). |
| `contracts/openapi.yaml`, `Decision.reason_code` | The nine M4 codes (I3 v1.1, branch `feature/m4-taxonomy`, waiting for the team's agreement before its PR). The dashboard sends the code itself. |
| `backend/app/alerts/service.py`, `ReasonCode` | Same nine codes; a test checks contract, backend and `FalseAlarmCategory` agree. The decision log stores the code in `reason_code` (`String(32)`). |
| `src/emberwatch/frame_detection/false_alarms.py`, `FalseAlarmCategory` | The 9 codes above. Single Python source: the gallery list (`error_gallery.M4_CATEGORIES`) is built from it, and `tests/frame_detection/test_false_alarm_taxonomy.py` checks that the frontend constant holds the same codes in the same order. |

## What is done

- Taxonomy proposal (above) and the operator drop-down that records a reason for every dismissal.
- Reference false-alarm level of the frame detector on FIgLib test, before any M4 work: see
  "Baseline" below (computed by `scripts/frame_detection/persistence_figlib.py`).
- False-positive gallery on FIgLib val and test (2 181 boxes, 271 groups, 87 sequences), with a
  category proposed per group and marked "proposée par IA, à valider", and a validation sample of
  57 groups with its button page (`scripts/frame_detection/error_gallery_figlib.py`,
  `gallery_validation.py`). No breakdown by category is computed before the human validation.
- Analysis curves on FIgLib test: frame precision-recall, false alarms per camera-day against
  the median delay, and where false positives occur (hour, camera, box size). See "Analysis
  curves" below.
- Machine part of the hard-negative mining (FIgLib train), see below.
- Comparison script M2 vs M3 (`scripts/frame_detection/compare_m2_m3.py`), tested on synthetic
  I4 files.

## What is not done (limits)

- **Hard-negative mining**: the machine part is done. 120 FIgLib train sequences (round robin
  over cameras, seed 0); 114 of them have frames more than 10 minutes before ignition (3,357
  frames, 102 cameras), and 1,064 of these frames (70 sequences) hold a box at the retained
  threshold. 348 tiles were cut, in 147 groups from 67 cameras (at most 22 per sequence: the
  3-frames-per-group cap binds before the 30-tile cap). Sources:
  `data/interim/frame_detection/figlib_detections_train.csv`,
  `data/interim/frame_detection/hard_negatives/revue_tuiles.csv` (not in Git). The tiles still
  need the human review (`revue.html`); the detector was not retrained on reviewed tiles, so no
  hard negative has been used for a result yet.
- **Provisional fine-tuning (technical run only)**: see "Provisional fine-tuning" below.
  It used the unreviewed tiles and is **not a result**.
- **-30 % false alarms at equal recall**: not attempted, so not reached. There is no measured
  reduction to report.
- **Comparison with M3**: needs member 1's M3 predictions in the I4 format; not received.
- **Breakdown of false alarms by category**: waits for the validation of the gallery sample;
  the proposed categories are not results.

## Baseline

False-alarm level of the frame detector on FIgLib test (74 sequences), before any M4 work, from
`python scripts/frame_detection/persistence_figlib.py` (details in the M2 card):

| Rule (chosen on val) | FA / camera-day | Sequences with an alert before ignition | Detected sequences |
|---|---|---|---|
| Single frame, threshold 0.127 | 85.5 | 62.2 % | 98.6 % |
| **2 of 5, threshold 0.153 (I4)** | 23.9 | 40.5 % | 97.3 % |
| 1 of 5, threshold 0.286 (discarded, k = 1) | 20.0 | 29.7 % | 94.6 % |

The -30 % target would be measured from such a reference, at equal recall. FIgLib negatives are
the frames before ignition of fire sequences; they carry no false-alarm category, so these
false alarms are not broken down by the taxonomy.

## Four detectors with the M3 protocol (FIgLib test, 74 sequences)

The same protocol is applied to the four detectors, from their I4 files on val and test (5,786
and 5,611 frames each, the same frames for all four). It is member 1's own evaluation code
(`src/emberwatch/temporal_detection/evaluate.py` on `origin/feature/temporal-detection-m3`, read
with `git show` and run unchanged; SHA-256 of the file `ace5d7af…53eb6`):

- alert rule 2 of the last 3 scores >= threshold (`KOfNAlertRule`), run separately before and
  after ignition (fresh start at ignition); an alert before ignition is a false alarm;
- threshold chosen on val only, on member 1's grid (0.05 to 0.95 by 0.05, then 0.97, 0.98,
  0.99), as the one with the best sequence F1 (ties: the highest), as in his `train_m3.py`;
- sequence recall = share of sequences detected after ignition; sequence precision = detected
  sequences / (detected sequences + sequences with a false alarm); time to detection (TTD) =
  minutes from the labelled ignition to the first alert after it, over detected sequences;
  false alarms per camera-day = alerts before ignition / camera time observed before ignition;
  frame AUC = his rank-based ROC AUC of the frame scores (independent of the threshold).

**Check of the script:** it finds member 1's thresholds (0.70 for the baseline, 0.95 for M3)
and all his "tuned" test metrics of `m3_t5_metrics.json` (sequence metrics and frame AUC)
exactly. The input files match the SHA-256 he sent.

| Model (I4 `model_version`) | Threshold (val) | Detected seq. | Precision seq. | Recall seq. | F1 seq. | Seq. with FA | FA / camera-day | Mean TTD | Median TTD | Frame AUC |
|---|---|---|---|---|---|---|---|---|---|---|
| Baseline ResNet-34 (`baseline-resnet34@0.1`, member 1) | 0.70 | 67 / 74 | 0.882 | 0.905 | 0.893 | 9 | 7.8 | 8.12 min | 5.00 min | 0.858 |
| M3 (`m3-lstm-transformer-t5@0.1`, member 1) | 0.95 | 67 / 74 | 0.848 | 0.905 | 0.876 | 12 | 8.3 | 8.14 min | 5.00 min | 0.874 |
| M2 single frame (`yolo-smoke-sahi-frame@0.1`) | 0.40 | 63 / 74 | 0.840 | 0.851 | 0.846 | 12 | 7.8 | 9.54 min | 6.00 min | 0.800 |
| M2 2 of 5, double persistence (same scores + 2 of 5) | 0.40 | 63 / 74 | 0.840 | 0.851 | 0.846 | 12 | 8.3 | 9.48 min | 6.57 min | 0.815 |

Source: `data/processed/frame_detection/m4_protocol_comparison.json`, from
`python scripts/frame_detection/m4_protocol_compare.py --hadil-dir ../data/interim/hadil_m3
--check-metrics ../data/interim/hadil_m3/m3_t5_metrics.json` (member 1's files are not in Git).

Reading:
- Under this protocol, member 1's ResNet-34 baseline has the best sequence F1 (0.893), then M3
  (0.876), then M2 (0.846). The baseline and M3 detect 67 of the 74 test sequences, M2 63.
- False alarms per camera-day are close: 7.8 (baseline, M2 single frame) and 8.3 (M3, M2 2 of 5).
  M2 alerts later: mean TTD 9.54 min against 8.12 to 8.14 min.
- M2 has the lowest frame AUC (0.800). Its score is the confidence of its best box, and 22.8 %
  of the test frames have no box at confidence >= 0.05, so a score of exactly 0 (none for the
  two ResNet-34 models); the AUC treats all of them as ties.
- The 2-of-5 row applies the 2-of-3 rule on scores that already carry a persistence (double
  persistence): comparison only, the single-frame row is the fair one.
- 74 test sequences: one sequence is 1.4 points of recall, and the gaps above are 4 sequences
  (detection) and 3 sequences (false alarms). No significance test was run.
- An earlier run (`m3_protocol_figlib.py`, 10 December) searched the threshold among the
  observed scores instead of member 1's grid: threshold 0.413, F1 0.851, 7.2 false alarms per
  camera-day for M2 single frame. Member 1's grid is part of his protocol, so the table above
  replaces it.
- Different operating point from the M2 baseline table (rule 2 of 5, threshold 0.1534 chosen by
  frame F1 on val, 23.9 false alarms per camera-day): the false alarms are counted the same way
  (`persistence_baseline.sequence_metrics`, rule restarted at ignition, alerts before ignition
  over the camera time observed before ignition), but the rule and the threshold differ. With
  that function, M2 at 2 of 3 and 0.40 gives 7.77 false alarms per camera-day, 63 of 74 fires,
  median delay 6.0 min; at 2 of 5 and 0.1534, 23.86, 72 of 74, median delay 4.0 min (FIgLib
  test, recomputed on 2026-12-20 from `figlib_detections_test.csv`): the lower threshold buys
  9 detected fires and 2 minutes for about 3 times more false alarms.

## Analysis curves (FIgLib test)

Command: `python scripts/frame_detection/analysis_figlib.py` (figures in `docs/figures/`,
numbers in `data/processed/frame_detection/figlib_analysis.json` and the CSV files next to it).
Thresholds come from val (`persistence_selection.json`); the curves only describe the test.

- `m2_pr_curve_test.png`: frame-level precision-recall of the single-frame score and of the
  2-of-5 persistence score, with the val operating points (single frame: precision 0.734,
  recall 0.758; 2 of 5: precision 0.751, recall 0.761). The persistence curve is at or above the
  single-frame curve over most of the recall range.
- `m2_fa_vs_delay_test.png`: false alarms per camera-day against the median delay after
  ignition, one point per threshold (thresholds that still detect at least half of the
  sequences). At the val operating points: 85.5 FA / camera-day for 1.0 min (single frame),
  23.9 for 4.0 min (2 of 5). For the same median delay, 2 of 5 gives fewer false alarms than the
  single frame on most of the curve, except around 4 to 5 minutes where the two are close and
  the single frame is slightly lower.
- `m2_fp_by_hour_test.png`, `m2_fp_by_camera_test.png`, `m2_fp_by_size_test.png`: frames before
  ignition with at least one box >= 0.1534 (the retained threshold): 675 of 2 594 frames, 997
  boxes; 11 of the 36 test cameras that have frames before ignition (41 test cameras in
  all) have none.
  - **By camera** the false positives are concentrated: `smer-tcs9-mobo-c` 40 / 40 frames,
    `stgo-e-mobo-c` 35 / 40, `ws-w-mobo-c` 31 / 39, `smer-tcs10-mobo-c` 26 / 40,
    `bm-s-mobo-c` 96 / 160. A camera with a false positive on every frame points to a fixed
    object or to smoke before the labelled ignition, to check in the gallery.
  - **By hour** (local time): most frames are between 9:00 and 15:00, where 19 % to 33 % of the
    frames have a false positive; the early and late hours have too few frames (3 to 39) to
    conclude.
  - **By box size**: no false-positive box below 16 px, 2.5 % between 16 and 32 px, 21.3 %
    between 32 and 64, 29.9 % between 64 and 128, 17.1 % between 128 and 256, 29.3 % from
    256 px on. Most false positives are therefore not tiny SAHI artefacts.

## Documented operating points (FIgLib, 2 of 5 rule)

Functional requirement of M4: operating points the operator can choose from, with what to expect.
For each target frame recall, the threshold is the highest one reaching that recall **on val**;
the val values are what to expect, the test values what was measured. Same command as above
(`analysis_figlib.py`, section "operating points" of `figlib_analysis.json`).

| Target recall | Threshold (val) | Precision val / test | Recall val / test | FA / camera-day val / test | Median delay val / test (min) | Detected sequences val / test |
|---|---|---|---|---|---|---|
| 0.70 | 0.1573 | 0.700 / 0.754 | 0.701 / 0.756 | 22.9 / 24.4 | 3.0 / 4.0 | 89.2 % / 97.3 % |
| 0.75 | 0.1100 | 0.648 / 0.702 | 0.750 / 0.818 | 29.4 / 30.0 | 2.0 / 2.8 | 90.5 % / 97.3 % |
| 0.80 | 0.0570 | 0.572 / 0.625 | 0.800 / 0.905 | 30.9 / 34.4 | 1.0 / 1.0 | 94.6 % / 98.6 % |
| 0.90 | not reachable on val | | | | | |

Reading:
- The test values are better than the val values at the same threshold (higher recall and
  precision, more sequences detected): the test split is easier than val for this detector.
  The expected values from val are therefore cautious, but the gap shows that one split is not
  enough to promise a precise level.
- A frame recall of 0.90 is not reachable on val: the detector keeps no box below a confidence
  of 0.05, so some smoke frames always score 0. Going higher would need a lower confidence
  floor (and a new SAHI run).
- The retained F1 point (threshold 0.1534) sits between the first two rows: val recall 0.706,
  test recall 0.761, 23.9 FA / camera-day on test.
- Between the 0.75 and 0.80 rows the threshold drops from 0.110 to 0.057, close to the
  confidence floor: the last recall points are expensive in false alarms.

## Provisional fine-tuning (technical run only, not a result)

**Provisional trial without human review of the tiles: do not quote it as a result.** It only
checks that the fine-tuning runs (memory, time per epoch, checkpoints); it will be redone after
the review of the tiles.

- Data: D-Fire train (14,122 images) + 106 mined tiles without boxes, taken from the
  unreviewed tiles more than 30 minutes before ignition (45 sequences), to limit real smoke
  (`scripts/frame_detection/build_hn_dataset.py --unreviewed --max-offset -1800`, manifest in
  `data/processed/smoke_boxes_hn_provisoire/manifest.json`, not in Git).
- Training: from `best.pt`, SGD, lr0 0.001, batch 8, 2 workers, checkpoint every epoch, run
  folder `runs/frame_detection/yolov8s_smoke_hn_provisoire/`.
- Attempt 1 (10 Dec, morning): crashed at start-up, DataLoader worker error WinError 1455
  (Windows pagefile too small).
- Attempt 2: epoch 1 completed, 1,779 iterations in 31 min 49 s (1.1 s per iteration, batch 8,
  2 workers). GPU memory: 1.85 GB reported by Ultralytics, 2,275 MiB peak in `nvidia-smi`
  (sampled every 30 s, log `../_wiem_tools/gpu_mem_provisoire.csv`, not in Git). Training
  losses at the end of epoch 1: box 0.954, cls 0.699, dfl 1.165.
- The disk guard stopped the run at 10:42:21, right after epoch 1 and **before** the validation
  pass and the checkpoint save: free space on C: fell from 1,736 MB to 256 MB within 30 s.
  So there is **no checkpoint**, no `results.csv`, and the saving of checkpoints is **not
  verified**. No FIgLib evaluation was run.
- What this run shows: the fine-tuning fits in memory with batch 8 and takes about 32 minutes
  per epoch on this machine, so 20 epochs would take about 11 hours. The real fine-tuning comes
  after the human review of the tiles, with enough free disk for the checkpoints (about 45 MB
  each).

