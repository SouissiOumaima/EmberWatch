# Model card: M2 frame-level smoke detector (YOLO + SAHI)

Owner: member 2 (Wiem). Model name and version: `yolo-smoke@0.1` (weights
`runs/frame_detection/yolov8s_smoke-2/weights/best.pt`, SHA-256
`353ad53d710c9782f58a6c5c50cc5c6ece1e6a15df6795715b180599c7ba4fb0`, not in Git).

Every number below comes from a file written by a script of this repository; the command to
reproduce it is given with each table.

## Intended use

Single-frame smoke boxes on fixed wildfire cameras, with sliced inference (SAHI) for small,
distant plumes. It is the frame-level baseline of the project: with the k-of-n persistence rule
it gives the "YOLO + persistence" baseline required by the specification (I4), against which
M3 (member 1) is compared. It is not the alerting model of the platform.

## Data

- **D-Fire** (smoke class only; the fire class is dropped). Converted to YOLO by
  `scripts/frame_detection/prepare_dfire.py`, seed 0: 14 122 train, 3 099 val, 4 306 test
  images (21 527 in all); 7 794 / 1 756 / 2 315 smoke boxes; 7 228 / 1 549 / 2 225 images
  without smoke. No image is in two splits.
- **Label fixes**: some D-Fire boxes spill over the image edge (8 test boxes with w or h above 1,
  whose 4 images Ultralytics dropped as corrupt, and 220 more smoke boxes with a corner outside
  the image). Box corners are clipped to the image and boxes left with no area are dropped
  (commit 559b0d1); boxes already inside the image are copied unchanged.
- **Near-duplicates** (pHash, 64 bits, Hamming distance <= 4): 1 973 of the 4 306 test images
  (45.8 %) have a near-duplicate in train (consecutive video frames, same fixed cameras). The
  D-Fire test split is therefore optimistic; a second test set without those images (2 333
  images) is evaluated too.
- **FIgLib** (HPWREN) is used for evaluation only, through the I1 split file
  (`contracts/figlib_splits.csv`): 74 val and 74 test sequences, frames preprocessed to
  1040 x 1856 (resize, sky crop) by member 1's download script.

Source: `data/processed/smoke_boxes/report.json`.

## Training

YOLOv8s pretrained on COCO (`yolov8s.pt`), Ultralytics defaults otherwise: 640 px, batch 16,
lr0 0.01, optimizer `auto`, mosaic (off for the last 10 epochs), AMP, seed 0, patience 20,
100 epochs planned, on an RTX 3050 6 GB laptop GPU. The run stopped after epoch 69 of 100 (a
memory crash); the checkpoint kept is the best one by Ultralytics fitness, **epoch 61** (val
mAP@0.5 0.832, mAP@0.5:0.95 0.526).

Sources: `runs/frame_detection/yolov8s_smoke-2/args.yaml` and `results.csv`.
Command: `python scripts/frame_detection/train_yolo.py` (see its `--help`).

## Results on D-Fire test

| Test set | Images | mAP@0.5 | mAP@0.5:0.95 | Precision | Recall |
|---|---|---|---|---|---|
| Full test split | 4 306 | 0.837 | 0.520 | 0.834 | 0.796 |
| Without train near-duplicates | 2 333 | 0.823 | 0.526 | 0.828 | 0.782 |

Precision and recall at the confidence that maximises F1 (Ultralytics `val`). Even the second
set can contain cameras seen in training, so neither number measures unseen cameras.

## Throughput (batch 1, 640 px, image read + preprocess + forward + NMS)

| Device | Images/s | Inference ms/image |
|---|---|---|
| RTX 3050 6 GB laptop GPU | 75.7 | 7.4 |
| Intel CPU (8 threads) | 15.3 | 57.8 |

Sliced inference (SAHI, 640 px slices, 20 % overlap, plus a full-frame pass) on a 1040 x 1856
FIgLib frame, with JPEG decoding and preprocessing: 0.25 to 0.33 s per frame on the GPU (two runs
of 50 frames: 0.253 and 0.333 s, the laptop was also busy; two more runs with the GPU idle on
10 December: 0.251 and 0.287 s), 1.22 s per frame on the CPU (one run of 20 frames). The live
demo replay measured 0.315 to 0.336 s per frame with the GPU idle (`docs/demo.md`). Both are well under the one-frame-per-minute rate of the cameras.
Command: `python scripts/frame_detection/time_sahi_figlib.py --device cuda:0 --frames 50`
(and `--device cpu --frames 20`).

Source: `data/processed/smoke_boxes/eval_dfire_report.json`.
Command: `python scripts/frame_detection/eval_dfire.py`.

## Results on FIgLib (work package 2.4, I4)

Detector run with SAHI (640 px slices, 20 % overlap, full-frame pass, NMS / IoU 0.5, confidence
>= 0.05) on every frame of the 74 val and 74 test sequences (5 786 and 5 611 frames, complete
download; one empty val frame served by HPWREN is left out). The single-frame score is the best
box confidence (0 without box). The persistence score at t is the k-th largest single-frame
score of the last n frames up to t (strictly online; `score >= threshold` is exactly the
`KOfNAlertRule` condition).

