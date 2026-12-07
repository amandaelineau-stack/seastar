![SeaSTAR Logo](seastar-logo-text.png)

## About this fork

This is Amanda Elineau's (National Oceanography Centre) fork of [NOC-OI/seastar](https://github.com/NOC-OI/seastar). It is where fixes for the IFCB → EcoTaxa processing of NOC cruises are prepared, as pull requests to upstream:

| Pull request | What it brings |
|---|---|
| [#22](https://github.com/NOC-OI/seastar/pull/22) (into `bugfix`, open) | One EcoTaxa acquisition per bin (was one per trigger): the trigger values become `object_` columns, the instrument settings and counts of the `.hdr` become `acq_` columns, `acq_sn` is `IFCB<serial>`; `--tableonly` writes UTF-8 |
| [#18](https://github.com/NOC-OI/seastar/pull/18) (into `bugfix`, merged, released in v0.19) | All the fixes below (first opened one by one as #11–#16) |
| | Crashes that hide the real error: `TypeError` on the first missing value (every bin with WHOI ifcb-features v1.3.1 files), `NameError: RuntimeException` |
| | An input path that matches no file is reported instead of being dropped without a message |
| | `-p` was unknown (`project_name` declared twice); `--help` crashed at `--stationid` |
| | The `--bindcol` hint suggests `t` or `f` from the values, instead of always `f` |
| | Every column of the feature files goes to EcoTaxa (274 columns instead of 88 with the 240 WHOI v4 features) |
| | No depth of 5 m written when `--depth` is not given |
| [#17](https://github.com/NOC-OI/seastar/pull/17) (into `devel`, merged 2026-12-03) | The IFCB → EcoTaxa pipeline described below (command line and app) |

The `main` branch of this fork is the upstream code plus this README and the app; the SeaSTAR changes not released yet are in the branch `feature/one-acquisition-per-bin`, which the app installs.

## IFCB → EcoTaxa pipeline

Takes an IFCB cruise from the raw files to the EcoTaxa import files, in five steps. Every step runs **on the command line** (Python scripts) or **in a desktop app** (a [Streamlit](https://streamlit.io) page): both use the same code and write the same files, so a cruise can be started in one and finished in the other. Everything runs on your own computer, so no data leaves it, and the EcoTaxa tables are made by SeaSTAR. The code is in [`ifcb_app/`](ifcb_app).

**Go to:** [command line with Python](#command-line-with-python) · [the app](#the-app) · [the protocol](docs/PROTOCOL.md)

The pipeline follows the folder layout of the NOC IFCB projects:

```
ifcb_sn<serial>_<cruise ID>_<name>/          e.g. ifcb_sn225_ce26008_ar7e
    raw/D<yyyymmdd>/<bin>.hdr .adc .roi
    figures/                                  quality check figures (PNG), saved by step 3
    metadata/
    log/
    whoi_v4_V131_features/features/D<yyyymmdd>/<bin>_features_v4.csv
                          blobs/D<yyyymmdd>/<bin>_blobs_v4.zip
    ecotaxa_import_zip_seastar/
```

| Step | What it does | Status |
|---|---|---|
| 1 · Project | Opens a project with **Browse…** or creates one with the right folder names. Shows where each step stands, and, per day, the number of bins, complete bins (hdr + adc + roi), feature files and EcoTaxa zips, highlighting the days where they differ. | Done |
| 2 · Raw data check | Before the features, from the `.adc` and `.hdr` files only: images and volume analysed of each bin, particle concentration, and the instrument (images per trigger, position and width of the stream of particles in the camera field, images cut at its edge, humidity), against time. Lists the bins that look failed, with the well-established checks only (incomplete run: less than half the run time expected for the syringe volume; more than 15 % fewer images than triggers; the NOC IFCB QC procedure, in development, will add more) and the gaps in the sampling, so that failed acquisitions are moved out before spending time on their features. One row per bin, one column per value; the checked ones have a flag of the IODE scale used by BODC (1 good, 3 probably bad, 4 bad, 9 missing). The checks go into the EcoTaxa tables as acquisition columns (one EcoTaxa acquisition per bin): the volume analysed `acq_volume_analyzed_ml`, the run time `acq_qc_run_time_s` and its flag, the flag of the images per trigger `acq_qc_images_per_trigger_flag` (the ratio itself is `acq_roi_count` / `acq_trigger_count` of the same table), the worst flag `acq_qc_flag`, its causes `acq_qc_flag_causes`, the procedure `acq_qc_procedure`; and `sample_qc_gap_before_h` for the deployment (hours without a bin before the bin); the values without a flag stay in the app. Each table also has 4 empty `acq_qc_` columns for the checks of the run to come (`acq_qc_cut_images`, `acq_qc_core_sample_stream`, their flags) and 7 empty `object_qc_` columns for the checks of each image (`object_qc_images`: images of its trigger, `object_qc_saturated_signal`, their flags, `object_qc_flag`, `object_qc_flag_causes`, `object_qc_procedure`), so that doubtful bins are known before the classification and can be filtered in EcoTaxa. Shows the position of the images of a bin in the camera field (ROI x against ROI y, as the IFCB dashboard). | Done |
| 3 · Sample metadata | Reads the spreadsheet of the samples (CSV or Excel) chosen with **Browse…**. For each EcoTaxa column of a shared list (latitude, longitude, depth, Niskin date and time, salinity, temperature, chlorophyll a, Niskin and CTD numbers, comment), you choose the spreadsheet column it comes from, or a value used when the spreadsheet has none (depth 5 m). Columns missing from the list can be added, and they stay available for the next projects, so every cruise gets the same column names. Depth goes to `sample_depth_*` and `object_depth_*`; dates and times are always text. Lists what to correct in the spreadsheet: probable typos in bin names (with the bin of `raw/` they most likely are), bins without metadata, values that are not numbers or outside the expected range, position jumps no ship could make, Niskin times after the IFCB analysis. **Save the metadata for the EcoTaxa tables** writes `metadata/metadata_ecotaxa.csv` and `log/metadata_check_<date>.txt`. Then the map and every environmental value against time and depth. | Done |
| 4 · Features | [WHOI ifcb-features](https://github.com/WHOIGit/ifcb-features) v1.3.1 (August 2026): the 30 features of the WHOI MATLAB code and the blob masks. Runs in the background on several cores, skips the bins already done (or does again the days and bins you choose), shows the progress and the time left. The WHOI version (tag and commit) is recorded for each bin and goes to EcoTaxa as `process_feature_extractor` and `process_feature_extractor_release`. Then shows 12 images of a bin above their blob, to check the segmentation. | Done |
| 5 · EcoTaxa tables | First what is still to check (warnings and flagged bins of steps 2 and 3). Then one zip per bin (`<cruise name>_<bin>.zip`, e.g. `pap2025new_D20250810T164958_IFCB225.zip`), made by `seastar ifcb_to_ecotaxa` in the background with the images, the features, the metadata of step 3 and the feature extractor version. Operator, checker, project, ship and cruise are typed once and remembered. A box, checked by default, adds the blob of each image as a second image of the object (`img_rank` 1). Bins that already have their zip are skipped, or you choose days and bins to make again. Each feature file is checked first (one row per image), because SeaSTAR would make a zip without features ([issue #19](https://github.com/NOC-OI/seastar/issues/19)). Still to add: a check of the column names and types of every table before the upload. | Done |
| BODC · iFDO submission | For the British Oceanographic Data Centre, in `bodc/`: `refs/<bin>.json` per bin (a UUID, kept when made again, and the SHA-256 of its `.adc`, `.hdr` and `.roi`) and `bodc_ifdo_metadata_<project>.xlsx`, the iFDO template filled with the header of the project (edited and saved on the page) and one row per bin: date and time, json, latitude, longitude and altitude (minus the depth) of step 3, UUID and SHA-256 of the json. After `bodc_submission_generator.py` (A. Baldwin, NOC). Runs in the background; bins whose json is newer than their raw files are not read again; bad bins left out unless asked. | Done |

### What each step writes and which step reads it

```mermaid
flowchart LR
    S1["1 · Project<br/>folders"] --> RAW[("raw/<br/>.hdr .adc .roi")]
    RAW --> S2["2 · Raw data check"]
    S2 --> STATS[("log/bin_stats.csv<br/>images, volume")]
    S2 --> QC[("metadata/qc_bins.csv<br/>QC flags, bad bins")]
    SHEET[("Sample spreadsheet")] --> S3["3 · Sample metadata"]
    RAW --> S3
    STATS -->|"figures"| S3
    S3 --> META[("metadata/metadata_ecotaxa.csv + .json<br/>values and their types")]
    RAW --> S4["4 · Features"]
    QC -->|"bad bins left out"| S4
    S4 --> FEAT[("whoi_v4_V131_features/<br/>features, blobs, WHOI version")]
    FEAT --> S5["5 · EcoTaxa tables"]
    META -->|"sample_ and object_ columns"| S5
    QC -->|"acq_qc_ columns,<br/>bad bins left out"| S5
    RAW -->|"images"| S5
    S5 --> ZIP[("ecotaxa_import_zip_seastar/<br/>one zip per bin")]
```

When a file changes after a step that reads it, that step must be done again: for example, the EcoTaxa tables after
the spreadsheet is corrected and step 3 saved again. Step 1 and *Current status* warn about it (*Order of the steps*).

In every figure of steps 2 and 3, only the bins flagged for a reason that figure shows are coloured, and the legend names the reason. The figures are saved as PNG in `figures/`: `sample_qc_*.png` for the sampling metadata of step 3 (map, salinity, temperature…), `acquisition_qc_*.png` for the values of the IFCB itself (concentration, images per trigger, stream of particles, cut images, humidity).

**Compare EcoTaxa tables** compares the tables of several projects (row 1, the column names; row 2, the types `[f]`/`[t]`) and gives the differences as a text report you can download. It reads only the first two rows of each table and is run only when you ask.

The step-by-step protocol, for the app and for the command line, with diagrams of what the pipeline does: [docs/PROTOCOL.md](docs/PROTOCOL.md).

### Command line with Python

Every step runs in Python, on Windows, Linux or WSL. Install once, from the `ifcb_app` folder (needs [git](https://git-scm.com), for WHOI ifcb-features and SeaSTAR):

```
cd ifcb_app
pip install -r requirements.txt
```

**Check the install.** Tested with Python 3.14 on Windows. This line must print `ok`:

```
python -c "import streamlit, ifcb_features, ifcbkit, seastartool; print('ok')"
```

**If a module is missing** (`No module named 'ifcb_features'`, `ifcbkit` or `seastartool`, in the app or in a script), its install failed. WHOI ifcb-features (with ifcbkit) and SeaSTAR are installed straight from GitHub, so check that `git --version` answers and that github.com can be reached from this computer, then run `pip install -r requirements.txt` again in `ifcb_app` and read its error. On Windows, use the same Python as the app (`py -m pip …`, or the conda environment `ifcb_app` if there is one).

Then, for a cruise, in this order (`<project>` is the project folder, e.g. `Y:\ifcb_sn225_ce26008_ar7e`):

| Step | Command | Options |
|---|---|---|
| 1 · Create the project | `python create_project.py <parent folder> --serial 225 --cruise-id ce26008 --name ar7e` | On an existing project, adds only its missing folders. Then copy the IFCB day folders (`DYYYYMMDD`) into `raw/` |
| Before each step | `python project_status.py <project> [<project> …]` | Bins, features and zips per day, the date of each step (raw data check, features, metadata, EcoTaxa tables) and the steps done out of order: EcoTaxa zips older than their feature file, the metadata or the raw data check, a spreadsheet changed after the metadata were saved, bins added after a step, and the warnings: incomplete bins, bins without features, no metadata, points to check, failed runs, WHOI version |
| 2 · Raw data check | `python make_figures.py <project>` | Before the features: failed bins and gaps in `log/bins_check_<date>.txt`, figures in `figures/`. Run it again after step 3 for the map and the environmental values |
| 2 · Image positions | `python show_positions.py <project> [<bin or day> ...]` | ROI x against ROI y of a bin; without a bin, the bins flagged for the flow or cut images |
| 3 · Metadata: check | `python make_metadata.py <project> <spreadsheet> --check-only` | Prints the column used for each field and what to correct; writes nothing. Correct the spreadsheet and run it again |
| 3 · Metadata: write | `python make_metadata.py <project> <spreadsheet>` | `--map FIELD=COLUMN`, `--default FIELD=VALUE`, `--add-field oxygen:sample_oxygen:f:umol/kg:0:500`, `--sheet NAME`, `--bin-column COLUMN` |
| 4 · Features | `python extract_features.py <project> --workers 8` | Skips the bins already done, so it can be run again after a stop. `--bins BIN_OR_DAY …`: only those bins (or days), done again. The bad bins of step 2 (`acq_qc_flag` 4 in `metadata/qc_bins.csv`: incomplete run, images lost) are left out, unless `--include-bad` (in the app: the box *Include the bad bins*, unchecked by default). |
| 4 · Blobs | `python show_blobs.py <project> [<bin>]` | `--seed N` for other images, `--n 18` for more |
| 5 · EcoTaxa tables | `python make_ecotaxa.py <project> --operator "Full Name" --blobs` | `--qcdby`, `--project-name`, `--ship`, `--cruise`, `--workers`; without `--blobs`, no blobs. `--bins BIN_OR_DAY …`: only those bins (or days), made again; a failure keeps the old zip `--include-bad`: also the bad bins of step 2 (left out by default). `--tables-only`: the EcoTaxa table of each bin without images, in `ecotaxa_tables_seastar/`, to update objects already in EcoTaxa (corrected metadata, new QC). |
| BODC iFDO submission | `python make_bodc.py <project>` | Reads the header saved on the BODC page (`bodc/bodc_header.json`; the template's values the first time). `--bins BIN_OR_DAY …`: hashed again; `--include-bad`; `--workers` (files read at a time, 4) |
| Blobs for zips made by `seastar ifcb_to_ecotaxa` | `python ecotaxa.py --blobs <project> <zip> [<zip> ...]` | Running it twice adds nothing |

Every script has `--help`. The protocol gives examples and what each check means: [docs/PROTOCOL.md](docs/PROTOCOL.md).

### The app

<img src="docs/ifcb_app_icon.png" alt="IFCB pipeline app icon: the IFCB instrument, an arrow, and a grid of plankton vignettes" width="128" align="right">

The same five steps, one page each, in the menu on the left: **Current status** (one or several projects at once: bins, raw data check, features, metadata and EcoTaxa tables with their dates, and the steps done out of order), group **Process** (steps 1 to 5 and Compare EcoTaxa tables), then **EcoTaxa statistics** (live and read only, with each person's own EcoTaxa account: classification progress of the IFCB projects, validated objects per taxon, living and not living) and **BODC · iFDO submission** (the spreadsheet and reference files for BODC). The icon of each step tells where it stands for the project chosen: ✅ done, ⚠️ something to look at, ☐ to do, ⏳ running. **Browse…** buttons for the folders and the spreadsheet, progress bars, the figures and the images shown on the page.

On Windows:

1. Double-click `ifcb_app/create_shortcut.bat` once: it puts an **IFCB pipeline** shortcut on the desktop.
2. Start the app from that shortcut. Keep the black window open while you use the app, and close it to stop the app.

The launcher (`start_ifcb_app.bat`) uses the conda environment `ifcb_app` when there is one, otherwise the Python of the computer. On the first start, it installs the requirements (Streamlit, pandas, Pillow, openpyxl, vl-convert, WHOI ifcb-features and SeaSTAR from the `feature/one-acquisition-per-bin` branch of this fork, pull request #22, until it is released; an older SeaSTAR is replaced at start). Installing WHOI ifcb-features needs [git](https://git-scm.com).

On any system, after the install of the command line section: `python -m streamlit run app.py` in `ifcb_app`.

The feature extraction and the EcoTaxa tables started from the app run as their own process. They go on if the browser tab is closed, as long as the computer stays on and awake. On one core, a bin of about 5,000 ROIs takes about 2 minutes to extract.

### Files

| File | Role |
|---|---|
| `create_project.py`, `project_status.py`, `make_figures.py`, `show_positions.py`, `extract_features.py`, `show_blobs.py`, `make_metadata.py`, `make_ecotaxa.py`, `make_bodc.py` | The command line, one script per step (table above). The app starts `extract_features.py` and `make_ecotaxa.py` itself |
| `app.py` | Starts the app: the menu on the left, in four groups, and the icon of each step |
| `steps/status.py` | The Current status page (`project.timeline`, also printed by `project_status.py`) |
| `steps/step1_project.py` … `steps/step5_ecotaxa.py` | The pages of steps 1 to 5 |
| `ecotaxa_api.py`, `steps/ecotaxa_api.py` | EcoTaxa statistics, read only through the EcoTaxa API; the token is kept in `Documents/.R/ecotaxa/token`, as the R package ecotaxarapi does (the password is never saved) |
| `make_bodc.py`, `steps/bodc.py`, `bodc_ifdo_template.xlsx` | BODC iFDO submission: the script, its page and the empty iFDO template (from the JC282 submission) |
| `common.py` | Pieces shared by the pages of the steps: the project chosen, the background runs, where each step stands |
| `compare.py` | Page **Compare EcoTaxa tables**: a text report comparing the column names and types of the EcoTaxa tables of several projects, run when you click Compare |
| `ui.py` | The folder field with **Browse…**, shared by the pages |
| `project.py` | Naming, creating and scanning a project folder (no interface code) |
| `metadata.py` | Builds `metadata_ecotaxa.csv` from the spreadsheet and the chosen columns, and the checks (no interface code) |
| `metadata_columns.csv` | The shared list of metadata fields: EcoTaxa column(s), type `f`/`t`, unit, value if empty, expected range. Columns added from the page are written here |
| `qc.py` | The quality check figures, used by the pages of steps 2 and 3 and by `make_figures.py` (no interface code) |
| `land-50m.json` | Land outline of the maps (Natural Earth 1:50m, public domain, from world-atlas, ISC licence), kept with the app so the maps work offline; the isobaths come from NOAA ETOPO1 (public domain), asked once per area and kept in `%LOCALAPPDATA%ifcb_appbathymetry` |
| `whoi/extract_slim_features.py` | Copied unchanged from WHOI ifcb-features v1.3.1 (MIT licence, `whoi/LICENSE`): this script is not part of the pip package |
| `ecotaxa.py` | Adds the blobs to the EcoTaxa zips made by SeaSTAR, as `img_rank` 1 rows (used by `make_ecotaxa.py --blobs`, or alone: table above) |
| `test_project.py`, `test_metadata.py`, `test_ecotaxa.py`, `test_bodc.py` | Tests: `python test_project.py`, `python test_metadata.py`, `python test_ecotaxa.py`, `python test_bodc.py` |
| `make_icon.py` | Draws `ifcb_app.ico` and `docs/ifcb_app_icon.png` |

---

# SeaSTAR

SeaSTAR (Sea-faring System for Tagging, Attribution and Redistribution) is a CLI and GUI application for processing biodiversity data collected at sea.

## Use cases
Currently SeaSTAR focuses on processing data collected on the IFCB instrument. It has functionality for interactions with EcoTaxa and CRAB.

## How to install and basic use
```
$ pip install seastartool
Collecting seastartool
  Downloading seastartool-0.1-py3-none-any.whl.metadata (1.1 kB)
[...]
Successfully installed seastartool-0.1
```

SeaSTAR has in-built help which you can access using:
```
$ seastar --help
```

For more guides on how to use the software (such as to extract features or generate EcoTaxa tables), see the [wiki](https://github.com/NOC-OI/seastar/wiki).

## An example with the IFCB
Given an example data:
```
raw/
  D20250810/
    D20250810T164958_IFCB225.adc
    D20250810T164958_IFCB225.hdr
    D20250810T164958_IFCB225.roi
    D20250810T171346_IFCB225.adc
    D20250810T171346_IFCB225.hdr
    D20250810T171346_IFCB225.roi
    D20250810T173732_IFCB225.adc
```

### Extracting features (IFCB)
```
$ seastar ifcb_v4_features -i raw/D20250810/*.hdr -o features/D20250810/
```

### Creating EcoTaxa tables
```
$ seastar ifcb_to_ecotaxa -i raw/D20250810/*.hdr ./metadata/A16N_metadata_filtered.csv --operator "Sample Operator" --qcdby "Sample Supervisor" --project "Sample Project" --nonull --ship "Sample Ship" --depth 5 -o
```



