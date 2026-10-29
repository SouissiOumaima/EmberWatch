# Data

The content of this folder is git-ignored. Only this README and the empty `raw/`, `interim/` and
`processed/` folders are versioned.

| Folder | Content |
|---|---|
| `raw/` | Downloads exactly as published, never modified |
| `interim/` | Converted or cleaned data (e.g. NDWS TFRecords to numpy, tiled frames) |
| `processed/` | Model-ready datasets (YOLO dataset, datacube patches, normalisation stats) |

## Datasets

| Dataset | Used by | Source | Script | Target folder |
|---|---|---|---|---|
| FIgLib (HPWREN) | M1, M3, M4, replay | https://www.hpwren.ucsd.edu/FIgLib/ | `scripts/temporal_detection/download_figlib.py` | `raw/figlib/` |
| D-Fire | M2 | https://github.com/gaiasd/DFireDataset | `scripts/frame_detection/download_dfire.py` | `raw/dfire/` |
| HPWREN smoke boxes | M2 | https://github.com/aiformankind/wildfire-smoke-dataset | manual | `raw/hpwren_boxes/` |
| Next Day Wildfire Spread | M6 | https://www.kaggle.com/datasets/fantineh/next-day-wildfire-spread | `scripts/forecasting/download_ndws.py` | `raw/ndws/` |
| WildfireSpreadTS | M6 | https://doi.org/10.5281/zenodo.8006177 | manual | `raw/wildfirespreadts/` |
| Mesogeos (Stage 2) | M6 danger | https://github.com/Orion-AI-Lab/mesogeos | manual | `raw/mesogeos/` |
| Copernicus DEM GLO-30 | M5 | https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM | manual | `raw/dem/` |

Check the license of each dataset before redistributing anything derived from it.
Model weights go to `models/` (also git-ignored); experiment runs go to `mlruns/`.
