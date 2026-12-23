# Dataset card: FIgLib as used by M2 (evaluation, analysis, hard-negative mining)

Owner of this card: member 2 (Wiem). The FIgLib pipeline and the split file belong to member 1
(Hadil): `scripts/temporal_detection/download_figlib.py`, `contracts/figlib_splits.csv` (I1),
`docs/figlib_splits_report.md`. This card only describes how M2 uses it. Not in Git: the frames
are in `data/interim/figlib_1040x1856/`.

## Source and licence

- **Source**: FIgLib, the HPWREN Fire Ignition images Library, <https://www.hpwren.ucsd.edu/FIgLib/>.
  Sequences of fixed tower cameras in Southern California, one frame per minute, around the
  ignition of a fire. Paper: Dewangan et al., "FIgLib & SmokeyNet: Dataset and Deep Learning
  Model for Real-Time Wildland Fire Smoke Detection", *Remote Sensing*, 2022.
- **Licence / terms of use**: CC BY-NC 4.0 (HPWREN Data Use and Licensing,
  <https://www.hpwren.ucsd.edu/cc.html>, checked by member 1 on 19 December 2026). Credit line
  for any frame shown: "Data courtesy of HPWREN, University of California San Diego
  (https://www.hpwren.ucsd.edu/)", with the citation of Dewangan et al. (2022). Details, and the
  statement HPWREN requires in publications: `docs/dataset_cards/figlib_m1.md`.

## Splits (I1, member 1)

493 sequences: 345 train, 74 val, 74 test [contracts/figlib_splits.csv]. Sequences of the same
fire (other cameras, other names, nearby dates) are grouped before splitting, so a fire never
spans two splits. Whole camera viewpoints are held out for test: 32 test sequences come from
the 13 held-out viewpoints (`unseen_viewpoints()`). Left out before splitting: 26 monochrome,
4 night and 2 empty sequences [docs/figlib_splits_report.md].

| Split | Sequences | Cameras | Fire ids | Use by M2 |
|---|---|---|---|---|
| train | 345 | 104 | 211 | Hard-negative mining only (120 sequences downloaded, see below) |
| val | 74 | 45 | 54 | Choice of k, n and the threshold; operating points |
| test | 74 | 41 | 54 | Final evaluation, I4 file, analysis curves |

Counts from `contracts/figlib_splits.csv`. M2 is never trained on FIgLib: the detector is
trained on D-Fire only.

## Preprocessing

Member 1's download script with `--preprocess`: every frame is resized and cropped to
1040 × 1856 pixels (sky rows removed), and the original is not kept. Frames are named
`<unix time>_<offset>.jpg`, the offset being the time to the labelled ignition in seconds.

M2 runs YOLO + SAHI on these frames (640 px slices, 20 % overlap, plus a full-frame pass,
confidence floor 0.05) and caches one row per frame (`data/interim/frame_detection/
figlib_detections_<split>.csv`).

## Frame labels (as used by M2)

| Split | Frames | Frames labelled smoke (offset ≥ 0) | Frames before ignition | Offset range |
|---|---|---|---|---|
| val | 5 786 | 2 972 | 2 814 | -2 400 s to +2 400 s |
| test | 5 611 | 3 017 | 2 594 | -2 400 s to +2 400 s |

Source: the detection caches above. A frame is labelled 1 from the labelled ignition on
(`offset_s ≥ 0`), 0 before. This frame label is what the precision, recall, F1 and AP of M2 use;
the sequence metrics follow member 1's protocol (false alarms before ignition per camera-day,
detected share, delay from the ignition).

## Train sequences for hard-negative mining (lot 2.8)

120 train sequences, drawn round-robin over the cameras with seed 0
(`data/interim/figlib_train_mining.txt`), downloaded with a disk guard. Only the frames more than
10 minutes before ignition (`offset_s < -600`) are run through the detector for mining. Val and
test are never mined: val chooses the threshold and test evaluates.

## Known biases and limits

- **Labels underestimate recall**: smoke is rarely visible at the labelled ignition; the first
  "smoke" frames are often impossible to detect, and delays are counted from the ignition, not
  from the first visible smoke.
- **Smoke before the labelled ignition**: the gallery flags 17 groups of false positives that
  may be real smoke before the labelled ignition [data/interim/frame_detection/gallery/
  validation_sample.csv]; if confirmed, precision is also underestimated. **[À COMPLÉTER after
  the validation.]**
- **Negatives are not a random sample of camera time**: the frames before ignition are the 40
  minutes before a fire, mostly in the daytime (most test frames before ignition are between
  9:00 and 15:00 local time) [data/processed/frame_detection/figlib_fp_by_hour.csv]. False alarms
  per camera-day measured on them do not cover night, winter or days without fire.
- **Concentration on a few cameras**: some test cameras produce a false positive on almost
  every frame before ignition (`smer-tcs9-mobo-c` 40 / 40) [docs/model_cards/m4_false_alarms.md];
  per-camera effects weigh on the averages.
- **Small evaluation set**: 74 test sequences, 32 of them on unseen viewpoints; one sequence is
  1.4 % of the detected share.
- **Easier test than val** for this detector at the same threshold (higher recall and
  precision), see the operating points of the M4 card.
