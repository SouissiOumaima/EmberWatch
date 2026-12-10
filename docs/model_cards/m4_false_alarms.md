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

## What is not done (limits)

- **Hard-negative mining**: the machine part is written (`hard_negative_mining.py`,
  `scripts/frame_detection/mine_hard_negatives.py`: FIgLib train frames more than 10 minutes
  before ignition, boxes at the retained threshold, at most 30 tiles per sequence, review page
  keep / remove). The mined tiles still need the human review, and the detector was not
  retrained: no hard negative has been used yet.
- **-30 % false alarms at equal recall**: not attempted, so not reached. There is no measured
  reduction to report.
- **Operating-point curve** (false alarms per camera-day vs. time to detection):
  `operating_point_curve` raises `NotImplementedError`. The val grid of the persistence report
  gives some points of that trade-off, but not the curve.
- **Comparison with M3**: needs member 1's M3 predictions in the I4 format; not received.
- **Labelling false alarms with the taxonomy**: no false alarm has been labelled yet. FIgLib
  frames before ignition are negatives but carry no false-alarm category, and the operator
  reasons only exist once the dashboard is used on live or replayed alerts.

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
