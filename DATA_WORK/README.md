# Игри, надигравания и академичен инбридинг в университетските среди в България

Data and code for the manuscript by Stoycho Rusinov (Center for the Study of Democracy and New Bulgarian University).

Every number, table and figure of the manuscript is produced by one file, `inbreeding_analysis.Rmd`. It is opened in RStudio and knitted. Missing packages are installed by the file itself, about four minutes are needed, and the result is saved as `inbreeding_analysis.html`. The chapters follow the sections of the manuscript, and at the end each printed number is listed next to the computed one.

The full description of the folders, the data files and the steps for updating them is given in `Guide_what_is_where.docx`.

| Folder or file | Content |
|---|---|
| `inbreeding_analysis.Rmd` | The whole analysis, in the order of the manuscript |
| `inbreeding_analysis.html` | The same file, already knitted |
| `Guide_what_is_where.docx` | Guide to the repository |
| `1_scrapers/` | Programs that collected the data (NACID, Mannheim, IZA) |
| `2_nacid_tools/` | Audit program and viewer for the NACID tables |
| `3_data/` | All input data, one folder per source |
| `4_output/` | Tables and figures written by the Rmd |
| `5_iza_companion_paper/` | The two analyses of the companion paper on the IZA network |
| `6_archive/` | Pilot scrapes of two faculties and the saved web pages of the IZA benchmark |

The four sources carry the same number and name in every folder, `1_sofia_university`, `2_feba`, `3_mannheim` and `4_iza`. The FEBA sample was collected by hand, so no scraper belongs to it.

The scrapers are run from their own folders. The key for OpenAlex is read from the environment variable `OPENALEX_API_KEY`.
