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

## Sequence metrics with the M3 protocol (FIgLib test, 74 sequences)

To compare M2 with M3 on equal terms, the sequence metrics below come from member 1's own
evaluation code (`src/emberwatch/temporal_detection/evaluate.py` on
`origin/feature/temporal-detection-baseline`, read with `git show` and run unchanged; SHA-256 of
the file `ace5d7af…53eb6`), applied to M2's I4 scores:

- alert rule 2 of the last 3 scores >= threshold, run separately before and after ignition
  (fresh start at ignition); an alert before ignition is a false alarm;
- sequence recall = share of sequences detected after ignition; sequence precision = detected
  sequences / (detected sequences + sequences with a false alarm);
- time to detection (TTD) = offset of the first alert after ignition, in minutes, over detected
  sequences; false alarms per camera-day = alerts before ignition per day of observed
  pre-ignition time;
- threshold: chosen on val only (maximum sequence F1, ties to the highest threshold). His code
  itself uses a fixed 0.5 (`configs/temporal_detection/default.yaml`), also reported.

| I4 scores | Threshold | Precision | Recall | F1 | Sequences with FA | FA / camera-day | Mean TTD | Median TTD |
|---|---|---|---|---|---|---|---|---|
| Single frame (`yolo-smoke-sahi-frame@0.1`) | 0.413 (val) | 0.851 | 0.851 | 0.851 | 11 | 7.2 | 9.56 min | 6.00 min |
| Single frame | 0.5 (M3 default) | 0.879 | 0.784 | 0.829 | 8 | 5.5 | 10.39 min | 6.28 min |
| 2 of 5 (`yolo-smoke-sahi-k2of5@0.1`), double persistence | 0.413 (val) | 0.851 | 0.851 | 0.851 | 11 | 7.8 | 9.53 min | 6.57 min |
| 2 of 5, double persistence | 0.5 (M3 default) | 0.879 | 0.784 | 0.829 | 8 | 5.5 | 11.06 min | 7.29 min |

Source: `data/processed/frame_detection/m3_protocol_report.json`, from
`python scripts/frame_detection/m3_protocol_figlib.py`. The single-frame rows are the ones to
compare with M3: the 2-of-5 file already carries a persistence, and M3's rule on top of it
applies persistence twice. These figures are **not comparable** with the M2 baseline table
(rule 2 of 5 without restart at ignition, threshold 0.1534 chosen by frame
F1 on val): rule, threshold and criterion all differ, so 7.2 and 23.9 false alarms per
camera-day are not two measures of the same thing.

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
