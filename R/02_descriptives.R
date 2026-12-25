# 02_descriptives.R
# Sections 5.1, 5.2 and 5.5 of the manuscript, Table 1, data for Figures 5 and 7.

library(dplyr)
d <- readRDS("output/prepared.rds")
P <- d$P; ev <- d$ev; jl <- d$jl; SU <- d$SU

cat("\n== 5.1 Inbreeding ==\n")
cat(sprintf("Strict (PhD from SU): %.1f%% of %d\n", 100 * mean(P$inbred_strict, na.rm = TRUE), sum(!is.na(P$inbred_strict))))
cat(sprintf("Faculty level: %.1f%% of %d\n", 100 * mean(P$inbred_fac, na.rm = TRUE), sum(!is.na(P$inbred_fac))))
cat(sprintf("Silver cord proxy: %.1f%% of %d\n", 100 * mean(P$inbred_proxy, na.rm = TRUE), sum(!is.na(P$inbred_proxy))))

by_fac <- P %>% group_by(faculty) %>%
  summarise(strict = mean(inbred_strict, na.rm = TRUE), n_strict = sum(!is.na(inbred_strict)),
            faculty_level = mean(inbred_fac, na.rm = TRUE), proxy = mean(inbred_proxy, na.rm = TRUE),
            n_proxy = sum(!is.na(inbred_proxy))) %>%
  arrange(desc(strict))
write.csv(by_fac, "output/tables/inbreeding_by_faculty.csv", row.names = FALSE, fileEncoding = "UTF-8")
print(as.data.frame(by_fac %>% filter(n_strict >= 18) %>% mutate(across(c(strict, faculty_level, proxy), ~ round(100 * .x, 1)))))

cat("\n== 5.2 Hired before the PhD ==\n")
both <- P %>% filter(!is.na(phd_date), !is.na(first_su))
cat(sprintf("Among staff with a PhD: %.1f%% of %d\n", 100 * mean(both$gap_days < 0), nrow(both)))
H <- P %>% filter(!is.na(first_su)) %>%
  mutate(before = (!is.na(gap_days) & gap_days < 0) | is.na(phd_date))
cat(sprintf("Including assistants without a PhD (%d of them): %.1f%% of %d\n",
            sum(is.na(H$phd_date)), 100 * mean(H$before), nrow(H)))

# Table 1
period <- function(y) cut(y, c(1900, 2009, 2017, 2100), labels = c("до 2009", "2010 до 2017", "от 2018"))
t1a <- H %>% mutate(per = period(as.numeric(format(first_su, "%Y")))) %>%
  group_by(per) %>% summarise(before_phd = round(100 * mean(before), 1), n = n())
doc <- d$su_pos %>% filter(Rank_or_Degree == "Доцент") %>% arrange(start) %>%
  distinct(NACID_URL, .keep_all = TRUE) %>%
  inner_join(P %>% select(NACID_URL, phd_date), by = "NACID_URL") %>%
  mutate(yrs = as.numeric(start - phd_date) / 365.25, per = period(as.numeric(format(start, "%Y"))))
t1b <- doc %>% filter(!is.na(per)) %>% group_by(per) %>%
  summarise(n_docents = n(), within2 = sum(yrs >= 0 & yrs < 2, na.rm = TRUE),
            share2 = round(100 * sum(yrs >= 0 & yrs < 2, na.rm = TRUE) / n(), 1),
            within1 = sum(yrs >= 0 & yrs < 1, na.rm = TRUE), median_years = round(median(yrs, na.rm = TRUE), 1))
table1 <- left_join(t1a, t1b, by = "per")
write.csv(table1, "output/tables/table1_timing.csv", row.names = FALSE, fileEncoding = "UTF-8")
print(as.data.frame(table1))

cat("\n== 5.3 Advisor on the doctoral jury, by year of defence ==\n")
# people are matched by Person_ID, the stable identifier of the corrected data; scientific consultants are not advisors
jl <- jl %>% mutate(eid = paste0(NACID_URL, "#", Event_Order))
phd <- ev %>% filter(Section == "Degree", Rank_or_Degree == 'ОНС "доктор"', Institution == SU) %>%
  mutate(eid = paste0(NACID_URL, "#", Event_Order), yr = as.numeric(format(coalesce(def_date, date), "%Y")))
adv <- jl %>% filter(Role == "Advisor", !Is_Consultant) %>% distinct(eid, Person_ID)
jur <- jl %>% filter(Role != "Advisor") %>% distinct(eid, Person_ID)
hit <- inner_join(adv, jur, by = c("eid", "Person_ID")) %>% distinct(eid) %>% mutate(hit = TRUE)
phd_j <- phd %>% filter(eid %in% adv$eid, eid %in% jur$eid) %>%
  left_join(hit, by = "eid") %>% mutate(hit = coalesce(hit, FALSE))
print(as.data.frame(phd_j %>% group_by(period = cut(yr, c(2009, 2012, 2015, 2018, 2021, 2026))) %>%
  summarise(advisor_on_jury = round(100 * mean(hit), 1), n = n())))

cat("\n== 5.5 Declared points ==\n")
pts <- ev %>% filter(!is.na(Total_Points), Total_Points > 0)
x1 <- pts$Total_Points[pts$Rank_or_Degree == 'ОНС "доктор"']
x2 <- pts$Total_Points[pts$Rank_or_Degree == "Доцент" & pts$Section != "Degree"]
cat(sprintf("Doctor: n = %d, median = %g, share in [80, 90) = %.1f%%\n", length(x1), median(x1), 100 * mean(x1 >= 80 & x1 < 90)))
cat(sprintf("Docent: n = %d, share in [400, 440) = %.1f%%, below 400 = %.1f%%\n", length(x2),
            100 * mean(x2 >= 400 & x2 < 440), 100 * mean(x2 < 400)))
saveRDS(list(by_fac = by_fac, x1 = x1, x2 = x2), "output/descriptives.rds")
