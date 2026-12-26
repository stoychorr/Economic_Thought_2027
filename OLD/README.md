# Replication package

Игри, надигравания и академичен инбрийдинг в университетските среди в България

Stoycho Rusinov, Center for the Study of Democracy and New Bulgarian University

This package reproduces every number, table and figure in the manuscript from the raw data. It runs in about two minutes.

## How to run

Set this folder as the working directory in R or RStudio and run

```r
source("run_all.R", encoding = "UTF-8")
```

For a guided walk through every calculation, open `inbreeding_explained.Rmd` (or the already knitted `inbreeding_explained.html`). It recomputes all results in one file, explains each data transformation in plain words and gives every formula. Knitting it needs the rmarkdown package as well. Its numbers are identical to those of `run_all.R`.

Missing packages are installed automatically. Everything is written to `output/`, and the full console output is saved in `output/results_log.txt`. The package was tested with R 4.3.3, readxl 1.4.3, dplyr 1.1.4, ggplot2 3.4.4, sandwich 3.1.0, lmtest 0.9.40 and survival 3.5.8.

The scripts contain Cyrillic text and are read as UTF-8. On Windows this works out of the box with R 4.2 or later. On other systems `run_all.R` switches the session to a UTF-8 locale when needed.

## Folder structure

| Path | Content |
|---|---|
| `run_all.R` | Runs the seven scripts in order |
| `inbreeding_explained.Rmd` | Step by step explanation of every calculation, with formulas, in one file |
| `inbreeding_explained.html` | The same file knitted |
| `R/01_prepare.R` | Reads the NACID scrape, builds the person-level table and the three inbreeding measures |
| `R/02_descriptives.R` | Sections 5.1, 5.2, 5.3 (advisor on doctoral juries) and 5.5 (points), Table 1 |
| `R/03_reform.R` | Section 5.2, effect of the 2010 reform with equal observation windows and the Cox model |
| `R/04_network.R` | Sections 5.3 and 5.4, advisors and repeat evaluators on later juries, reciprocity, rings and triads against 200 permutations, plus the robustness run without provisional matches |
| `R/05_feba.R` | Section 5.5 and Table 2, Scopus output of the Faculty of Economics staff |
| `R/06_mannheim.R` | Section 5.6, Mannheim CDSE placements and publications |
| `R/07_figures.R` | Figures 1 to 7 |
| `R/08_parsing_comparison.R` | Section 3.5, what the corrected parsing changed and how the jury results moved |
| `data/` | Input data (see below) |
| `scraper/inbreeding_at_FEBA_v4.ipynb` | Python notebook that scraped the NACID register |
| `output/tables/` | Inbreeding by faculty, Table 1, Table 2, permutation benchmarks, comparison of the original and corrected parsing |
| `output/figures/` | Figures 1 to 7 as PNG files |

## Data

`data/entire_su_corrected.xlsx` is the scrape of the NACID academic staff register (ras.nacid.bg) for all 1,737 Sofia University profiles, with the names of advisors and jurors re-parsed. The sheet `events` has one row per degree or position (5,340 rows). The sheet `jury_long` has one row per person and role on each jury (20,864 rows), and its column `Person_ID` identifies the same person across all profiles. The column `Staff_NACID_URL` links a juror who is himself an SU academic to his own profile, and `Match_Tier` records how certain each identification is. The sheets `persons`, `merged_names`, `homonyms`, `review_queue` and `old_parser_issues` document every decision of the correction. All analyses use this file.

`data/entire_su_original.xlsx` is the original output of the scraper. It is used only by `R/08_parsing_comparison.R`, which shows what the correction changed. The scraper itself is the notebook in `scraper/`. It opens every profile with Playwright, expands all panels and the "Покажи повече информация" sections, and parses dates, advisors, jury chairs, members and reviewers. The register is public, so the scrape can be rerun, although profiles change over time.

`data/inbreeding_at_FEBA.xlsx` holds the hand-collected sample of 83 staff of the Faculty of Economics and Business Administration, with Scopus counts and SciVal collaboration shares (sheet `main_database`).

`data/graduates_publications.csv` and `data/works_all.csv` hold the 93 Mannheim CDSE economics PhD graduates from 2018 to 2026, their first placements from the official placement list and their works from OpenAlex after manual review of the name matches.

## Notes on the methods

Advisors, jurors and candidates are matched across profiles with `Person_ID` from the corrected jury table. An SU academic on a jury is recognised through `Staff_NACID_URL`. Scientific consultants are not counted as advisors. `R/04_network.R` also repeats the whole jury analysis with every provisional match (tiers C1 to C5) treated as a separate person, using 100 permutations.

Positions held before 2010 are incompletely recorded in the register. The timing analysis in `03_reform.R` is therefore restricted to people whose first recorded Sofia University position is assistant or chief assistant, and compares PhD cohorts 2000 to 2009 with 2010 to 2019 within a five-year window.

The permutation benchmark in `04_network.R` reshuffles evaluator seats across juries within 101 strata of professional field and period, so jury sizes and each evaluator's number of seats stay fixed. Conflicts (self-evaluation, a person seated twice on one jury) are resolved by swaps. The seed is fixed (`set.seed(2026)`), so repeated runs give identical results. Set the environment variable `N_PERM` to change the number of permutations.

Standard errors in Table 2 are heteroskedasticity robust (HC1), and p-values use the t distribution. The reform regressions cluster standard errors by faculty.
