# Silent Districts: An Uncertainty-Aware Spatial Analysis of Survey–Police Violence Discordance Across Indian Districts

Silent Districts is a final-year B.Tech AI and ML research project at SRMIST Chennai. It investigates whether survey-estimated intimate partner violence and police registration show different spatial patterns on defensibly comparable Indian district geographies. The project will evaluate data coverage, jurisdiction alignment, measurement differences and the uncertainty of any comparison.

## Day 1 status

The acquisition and inspection workflow is implemented and tested. The candidate district survey input is the published NFHS-4 small-area table for 2015–2016. The NFHS-5 domestic violence sample supports state and national estimates. The later NFHS-5 district releases remain candidate sources for socioeconomic context. District linkage, denominator selection and the analytical outcome await methodological approval.

## Run on Windows

From the repository root with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -X utf8 scripts/run_day1.py
```

The dependency lock records the tested Windows x86-64 Python 3.12 environment. Reuse the existing project environment if present. Pass `--offline` to inspect existing files without making network requests. The workflow retains validated raw files, rechecks their SHA-256 on reruns and writes a download manifest, JSON profiles, a CSV summary and a Markdown inspection report under `private_outputs/day1/`. A failed direct download, invalid local file or inspection error produces a nonzero exit status after those outputs have been written.

For manual files, follow the destination and format in the [source register](docs/data_sources.md) and rerun the workflow. A locally placed file is validated structurally and recorded with local provenance. Keep the publisher's original bytes and independently record the date and URL of a manual transfer.

## Repository layout

| Path | Contents |
| --- | --- |
| `configs/` | Source candidates, output paths and unresolved design decisions |
| `src/acquisition/`, `scripts/` | Download validation, source inspection and the Day 1 entry point |
| `docs/` | Source register, proposed schema and decisions |
| `tests/` | Software tests using temporary synthetic inputs |
| `data/raw/`, `data/interim/`, `data/processed/`, `data/external/` | Ignored local data |
| `data/crosswalk/`, `outputs/`, `private_outputs/` | Local working mappings, inspection outputs and private reports |
| `notebooks/`, `src/spatial/`, `src/models/` | Scaffolding for later work |

## Data availability and research integrity

Public aggregate sources are linked in the [source register](docs/data_sources.md). Raw files, restricted survey data, unpublished documents, credentials and sensitive outputs stay local. Published NFHS-4 district estimates depend on a small-area model. Police case counts reflect registration under specific legal categories and jurisdictions. Compare the measures only after checking period, geography, eligibility and denominator. Discordance alone cannot identify the probability of reporting, district violence burden or intent.

Person 1 leads data engineering, spatial research and the review presentation on `data-spatial`. Person 2 leads statistical methods, machine learning, literature and manuscript integration on `models-research`. Major design changes require both researchers and the supervisor.

## Run Day 2

From the repository root, with the Day 1 verified sources and manifest in place:

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/run_day2.py --offline
```

The run produces private source extracts, crosswalk audits and provisional coverage panels. Exit code 2 means a recorded scientific check remains open. The diagnostic tables and manifests are still written. See [cleaning](docs/cleaning_log.md), [harmonisation](docs/harmonisation_methodology.md) and the [data dictionary](docs/data_dictionary.md).

## Run Day 3

This is research in progress. Day 3 verifies the Day 2 baseline and writes private source diagnostics, geometry weights and a scientific gate record. A comparative dataset release requires joint review. See the [reproduction guide](docs/reproduction_guide.md).

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/run_day3.py --offline
```

## Run Day 4

Day 4 adds a historical state feasibility pathway, independent source checks and synthetic statistical and spatial demonstrations. Real comparative analysis and modelling require a joint written release. See the [reproduction guide](docs/reproduction_guide.md) and [scientific gate](docs/scientific_gate.md).

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/run_day4.py --validate-only
.\.venv\Scripts\python.exe -X utf8 scripts/run_day4.py --offline
.\.venv\Scripts\python.exe -X utf8 scripts/run_day4.py --synthetic
```
