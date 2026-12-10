# Dataset card: D-Fire, smoke class (training data of M2)

Owner: member 2 (Wiem). Used to train and test the frame detector M2
(`docs/model_cards/m2_frame_detector.md`). Not in Git: the raw archive is in `data/raw/dfire/`,
the YOLO dataset in `data/processed/smoke_boxes/`.

## Source and licence

- **Source**: D-Fire, an image dataset for fire and smoke detection,
  <https://github.com/gaiasd/DFireDataset>. Paper: de Venâncio et al., "An automatic fire
  detection system based on deep convolutional neural networks for low-power,
  resource-constrained devices", *Neural Computing and Applications*, 2022.
- **Copy used**: a repackaging of D-Fire in YOLO format with `train/`, `val/` and `test/` folders
  (the `data.yaml` of the archive points to a Kaggle working directory). The three splits are
  kept as published; no split is carved by our script because the archive has a `val` folder
  (`scripts/frame_detection/prepare_dfire.py`).
- **Licence**: **[À VÉRIFIER: the licence stated in the README of gaiasd/DFireDataset, and the
  terms of the repackaged copy, before redistributing anything derived from it.]**
  `data/README.md` asks to check the licence of each dataset before any redistribution.

## Content and size

| Split | Images | Smoke boxes | Images without smoke |
|---|---|---|---|
| train | 14 122 | 7 794 | 7 228 |
| val | 3 099 | 1 756 | 1 549 |
| test | 4 306 | 2 315 | 2 225 |
| **total** | **21 527** | **11 865** | **11 002** |

Source: `data/processed/smoke_boxes/report.json` (totals computed from it). The images without
smoke (about half of each split) are negatives: they contain fire only, or neither smoke nor
fire.

## Preprocessing

`python scripts/frame_detection/prepare_dfire.py` (seed 0):

1. **Smoke only.** The fire class is dropped; an image whose only boxes were fire becomes a
   negative image. Reason: early detection of distant fires relies on smoke.
2. **Label fixes.** Some boxes spill over the image edge: 8 test boxes with a width or height
   above 1 (whose 4 images Ultralytics dropped as corrupt), and 220 more smoke boxes with a corner
   outside the image. Corners are clipped to the image and boxes left with no area are dropped;
   boxes already inside the image are copied unchanged (commit 559b0d1)
   [docs/model_cards/m2_frame_detector.md].
3. **Hard links.** Images are hard-linked into the YOLO folders (copied only when linking is not
   possible), so the dataset takes no extra disk space; deleting `data/processed/` therefore
   frees almost nothing.
4. **Split check.** No file name is in two splits (`split_overlap.count` = 0 in the report).

## Near-duplicates

Perceptual hashing (pHash, 64 bits) of every image, with a pair counted as near-duplicates at a
Hamming distance of 4 or less [data/processed/smoke_boxes/report.json]:

- 112 592 cross-split pairs: 59 206 test-train, 12 830 test-val, 40 556 train-val;
- 2 011 test images have a near-duplicate in another split, and **1 973 of the 4 306 test
  images (45.8 %) have one in train** [docs/model_cards/m2_frame_detector.md];
- cause: consecutive frames of the same fixed cameras spread over the published splits.

The near-duplicates are documented, not removed: D-Fire ships its own splits. The test split is
evaluated twice: complete, and without the test images that have a near-duplicate in train
(2 333 images).

## Known biases and limits

- **Optimistic test split**: almost half of the test images have a near-duplicate in train, and
  even the reduced test set can contain cameras seen in training. Neither measures new cameras.
- **Mix of scenes**: D-Fire gathers images of various origins (web, cameras, close and distant
  views). Many plumes are larger and closer than on tower cameras, which is why M2 is also
  evaluated on FIgLib (`docs/dataset_cards/figlib_m2.md`).
- **Label quality**: beyond the boxes fixed above, the boxes were not reviewed one by one; the
  extent of a smoke plume is subjective.
- **HPWREN smoke boxes** were planned as a second training source (`data/README.md`) but not
  added: M2 is trained on D-Fire only.
