# 08_parsing_comparison.R
# Section 3.5 of the manuscript. What the corrected person parsing changed, and how much the
# jury results move between the original scrape (name keys) and the corrected data (Person_ID).
# Only observed values are compared here; the benchmarks of the corrected data come from 04_network.R.

library(readxl)
library(dplyr)

NEW <- "data/entire_su_corrected.xlsx"
OLD <- "data/entire_su_original.xlsx"
SU <- 'Софийски университет "Св. Климент Охридски"'
DOC <- c('ОНС "доктор"', "кандидат на науките")

cat("== What was wrong in the original jury table ==\n")
issues <- read_excel(NEW, "old_parser_issues")
old_jl <- read_excel(OLD, "jury_long", guess_max = 1e5)
new_jl <- read_excel(NEW, "jury_long", guess_max = 1e5)
persons <- read_excel(NEW, "persons", guess_max = 1e5)
cat(sprintf("Original rows %d, rows with a problem %d (%.1f%%)\n", nrow(old_jl), nrow(issues), 100 * nrow(issues) / nrow(old_jl)))
print(sort(table(issues$Issue), decreasing = TRUE))
cat(sprintf("\nCorrected rows %d, distinct people on juries or as advisors %d, persons in total %d\n",
            nrow(new_jl), n_distinct(new_jl$Person_ID), nrow(persons)))
cat(sprintf("Rows matched to SU staff, original %d, corrected %d\n", sum(old_jl$Is_Listed_Staff), sum(!is.na(new_jl$Staff_NACID_URL))))
cat(sprintf("Scientific consultants separated from advisors %d\n", sum(new_jl$Is_Consultant)))
cat(sprintf("Name pairs merged into one person %d, homonym groups kept apart %d, items left for review %d\n",
            nrow(read_excel(NEW, "merged_names")), n_distinct(read_excel(NEW, "homonyms")$Homonym_Group),
            nrow(read_excel(NEW, "review_queue"))))
tiers <- table(substr(new_jl$Match_Tier, 1, 1))
print(round(100 * prop.table(tiers), 1))

cat("\n== Observed jury statistics with the original parsing ==\n")
# the original method: candidates by first + last name, advisors and jurors by first initial + surname
name_key <- function(n) sapply(strsplit(trimws(n), "\\s+"), function(x) if (length(x) >= 2) paste(x[1], x[length(x)]) else x[1])
ini <- function(k) sapply(strsplit(trimws(gsub(".", ". ", k, fixed = TRUE)), "\\s+"), function(x)
  if (length(x) >= 2 && !is.na(x[1])) paste0(toupper(substr(x[1], 1, 1)), "|", tolower(x[length(x)])) else NA)
to_date <- function(x) { out <- rep(as.Date(NA), length(x)); ok <- grepl("[0-9]{1,2}\\.[0-9]{1,2}\\.[0-9]{4}", x)
  out[ok] <- as.Date(regmatches(x, regexpr("[0-9]{1,2}\\.[0-9]{1,2}\\.[0-9]{4}", x)), "%d.%m.%Y"); out }

ev <- read_excel(OLD, "events", guess_max = 1e5) %>%
  mutate(cand = name_key(Name), eid = paste0(NACID_URL, "#", Event_Order), date = to_date(Event_Date))
jl <- old_jl %>% mutate(eid = paste0(NACID_URL, "#", Event_Order), i = ini(Person_Key))
staff <- unique(ev$cand); staff_i <- unique(na.omit(ini(staff)))
adv <- jl %>% filter(Role == "Advisor", Rank_or_Degree %in% DOC, !is.na(i)) %>% distinct(NACID_URL, a_i = i)
J <- jl %>% filter(Role != "Advisor") %>% select(eid, NACID_URL, Person_Key, i) %>%
  inner_join(ev %>% select(eid, cand, date, Section, Rank_or_Degree, Institution), by = "eid") %>%
  filter(!is.na(date)) %>% distinct(eid, Person_Key, .keep_all = TRUE)
juries <- J %>% group_by(eid) %>% summarise(cand = first(cand), url = first(NACID_URL), date = first(date),
  sec = first(Section), rank = first(Rank_or_Degree), inst = first(Institution)) %>% arrange(date, eid) %>% mutate(order = row_number())
app <- juries %>% filter(sec != "Degree", rank %in% c("Главен асистент", "Доцент", "Професор"), inst == SU, url %in% adv$NACID_URL)
eligible <- unique(adv$NACID_URL[adv$a_i %in% staff_i])
h <- J %>% inner_join(app %>% select(eid, url), by = "eid") %>% inner_join(adv, by = c("url" = "NACID_URL", "i" = "a_i")) %>% pull(eid)
a <- app %>% filter(url %in% eligible) %>% mutate(hit = eid %in% h)
br <- tapply(a$hit, a$rank, mean)
Si <- J %>% filter(!is.na(i)) %>% distinct(eid, cand, i) %>% inner_join(juries %>% select(eid, order), by = "eid")
rp <- Si %>% filter(eid %in% app$eid) %>% inner_join(Si, by = c("cand", "i"), suffix = c("", ".b"), relationship = "many-to-many") %>%
  filter(order.b < order) %>% pull(eid)
E <- J %>% filter(Person_Key %in% staff, Person_Key != cand) %>% distinct(from = Person_Key, to = cand)
ar <- paste(E$from, E$to)
tw <- inner_join(E, E, by = c("to" = "from"), suffix = c("", "2"), relationship = "many-to-many") %>% filter(to2 != from)
old_obs <- c(adv_ca = br[["Главен асистент"]], adv_doc = br[["Доцент"]], adv_prof = br[["Професор"]],
             adv_person = mean((a %>% group_by(url) %>% summarise(h = any(hit)))$h),
             repeat_share = mean(app$eid %in% rp), edges = nrow(E), recip = sum(paste(E$to, E$from) %in% ar) / 2,
             cycles3 = sum(paste(tw$to2, tw$from) %in% ar) / 3, trans = sum(paste(tw$from, tw$to2) %in% ar))
old_n <- c(elig_ca = sum(a$rank == "Главен асистент"), elig_doc = sum(a$rank == "Доцент"), elig_prof = sum(a$rank == "Професор"))

new_obs <- readRDS("output/network.rds")$obs[names(old_obs)]
comparison <- data.frame(statistic = names(old_obs), original_parsing = round(old_obs, 3), corrected = round(new_obs, 3))
write.csv(comparison, "output/tables/parsing_comparison.csv", row.names = FALSE)
print(comparison, row.names = FALSE)
cat("Juries with an eligible advisor under the original parsing\n"); print(old_n)