**Selection on val only** (frame-level F1, grid n = 1..5, threshold over the observed scores),
frozen in `persistence_selection.json` before the test file is read. Only rules with k >= 2 can
be chosen: the specification defines persistence as smoke "detected in k of the last n frames".

| Rule | k | n | Threshold | Val F1 |
|---|---|---|---|---|
| Single frame | 1 | 1 | 0.1272 | 0.695 |
| **Chosen, k >= 2 (exported in I4)** | 2 | 5 | 0.1534 | 0.703 |
| First selection, any k (discarded) | 1 | 5 | 0.2856 | 0.718 |

**Change of selection, decided after seeing test results.** The first run let k = 1 and chose
1 of 5. That rule only stretches each single detection over the window; it does not require
the detection to repeat, so it does not match the specification's definition and was discarded.
The k >= 2 restriction was decided **after** the test results of 1 of 5 had been seen. The
choice inside the restricted grid still uses val only, but the test set is not blind to the
decision to restrict the grid. Both results are shown below.

**Test** (74 sequences, 5 611 frames; "unseen cameras" = 32 sequences whose camera viewpoint is
in neither train nor val):

| Subset | Rule | Precision | Recall | F1 | AP | FA seq. | FA / camera-day | Detected seq. | Median delay (min) |
|---|---|---|---|---|---|---|---|---|---|
| all | single frame | 0.734 | 0.758 | 0.746 | 0.836 | 0.622 | 85.5 | 0.986 | 1.0 |
| all | **2 of 5 (I4)** | 0.751 | 0.761 | 0.756 | 0.849 | 0.405 | 23.9 | 0.973 | 4.0 |
| all | 1 of 5 (discarded) | 0.835 | 0.705 | 0.764 | 0.852 | 0.297 | 20.0 | 0.946 | 4.0 |
| unseen cameras | single frame | 0.816 | 0.797 | 0.806 | 0.898 | 0.625 | 70.8 | 0.969 | 2.0 |
| unseen cameras | **2 of 5 (I4)** | 0.835 | 0.794 | 0.814 | 0.905 | 0.250 | 16.7 | 0.969 | 4.0 |
| unseen cameras | 1 of 5 (discarded) | 0.895 | 0.751 | 0.816 | 0.914 | 0.219 | 12.9 | 0.969 | 4.0 |

Precision / recall / F1 are image by image (label 1 when offset_s >= 0), for the online decision
`score >= threshold`. Sequence columns follow M3's protocol (member 1's evaluation):
`KOfNAlertRule` on the single-frame scores, run separately before ignition and from ignition on.
FA seq. = share of sequences with an alert before ignition; FA / camera-day = those alerts per
day of camera time observed before ignition; delay = offset of the first alert from ignition.

Reading:

- 2 of 5 cuts false alarms per camera-day by 72 % (85.5 to 23.9) and the share of sequences
  with a false alarm from 62 % to 41 %, for 1 fewer detected sequence out of 74 (0.986 to
  0.973) and a median delay of 4 min instead of 1.
- The discarded 1 of 5 has fewer false alarms (20.0 per camera-day) but misses more sequences
  (0.946); its gain comes mostly from a higher threshold, not from persistence.
- 41 % of the test sequences still have at least one alert before ignition: the frame detector
  is far from usable alone, which is the point of M3 and M4.
- The unseen-camera subset is not worse than the whole test split; it is smaller (32 sequences)
  and its numbers are noisier.

I4 file: `data/processed/frame_detection/frame_predictions.csv` (not in Git, sent to member 1),
5 611 rows, `model_version` `yolo-smoke-sahi-k2of5@0.1`, SHA-256
`41b2b71fe4c50110d98d0646d46ec685738daea6e97848bdc06f5b6ef86d86c3`. It replaces the first
export (`yolo-smoke-sahi-k1of5@0.1`, SHA-256 `d950b3c1...`), which must not be used.

Commands:

```
python scripts/frame_detection/predict_figlib.py --split val test
python scripts/frame_detection/persistence_figlib.py
```

Sources: `data/processed/frame_detection/figlib_persistence_report.{md,json}` and
`persistence_selection.json`.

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

## Limits

- Trained on D-Fire only: FIgLib cameras, image size and the long-range, thin plumes of HPWREN
  are out of its training distribution; FIgLib numbers above measure that transfer.
- D-Fire test numbers are optimistic (near-duplicates, same cameras).
- The training run did not finish (69 of 100 epochs); a complete run might do slightly better.
- One class (smoke); fire and night images are not targeted.
- **No position consistency between frames**: the persistence score uses the best box
  confidence of each frame, wherever the box is; two detections at different places in the
  window count as persistent. The specification's "at the same place" is not implemented.
- **FIgLib frame labels underestimate recall**: a frame is positive from offset_s >= 0, but
  smoke is often not visible in the first minutes after ignition, so some "positive" frames
  show no smoke. Delays are measured from ignition, not from the first visible smoke.
- The k >= 2 restriction was decided after seeing test results (see above).
- No hard-negative mining or retraining on false alarms yet (see the M4 card).
