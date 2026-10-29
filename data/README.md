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
| WildfireSpreadTS | M6 | https://doi.org/10.5281/zenodo.8006177 | `scripts/forecasting/download_wildfirespreadts.py` | `raw/wildfirespreadts/` |
| Mesogeos (Stage 2) | M6 danger | https://github.com/Orion-AI-Lab/mesogeos | manual | `raw/mesogeos/` |
| Copernicus DEM GLO-30 | M5 | https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM | manual | `raw/dem/` |

Check the license of each dataset before redistributing anything derived from it.
Model weights go to `models/` (also git-ignored); experiment runs go to `mlruns/`.

## Spread forecasting data

Both datasets are released under CC BY 4.0: cite the papers below in the report and in any
derived product. Install the dependencies first:
`pip install -r requirements/forecasting.txt` and `pip install -e .`.

| | Next Day Wildfire Spread (NDWS) | WildfireSpreadTS |
|---|---|---|
| Source | [Kaggle](https://www.kaggle.com/datasets/fantineh/next-day-wildfire-spread) | [Zenodo record 8006177](https://doi.org/10.5281/zenodo.8006177) (v1.0) |
| Paper | Huot et al., 2022, [arXiv:2112.02447](https://arxiv.org/abs/2112.02447) | Gerard et al., NeurIPS 2023 Datasets and Benchmarks |
| Licence | CC BY 4.0 | CC BY 4.0 |
| Download size | 3.96 GB | 48.4 GB (single zip) |
| Format | 19 TFRecord files: train 15, eval 2, test 2 | One GeoTIFF per fire and day: `<year>/fire_<id>/<YYYY-MM-DD>.tif` |
| Content | 18,545 samples (train 14,979, eval 1,877, test 1,689), 64 x 64 km at 1 km, contiguous US 2012-2020 | 607 fires, 13,607 daily images, US 2018-2021 |
| Target folder | `raw/ndws/` | `raw/wildfirespreadts/` |

### NDWS

Each sample holds the fire mask on day *t* (`PrevFireMask`), the fire mask on day *t + 1*
(`FireMask`, the target) and the explanatory variables: elevation, wind direction and speed,
minimum and maximum temperature, humidity, precipitation, drought index, NDVI, energy release
component and population density.

```bash
python scripts/forecasting/download_ndws.py --dry-run     # check credentials and what is missing
python scripts/forecasting/download_ndws.py               # download into data/raw/ndws/
```

Files already downloaded with the right size are skipped, so the command can be re-run after an
interruption. At the end the script prints the number of samples per split and the input
variables read from the files.

### WildfireSpreadTS

The record is one large zip. The script reads its index with HTTP range requests and downloads
only the selected years (default: 2019, the smallest). Each file is checked against the CRC-32
stored in the archive, and files already on disk are skipped.

| Year | Fires | Files | Compressed size |
|---|---|---|---|
| 2018 | 176 | 3,773 | 13.6 GB |
| 2019 | 74 | 1,425 | 5.2 GB |
| 2020 | 201 | 4,292 | 15.5 GB |
| 2021 | 156 | 4,117 | 14.0 GB |

```bash
python scripts/forecasting/download_wildfirespreadts.py --dry-run --all-years   # sizes only
python scripts/forecasting/download_wildfirespreadts.py                         # 2019 only
python scripts/forecasting/download_wildfirespreadts.py --years 2018 2019
python scripts/forecasting/download_wildfirespreadts.py --all-years             # 48 GB
```

`configs/forecasting/default.yaml` trains on 2018-2019, validates on 2020 and tests on 2021, so
the full benchmark needs all four years. The band list of each GeoTIFF is described in
`WildfireSpreadTS_Documentation.pdf` on the Zenodo record; the authors' reference loader and
GeoTIFF to HDF5 conversion are at <https://github.com/SebastianGer/WildfireSpreadTS>.

### Kaggle credentials (API token)

Kaggle now issues an API token instead of a `kaggle.json` file (requires `kaggle>=2.0`, see
`requirements/forecasting.txt`). Sign in to Kaggle, open <https://www.kaggle.com/settings/api>,
generate a token and copy it. Then store it in your user folder, never in the repository.

- Windows (PowerShell). `Read-Host` keeps the token out of the command history, and
  `-Encoding ascii` avoids the byte-order mark that makes Kaggle reject the token:
  ```powershell
  New-Item -ItemType Directory -Force "$env:USERPROFILE\.kaggle" | Out-Null
  $token = Read-Host "Kaggle API token"
  Set-Content -Path "$env:USERPROFILE\.kaggle\access_token" -Value $token -NoNewline -Encoding ascii
  Remove-Variable token
  ```
- Linux / macOS (`read -s` hides the input):
  ```bash
  mkdir -p ~/.kaggle
  read -rs -p "Kaggle API token: " token && printf '%s' "$token" > ~/.kaggle/access_token
  unset token
  chmod 600 ~/.kaggle/access_token
  ```

Check with `python scripts/forecasting/download_ndws.py --dry-run`: it prints where the
credentials were found, never the token itself.

Lookup order (the same as the Kaggle client):

1. `KAGGLE_API_TOKEN` environment variable (the token, or the path of a file containing it),
   e.g. for CI secrets.
2. `~/.kaggle/access_token` (`%USERPROFILE%\.kaggle\access_token` on Windows); a file saved by
   mistake as `access_token.txt` is also accepted.
3. Legacy API key: `kaggle.json` in `~/.kaggle/` (or in `KAGGLE_CONFIG_DIR`), or the
   `KAGGLE_USERNAME` and `KAGGLE_KEY` environment variables.

`access_token`, `access_token.txt` and `kaggle.json` are listed in `.gitignore` as a safety net.
The token is personal: do not commit it, paste it in notebooks or share it in screenshots.
If it leaks, revoke it on the same Kaggle settings page and generate a new one.
