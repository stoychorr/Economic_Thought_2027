# 06_mannheim.R
# Section 5.6. Placements and publications of the Mannheim CDSE economics PhD graduates, 2018 to 2026.

library(dplyr)

g <- read.csv("data/graduates_publications.csv", encoding = "UTF-8")
w <- read.csv("data/works_all.csv", encoding = "UTF-8")

cat("Graduates:", nrow(g), "\n")
cat("First placement at the University of Mannheim:",
    sum(grepl("University of Mannheim|Universität Mannheim", g$first_placement, ignore.case = TRUE)), "\n")
cat("First placement at ZEW:", sum(grepl("ZEW|European Economic Research", g$first_placement)), "\n")
print(round(100 * prop.table(table(g$category)), 1))

clean <- g %>% filter(matched, !merged_profile)
cat("Reliable OpenAlex profiles:", nrow(clean), "\n")

# journal articles of the reliable profiles, titles de-duplicated per graduate
J <- w %>% inner_join(g %>% select(name, cohort, merged_profile), by = c("grad_name" = "name")) %>%
  filter(!merged_profile, source_type == "journal", type == "article") %>%
  distinct(grad_name, title, .keep_all = TRUE) %>%
  mutate(after = year > cohort)
cat(sprintf("Journal articles: %d, published after the graduation year: %.1f%%\n", nrow(J), 100 * mean(J$after)))
top <- J %>% filter(tier != "other")
cat(sprintf("Top 5 or top field articles: %d, after the graduation year: %.1f%%\n", nrow(top), 100 * mean(top$after)))

old <- g %>% filter(cohort <= 2021)
cat(sprintf("Cohorts 2018 to 2021 (n = %d): no journal article %.1f%%, at least one top 5 or top field article %.1f%%\n",
            nrow(old), 100 * mean(coalesce(old$journal_articles, 0) == 0),
            100 * mean(coalesce(old$top5, 0) + coalesce(old$top_field, 0) > 0)))
