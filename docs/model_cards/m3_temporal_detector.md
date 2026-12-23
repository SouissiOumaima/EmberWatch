# Model card: M3 temporal smoke detector (tile encoder, spatio-temporal head, alert rule)

Owner: member 1 (Hadil). Two models share one encoder:

| Name (I4 `model_version`) | What it is | Weights (not in Git) |
|---|---|---|
| `baseline-resnet34@0.1` | ResNet-34 tile encoder, frame score = best tile (single frame) | Kaggle `ljhadil/emberwatch-baseline-v1`, `baseline/best.pt` |
| `m3-lstm-transformer-t5@0.1` | M3 head on the encoder's tile embeddings: LSTM per tile over the last 5 frames, transformer across the 45 tiles | trained from the cache `ljhadil/emberwatch-embeddings-v1` |

Every number below comes from a script of this repository; the report chapter
`docs/rapport/m3_detection_temporelle.md` (section numbers in brackets) gives the commands, the
full tables and the reading.
Reference predictions: I4 files of 2026-12-10, SHA-256 in section 9 of the chapter.

## Intended use

Early detection of wildfire smoke on fixed HPWREN-like cameras (about one frame per minute),
strictly online: each decision uses only the current and past frames of the camera. An alert
carries the best tile as a box, the bearing and an estimated location (M5), and the last frames
as evidence. **The output is an alert for a human operator, who confirms or dismisses it; it is
not an automatic dispatch.** Daytime only (see Limits).

**Demo and worker configuration** (`backend/app/workers/inference_worker.py`): baseline encoder
+ calibrated alert rule at its best-F1 operating point (2 of 4 frames, calibrated threshold 0.75,
re-armed below 0.55; raw threshold 0.6966), ONNX FP32, frame checks and degraded mode on. M3 can
be switched on (`--m3 best.pt`, with `--rule-model m3_t5`); it is not the default because it does not beat the baseline on test.

## Data

FIgLib (HPWREN), 493 sequences, split I1 by fire and camera with no leakage (`m1_figlib.md`,
`docs/figlib_splits_report.md`): 345 / 74 / 74 sequences, 26,448 / 5,786 / 5,611 frames. Frames
resized to 1392 x 1856, the top 352 rows (sky) cropped, giving 1040 x 1856, cut into 45 tiles of
224 px with 20 px overlap. Label of a frame: 1 from the FIgLib ignition time (`offset_s >= 0`),
0 before. FIgLib gives no box and no fire distance.

## Training

- **Encoder** (single-frame baseline, [2]): ResNet-34 pretrained on ImageNet, one score per tile,
  frame score = best tile (multiple-instance learning). AdamW 1e-4, 5 epochs of 8,000 frames,
  batches of 4 frames, Kaggle T4, 78 min; best epoch 4 (val AUC 0.820).
- **Embedding cache**: the encoder run once on the 45 tiles of all 37,845 frames (45 x 512, float16).
- **M3 head** ([3]): projection to 256, time since the previous frame as input (log(1 + minutes)),
  LSTM per tile, 2-layer transformer across the 45 tiles with a frame token; loss frame BCE +
  0.5 x top-tile BCE; input dropout 0.2 and noise 0.1; AdamW 3e-4, one-cycle, 15 epochs. Chosen on
  val frame AUC among 1, 2, 3 and 5 frames: 5 frames.
- **Alert rule** ([5]): Platt calibration fitted on val frames; k of n with hysteresis; operating
  points chosen on val among 840 rules.

Thresholds and models are chosen on the validation split only.

## Results on FIgLib test (74 sequences)

Protocol [1]: rule run separately before ignition (false alarms) and from ignition (detection).

| Model, rule | Detected | Sequence F1 | False alarms / camera-day | Mean / median delay | Frame AUC |
|---|---|---|---|---|---|
| Baseline, 2 of 3 at 0.70 | 67 / 74 (90.5 %) | 0.893 | 7.8 | 8.1 / 5.0 min | 0.858 |
| **Baseline, calibrated best F1 (demo)** | 67 / 74 (90.5 %) | 0.893 | 5.5 [2.3–9.6] | 8.1 min | 0.858 |
| M3 t5, 2 of 3 at 0.95 | 67 / 74 (90.5 %) | 0.876 | 8.3 | 8.1 / 5.0 min | 0.874 |
| M3 t5, 3 seeds, mean ± sd ([3]) | 92.3 ± 3.1 % | 0.884 ± 0.007 | 8.3 ± 2.8 | 8.5 ± 1.0 min | 0.869 ± 0.007 |
| M2 single frame (member 2, same protocol) | 63 / 74 | 0.846 | 7.8 | 9.5 / 6.0 min | 0.800 |

Brackets: 95 % bootstrap interval over sequences. Specification targets: sequence F1 >= 0.80
(**met**); mean delay <= 5 min (**not met**: 8.1 min; 51 % of the detected fires within 5 min,
31 % after more than 10 min, [11]).

Other results:

- **Ablations** ([3]): more frames raise the val AUC (0.820 for 1 frame to 0.841 for 5) but not the
  sequence metrics; frame differences on the embeddings bring no measurable gain (3 seeds).
