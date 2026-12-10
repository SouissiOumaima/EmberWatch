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
| `contracts/openapi.yaml`, `Decision.reason_code` | Still the draft enum `CLOUD, FOG_DUST, SUN_GLARE, INDUSTRIAL_STEAM, CONTROLLED_BURN, OTHER`. Changing it needs the agreement of the three members. Until then the frontend maps each M4 code to the closest draft value and writes the exact code at the start of `reason` (`m4:<code> - comment`). |
| `backend/app/alerts/service.py`, `ReasonCode` | Same draft enum as the contract. The `reason_code` column of the decision table is on branch `fix/alerts-models` (not merged). |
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

- **Hard-negative mining**: the machine part is written (`hard_negative_mining.py`,
  `scripts/frame_detection/mine_hard_negatives.py`: FIgLib train frames more than 10 minutes
  before ignition, boxes at the retained threshold, at most 30 tiles per sequence, review page
  keep / remove). The mined tiles still need the human review, and the detector was not
  retrained: no hard negative has been used yet.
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
