# run_all.R
# Reproduces every number, table and figure of
# "Games, gaming and academic inbreeding in Bulgarian universities" (manuscript in Bulgarian).
# Open this folder as the working directory and run   source("run_all.R", encoding = "UTF-8")
# Console output is also written to output/results_log.txt.

needed <- c("readxl", "dplyr", "ggplot2", "sandwich", "lmtest", "survival")
missing <- needed[!needed %in% rownames(installed.packages())]
if (length(missing) > 0) install.packages(missing)

# the scripts contain Cyrillic text, so the session must run in a UTF-8 locale (default on Windows with R 4.2 or later)
if (!l10n_info()[["UTF-8"]]) for (loc in c("C.UTF-8", "en_US.UTF-8")) if (suppressWarnings(Sys.setlocale("LC_CTYPE", loc)) != "") break
dir.create("output/tables", recursive = TRUE, showWarnings = FALSE)
dir.create("output/figures", recursive = TRUE, showWarnings = FALSE)

log_con <- file("output/results_log.txt", open = "wt", encoding = "UTF-8")
sink(log_con, split = TRUE)
for (s in c("01_prepare.R", "02_descriptives.R", "03_reform.R", "04_network.R",
            "05_feba.R", "06_mannheim.R", "07_figures.R", "08_parsing_comparison.R")) {
  cat("\n\n########", s, "########\n")
  source(file.path("R", s), encoding = "UTF-8", echo = FALSE)
}
sink()
close(log_con)
cat("Done. See output/results_log.txt, output/tables and output/figures\n")
