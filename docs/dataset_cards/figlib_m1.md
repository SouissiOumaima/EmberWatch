# Dataset card: FIgLib as prepared by M1 (pipeline, splits I1, frames used by M3)

Owner of this card: member 1 (Hadil). It describes the FIgLib pipeline, the split file (I1) and
the preprocessed frames that M3, the baseline, the worker and M2's evaluation all use. How M2
uses the same data: `docs/dataset_cards/figlib_m2.md` (member 2). Details and figures: chapter
`docs/rapport/m1_figlib.md` and `docs/figlib_splits_report.md`.

## Source

- **Dataset**: FIgLib, the HPWREN Fire Ignition images Library, created and maintained by
  Hans-Werner Braun for HPWREN (High Performance Wireless Research and Education Network),
  University of California San Diego. Page: <https://www.hpwren.ucsd.edu/FIgLib/>; sequences:
  <https://cdn.hpwren.ucsd.edu/HPWREN-FIgLib-Data/index.html>.
- **Content**: sequences of fixed tower cameras in Southern California (2016 to 2026), one camera
  and one fire per sequence, usually one frame per minute, about 40 minutes before and 40 minutes
  after the first frame with visible smoke, plus an MP4 time-lapse.
- **Paper**: Dewangan, A., Pande, Y., Braun, H.-W., Vernon, F., Perez, I., Altintas, I.,
  Cottrell, G. W., Nguyen, M. H. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for
  Real-Time Wildland Fire Smoke Detection. *Remote Sensing*, 14(4), 1007.
  <https://doi.org/10.3390/rs14041007>

## Licence and credit (checked on 19 December 2026)

From the HPWREN Data Use and Licensing page, <https://www.hpwren.ucsd.edu/cc.html>, which the
FIgLib page points to ("Use of FIgLib is governed by the HPWREN Data Use and Licensing terms"):

- **Licence**: archived HPWREN data (more than 24 hours old), FIgLib included, are under
  **Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)**. They may be
  copied, redistributed and adapted for non-commercial use with credit to HPWREN; research,
  teaching and training or evaluating machine-learning models are non-commercial uses.
  EmberWatch is a student project: non-commercial. Real-time HPWREN data (less than 24 hours old)
  are not covered by this licence; EmberWatch uses archived FIgLib sequences only.
- **Credit line** (minimum, required wherever frames or results are shown: report, slides, video,
  README, Kaggle datasets):

  > Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/).

  and, for FIgLib, the citation of Dewangan et al. (2022) above.
- **Statement required in publications** (report, and the video or slides that show results):

  > HPWREN data are not intended to be used as a decision-making tool, or as a replacement for such tools.

  This matters for EmberWatch, which is an alert prototype: its alerts are for an operator to
  confirm, not a decision tool.
- **Restriction**: the data may not be used to monitor, track or identify individuals, or for
  research involving human subjects. EmberWatch does neither.
- **No warranty**: the FIgLib page states "This data is provided as-is, no guarantees for
  anything is included."
- **Reporting uses**: HPWREN encourages projects to tell them through their feedback form; this
  is a request, not a condition.

**Our Kaggle copies.** The preprocessed frames are published as `ljhadil/figlib-1040x1856-part1`
and `-part2` (adapted frames, allowed under CC BY-NC 4.0). Each dataset must carry the licence
(CC BY-NC 4.0, or "Other" with the terms in the description), the credit line and a link to the
HPWREN page and the paper.

## Selection (I1)

The list of sequences is frozen in `configs/temporal_detection/figlib_sequences.txt`: 525 names
listed on the HPWREN index on 2026-11-05.

| Step | Sequences |
|---|---|
| Frozen list | 525 |
| Monochrome cameras (`-mobo-m`), left out as in SmokeyNet | −26 |
| Night fires, left out as in SmokeyNet | −4 |
| Empty sequences (no labelled frame) | −2 |
| **Kept** | **493** |

Night fires are the 4 sequences whose name carries HPWREN's "nightime" mark (BondFire `sp-w` and
three views of WillowFire, 2 December 2020). The rule reads the name, not the frames: a night
sequence without the mark stays in the data, such as `20250121_PalaFire_rm-s-mobo-c` (test), one of
the 7 missed fires.

