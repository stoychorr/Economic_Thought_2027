# 05_feba.R
# Section 5.5, Table 2. Scopus output and internal origin at the Faculty of Economics and Business Administration.

library(readxl)
library(dplyr)
library(sandwich)
library(lmtest)

f <- read_excel("data/inbreeding_at_FEBA.xlsx", sheet = "main_database") %>%
  filter(!is.na(AI)) %>%
  mutate(ly = log(Scopus_all + 1),
         title = factor(recode(trimws(Academic_title), "Ас." = "assistant", "Гл. ас." = "chief_assistant",
                               "Доц." = "docent", "Проф." = "professor"),
                        levels = c("assistant", "chief_assistant", "docent", "professor")),
         dept = factor(Department),
         t = suppressWarnings(as.numeric(Time_from_phd_to_FEBA)),
         fast = as.numeric(!is.na(t) & t > -365))       # hired before the PhD or within a year after it
cat(sprintf("N = %d, internal = %.1f%%, silver cord corrected = %.1f%%\n", nrow(f), 100 * mean(f$AI), 100 * mean(f$AI_corr)))

ols <- list(
  m1 = lm(ly ~ AI, data = f),
  m2 = lm(ly ~ AI + title, data = f),
  m3 = lm(ly ~ AI + title + dept, data = f),
  m4 = lm(ly ~ AI + title + dept + International_collaboration + Only_national_collab + Only_institutional_collaboration, data = f),
  m5 = lm(ly ~ AI_corr + title + dept + International_collaboration + Only_national_collab + Only_institutional_collaboration, data = f))

rows <- c("AI", "AI_corr", "titlechief_assistant", "titledocent", "titleprofessor")
tab <- sapply(ols, function(m) {
  ct <- coeftest(m, vcov = vcovHC(m, type = "HC1"))
  cells <- sapply(rows, function(r) if (r %in% rownames(ct)) {
    stars <- ifelse(ct[r, 4] < 0.01, "***", ifelse(ct[r, 4] < 0.05, "**", ifelse(ct[r, 4] < 0.1, "*", "")))
    sprintf("%.3f%s (%.3f)", ct[r, 1], stars, ct[r, 2])
  } else "")
  c(cells, R2 = sprintf("%.3f", summary(m)$r.squared), N = nobs(m))
})
print(noquote(tab))
write.csv(tab, "output/tables/table2_feba_ols.csv", fileEncoding = "UTF-8")
cat(sprintf("Raw gap in Scopus output for internal staff: %.1f%%\n", 100 * (exp(coef(ols$m1)["AI"]) - 1)))

cat("\nLogit, probability of being internal\n")
lg <- list(l1 = glm(AI ~ ly, family = binomial, data = f),
           l2 = glm(AI ~ ly + fast, family = binomial, data = f),
           l3 = glm(AI ~ ly + fast + title + dept, family = binomial, data = f))
for (n in names(lg)) {
  ct <- coeftest(lg[[n]], vcov = vcovHC(lg[[n]], type = "HC1"))
  print(round(ct[intersect(c("ly", "fast"), rownames(ct)), , drop = FALSE], 3))
}
