# 01_prepare.R
# Reads the NACID scrape of Sofia University (corrected person parsing) and builds the person-level table P.
# Output: output/prepared.rds

library(readxl)
library(dplyr)

SU <- 'Софийски университет "Св. Климент Охридски"'
DOC <- c('ОНС "доктор"', "кандидат на науките")
RANKS <- c("Асистент", "Главен асистент", "Доцент", "Професор")

ev <- read_excel("data/entire_su_corrected.xlsx", sheet = "events", guess_max = 1e5)
jl <- read_excel("data/entire_su_corrected.xlsx", sheet = "jury_long", guess_max = 1e5)

# dd.mm.yyyy -> Date (the first date found in the string)
to_date <- function(x) {
  m <- regmatches(x, regexpr("[0-9]{1,2}\\.[0-9]{1,2}\\.[0-9]{4}", x))
  out <- rep(as.Date(NA), length(x))
  out[!is.na(x) & grepl("[0-9]{1,2}\\.[0-9]{1,2}\\.[0-9]{4}", x)] <- as.Date(m, format = "%d.%m.%Y")
  out
}

ev <- ev %>%
  mutate(date = to_date(Event_Date),
         eff = to_date(Effective_From),
         start = coalesce(eff, date),
         def_date = to_date(Defense_Date))

# first doctoral degree of each person
deg <- ev %>%
  filter(Section == "Degree", Rank_or_Degree %in% DOC) %>%
  mutate(phd_date = coalesce(def_date, date),
         phd_origin = case_when(Defended_Abroad == "Yes" ~ "abroad",
                                Institution == SU ~ "SU",
                                Institution == "ВАК" ~ "VAK",
                                TRUE ~ "other_BG")) %>%
  arrange(phd_date) %>%
  distinct(NACID_URL, .keep_all = TRUE)

pos <- ev %>% filter(Section != "Degree", Rank_or_Degree %in% RANKS)
su_pos <- pos %>% filter(Institution == SU)

# current position at SU (latest start, rows without a start date sort last as in the original analysis)
cur <- ev %>%
  filter(Section == "Current position", Institution == SU) %>%
  arrange(start) %>%
  group_by(NACID_URL) %>% slice_tail(n = 1) %>% ungroup()

first_su <- su_pos %>% group_by(NACID_URL) %>%
  summarise(first_su = suppressWarnings(min(start, na.rm = TRUE))) %>%
  mutate(first_su = if_else(is.infinite(first_su), as.Date(NA), first_su))
first_rank <- su_pos %>% arrange(start) %>% distinct(NACID_URL, .keep_all = TRUE) %>%
  select(NACID_URL, first_rank = Rank_or_Degree)

P <- cur %>%
  select(NACID_URL, Name, faculty = Faculty_or_Institute, cur_rank = Rank_or_Degree) %>%
  left_join(deg %>% select(NACID_URL, phd_date, phd_origin, phd_faculty = Faculty_or_Institute), by = "NACID_URL") %>%
  left_join(first_su, by = "NACID_URL") %>%
  left_join(first_rank, by = "NACID_URL") %>%
  mutate(gap_days = as.numeric(first_su - phd_date),
         # strict: PhD awarded by SU (only identifiable when the awarding university is recorded)
         inbred_strict = case_when(phd_origin == "SU" ~ 1, phd_origin %in% c("abroad", "other_BG") ~ 0),
         # faculty level: PhD from the same faculty as today
         inbred_fac = case_when(phd_origin == "SU" ~ as.numeric(!is.na(phd_faculty) & !is.na(faculty) & phd_faculty == faculty),
                                phd_origin %in% c("abroad", "other_BG") ~ 0),
         # silver cord proxy: SU career began before the PhD or within one year after it
         inbred_proxy = if_else(!is.na(phd_date) & !is.na(first_su), as.numeric(gap_days <= 365), NA_real_))

saveRDS(list(ev = ev, jl = jl, deg = deg, pos = pos, su_pos = su_pos, P = P, SU = SU, DOC = DOC),
        "output/prepared.rds")
cat("People with a current SU position:", nrow(P), "\n")
print(table(P$phd_origin, useNA = "ifany"))
