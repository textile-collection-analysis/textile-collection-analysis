# Mapping Post-Consumer Textile Collection Routes in England, 2019–20 to 2024–25

## Study scope

The study examines reported household textile and footwear collection in England. Four WasteDataFlow question codes are included:

| Code | Collection route |
|---|---|
| Q010 | Household kerbside collection by local authorities or contractors |
| Q012 | Household kerbside collection by non-contracted voluntary or community organisations |
| Q017 | Bring-site collection operated by local authorities or contractors |
| Q033 | Bring-site collection operated by voluntary or community organisations |

Commercial collection (Q011) and civic amenity routes (Q014 and Q016) fall outside the selected scope. WRAP indicators provide separate UK-level context; they are not merged with the English authority panel.

## Data sources

- **DEFRA WasteDataFlow:** https://www.data.gov.uk/dataset/0e0c12d8-24f6-461f-b4bc-f6d6a5bf2de5/waste-data-flow (Open Government Licence).
- **WasteDataFlow question guidance:** GN4 Section 8, version 2.0f, 13 December 2024. https://www.wastedataflow.org/documents/guidancenotes/SystemManual/GN4_Section_8_Question_by_question_guidance.pdf
- **WRAP:** source URLs and the original reporting references are recorded in the WRAP indicator and edge tables.

The six annual WasteDataFlow files contain 591,512 records. Screening identifies 28,019 textile-related records. Applying the defined scope and overlap checks retains 11,218 records and produces 3,592 authority-year-route-material-purpose observations. The source manifest lists annual source URLs, record counts, file sizes and SHA-256 checksums. Original retrieval dates are not recorded in the manifest.

Population figures are taken from question Q001, which uses ONS population estimates. Annual population is calculated from the mean of four quarterly values. Dwelling stock, taken from question Q002, is used in a sensitivity analysis. The legacy household count is not used because it is no longer updated.

## Repository structure

| File or folder | Description |
|---|---|
| Shubham_Textile_Analysis.ipynb | Executed Python notebook |
| analysis.py | Python analysis script |
| requirements.txt | Python package requirements |
| scripts/ | Source collection and data-processing scripts |
| data/ | Extracted source records, demographic data, WRAP indicators and source manifest |
| outputs/analysis_dataset.csv | Eligible annual collection observations |
| outputs/fixed_effects_sample.csv | Main fixed-effects estimation dataset |
| outputs/ | Statistical tables, quality checks and supporting results |
| figures/ | Analytical charts and Sankey diagram |

## Reproducing the analysis

1. Install the Python packages listed in requirements.txt.
2. Open Shubham_Textile_Analysis.ipynb in Jupyter from the repository root.
3. Run the notebook cells in order. Alternatively, run python analysis.py.

The notebook regenerates the analytical datasets, statistical outputs and figures from the included input tables.

To reproduce extraction from the original annual CSV files, place the six files listed in data/source_manifest.csv in data/raw/. Run python scripts/prepare_denominators.py and python scripts/01_wastedataflow.py --local-only. The offline extraction does not populate source URLs; the corresponding URLs are listed in the source manifest. The source-collection script also supports online retrieval. The full annual CSV files are stored separately because of their size. The raw_csv_line field identifies a line in the extracted textile CSV rather than the full annual source file.

## Analytical approach

Eligible annual observations require reported collection for reuse or recycling in all four quarters, positive population data for all four quarters and no outstanding material-overlap review flag. An adjacent annual population change greater than 25% is a continuity warning; flagged authorities are excluded from the inferential analysis. This is a screening rule rather than a verified geographical boundary crosswalk. Missing observations are not replaced with zero. Rejected tonnage is recorded separately.

The primary fixed-effects model includes authority-code effects, financial year indicators and route-by-year interactions. Standard errors are clustered by authority. The within-estimator is cross-checked against a dummy-variable regression. Matched route comparisons use Wilcoxon signed-rank and sign tests, with a bootstrap confidence interval for the median difference. Friedman tests are used for complete six-year series in Q010 and Q017. Sensitivity analyses use dwelling stock, operator-specific year effects, contractor-only observations and an exploratory log-transformed rate model. Holm adjustment is applied to the three primary hypothesis tests.

All comparisons describe the observed reporting subset. Results do not establish the complete quantity of textile collection in England, confirmed downstream recycling, firm-to-firm material transfers or causal effects.