Empty sequences: `20200831_FIRE_wc-n-mobo-c` (frames named without offset, so no label) and
`20250123_GilmanFire_tdllns-mobo-c` (no frame on HPWREN, duplicate of `tdlln-s-mobo-c`).

## Labels

A frame is named `<unix time>_<offset>.jpg`, the offset being the seconds from the first frame
with visible smoke (as judged by HPWREN). **A frame is labelled smoke when its offset is ≥ 0.**
There is no box: the label is for the whole frame. Sequence metrics restart the alert rule at
ignition (chapter M3, section 1).

## Preprocessing

As in SmokeyNet: resize to 1392 × 1856, remove the top 352 rows (sky), giving **1040 × 1856**;
45 tiles of 224 × 224 (5 rows × 9 columns, 20 px overlap) cover the frame
(`configs/temporal_detection/default.yaml`). `download_figlib.py --preprocess` does it on arrival
and does not keep the original (about 3 times less disk space).

The original frame size is lost by the preprocessing, and it matters for geolocation (M5): it is
read for each sequence from the header of one original frame
(`configs/temporal_detection/figlib_frame_sizes.csv`, `figlib_frame_sizes.py`):
3072 × 2048 for 345 sequences, 2048 × 1536 for 140, 1600 × 1200 for 7, 2560 × 1920 for 1.

## Splits

Built by `scripts/temporal_detection/make_figlib_splits.py` (seed 0), written to
`contracts/figlib_splits.csv` (`sequence_id`, `fire_id`, `camera_id`, `split`):

1. sequences of the same fire are grouped (at most 1 day apart whatever the name, same fire name
   within 7 days, or same camera viewpoint within 3 days); a group never spans two splits;
2. whole camera viewpoints (site and direction, any camera model) are held out for test;
3. the remaining groups fill test, then val, then train.

| Split | Sequences | Frames | Before / from ignition | Fire names | Viewpoints | Sequences from viewpoints not in train |
|---|---|---|---|---|---|---|
| train | 345 | 26,448 | – | 211 | 87 | – |
| val | 74 | 5,786 | 2,814 / 2,972 | 54 | 41 | 2 |
| test | 74 | 5,611 | 2,594 / 3,017 | 54 | 40 | 32 |

No leakage: no fire, date or multi-day group in two splits (`docs/figlib_splits_report.md`).
Held-out test viewpoints: `buff-s`, `ch-s`, `cp-w`, `dwpgm-w`, `mg-w`, `rm-e`, `sjh-w`, `so-n`,
`syp-n`, `syp-w`, `tdlln-s`, `tp-e`, `ws-s`.

## Reproduction

```
python scripts/temporal_detection/make_figlib_splits.py --sequence-list configs/temporal_detection/figlib_sequences.txt
python scripts/temporal_detection/download_figlib.py --index-url <HPWREN index URL> --splits contracts/figlib_splits.csv --preprocess --workers 8
```

On Kaggle: `notebooks/temporal_detection/kaggle_figlib_download.ipynb` builds the two datasets.

## Known biases and limits

- **One region, one network**: Southern California, HPWREN cameras, mostly daytime and summer
  to autumn fires; night and monochrome sequences are left out. Nothing on other regions
  (Tunisia: case study `docs/rapport/etude_de_cas.md`).
- **Ignition time**: the label starts at the first frame where HPWREN saw smoke. Real smoke was
  found up to 40 min earlier in 7 sequences (member 2's gallery); the effect on our metrics is in
  chapter M3, section 10. Conversely, smoke is often not visible yet at the labelled ignition.
- **Little time without fire**: 2.0 (val) and 1.8 (test) camera-days before ignition, so false
  alarms per camera-day rest on about ten events.
- **Viewpoints, not sites**: a held-out viewpoint is often another direction of a tower seen in
  training; only 3 towers have no camera outside test.
- **Groups from names, dates and viewpoints**: two fires with different names more than 7 days
  apart can share a camera and are treated as two fires.
- **Mixed frame sizes**: more than one sequence in four is 4:3 while most cameras are now 3:2;
  boxes are rescaled before geolocation.
- **Camera aim changes over time**: `cameras.json` holds today's heading and tilt; the 2017
  Whittier sequence needed a dated calibration (`camera_calibrations.json`, member 3).