- **Cameras never seen in training** ([6]): no drop; unseen viewpoints do as well or better (96.9 %
  detected against 85.7 % for seen ones), but only 3 truly new towers (5 sequences).
- **Calibration** ([5]): expected calibration error on test 0.053 → 0.040 (baseline), 0.090 → 0.045
  (M3); M3's Platt slope 0.45 shows its over-confidence.
- **Early smoke** ([10]): in 7 sequences smoke is visible before the FIgLib ignition time; part of
  the "false alarms" are early detections.

## Speed and deployment

| Measure | Value | Source |
|---|---|---|
| Encoder + M3 per frame, CPU, PyTorch / ONNX FP32 / ONNX INT8 | 1,030 / 770 / 379 ms | [8], one run |
| ONNX FP32 against PyTorch | identical scores (difference 0.0) | [8] |
| ONNX INT8 | 4 times smaller; 2 of 100 decisions flip at 0.95 | [8] |
| 10 cameras at 2 times the real load, CPU, API and dashboard on the same PC | decision <= 8.5 s after the frame, alert on the dashboard feed <= 0.1 s | [7] |
| Alert card painted in the browser, from the end of the frame's processing (M2 demo, member 2) | 99 to 305 ms | [7] |
| 10 cameras at 5 times the real load | worker behind; with the degraded mode, delay bounded at 22 s | [7] |

Specification (section 10): decision <= 10 s after a frame on a reference GPU and alert visible
<= 10 s later: **met on CPU** at 2 times the load of 10 cameras.

## Robustness ([7])

Before the models, each frame is checked: unreadable, wrong size, dark (mean grey level < 25,
night), uniform (standard deviation < 4), gap > 10 min, view shifted by >= 32 px (camera moved).
Dark, uniform and unreadable frames are not scored; a gap or a moved view resets the camera's
history. Each camera's degraded mode is printed, kept in the report and written to a status file.
Test on 10 cameras with injected faults: no crash, every fault signalled, no false flag on
2,312 clean val frames; detections unchanged except after a simulated camera turn (8 of 10).

## Failure modes ([11])

Both models miss the same 7 of the 74 test fires, none with clearly visible smoke:

- **very distant, small or hazy smoke** (Cranston `sp-e`, `mg-s`, `rm-e`): a few pixels wide, low
  contrast, sometimes not visible at all at this resolution;
- **white smoke on a white background** (`bh-n` over marine fog, `bi-s` in valley fog): it looks
  like the clouds; fog and low clouds also cause false alarms before ignition;
- **obstructed view** (`bl-e`: antennas and a dome fill most of the frame);
- **night** (PalaFire `rm-s`): only a glow of the fire among city lights.

The encoder's best tiles are almost never on the smoke in these cases: the smoke does not reach the
embeddings. The late detections (delay > 10 min) come from the same kinds of smoke.

## Limits

- **Daytime only.** No night frames in training; at night the worker suspends detection and says so.
- **Labels**: one label per frame from the FIgLib ignition time, no box. Smoke can be invisible for
  minutes after ignition, or visible before it (section 10 of the chapter): delays and false alarms
  are measured against this label.
- **M3 overfits**: its training embeddings come from an encoder trained on the same frames (cache
  AUC 0.901 on train against 0.820 on val). The `--train-half` option (encoder and M3 trained on
  different halves of the train fires) is in the code but was not run.
- **Small test set**: 74 test sequences, 1.8 camera-days before ignition; one fire is 1.4 points of
  detection, and false-alarm rates are known within about a factor of 2. Most results use one seed;
  the 3-seed ablation shows about ±3 points of detection and ±2–3 false alarms per day.
- **One region and one camera network** (southern California, HPWREN): no test on other regions,
  cameras or a Tunisian camera.
- **After a camera moves**, the bearing and location of the alerts are wrong until the camera is
  calibrated again (M5); the worker only signals it.
- **The alert box is a whole tile** (224 px, 370 x 330 px in a 3072 x 2048 frame), not a tight box
  on the smoke. `locate()` aims at the bottom centre of the box, so when the bottom of the tile falls
  below the base of the plume, on nearer terrain, the location is too close to the camera. Whittier
  fire (member 3's quasi-independent test, M5; alert of the worker in the demo setting, i.e. the
  single-frame ResNet-34 baseline with the calibrated rule, at +360 s; M3 alerts at +420 s): the bottom of the tile hits the near ridge 1.4 km
  from the camera while the fire is 5.0 km away; the error goes from 8.1 km with the nominal camera
  parameters to 3.6 km once the camera is calibrated, mostly an error in distance. Options: aim at
  the lowest smoke point inside the tile, or triangulate with a second camera (phase 2).
- **Speed** was measured on one Windows laptop (CPU), with up to 2.7 times variation between runs.

## Responsible use

A missed fire costs time and a false alarm costs operator trust (specification, section 4). The
operating point is chosen on validation and shown with its trade-off curves ([5]); the operator
always sees the evidence frames and decides; the specification keeps dismissed alerts with their
reason, to feed M4.
The model must not be used at night, on cameras with an obstructed view, or as the only means of
detection.
