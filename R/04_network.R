# 04_network.R
# Sections 5.3 and 5.4, Figure 6. Advisors on later juries, repeat evaluators, reciprocity,
# three-person rings and hierarchical triads, each compared with a permutation benchmark.
# People are matched by Person_ID from the corrected jury table, and academics of SU are
# recognised by Staff_NACID_URL, the link to their own NACID profile.
# A robustness run treats every provisional match (tiers C1 to C5) as a separate person.

library(dplyr)
d <- readRDS("output/prepared.rds")
ev <- d$ev; jl <- d$jl; SU <- d$SU
N_PERM <- as.numeric(Sys.getenv("N_PERM", "200"))
N_PERM_ROBUST <- as.numeric(Sys.getenv("N_PERM_ROBUST", "100"))

ev <- ev %>% mutate(eid = paste0(NACID_URL, "#", Event_Order))
jl <- jl %>% mutate(eid = paste0(NACID_URL, "#", Event_Order))

run_network <- function(accepted_tiers, n_perm, seed = 2026) {
  set.seed(seed)
  # a mention whose match tier is not accepted becomes a person of its own
  jl2 <- jl %>% mutate(pid = if_else(Match_Tier %in% accepted_tiers, Person_ID, paste0("row", row_number())),
                       staff_url = if_else(Match_Tier %in% accepted_tiers, Staff_NACID_URL, NA_character_))
  staff_of <- setNames(jl2$staff_url, jl2$pid)          # Person_ID -> own SU profile (NA if not SU staff)

  # advisors of each person (doctoral degrees only, scientific consultants excluded)
  adv <- jl2 %>% filter(Role == "Advisor", !Is_Consultant, Rank_or_Degree %in% d$DOC) %>% distinct(url = NACID_URL, a = pid)

  # evaluator slots: everyone on a jury except the advisor; a chair listed again as member counts once
  J <- jl2 %>% filter(Role != "Advisor") %>% select(eid, pid) %>%
    inner_join(ev %>% select(eid, url = NACID_URL, date, Field, Section, Rank_or_Degree, Institution), by = "eid") %>%
    filter(!is.na(date)) %>%
    mutate(per = cut(as.numeric(format(date, "%Y")), c(1900, 2009, 2017, 2100), labels = c("pre2010", "2010_17", "2018p")),
           stratum = paste(coalesce(Field, "?"), per, sep = "|")) %>%
    distinct(eid, pid, .keep_all = TRUE)

  juries <- J %>% group_by(eid) %>%
    summarise(url = first(url), date = first(date), sec = first(Section), rank = first(Rank_or_Degree), inst = first(Institution)) %>%
    arrange(date, eid) %>% mutate(order = row_number())
  app <- juries %>% filter(sec != "Degree", rank %in% c("Главен асистент", "Доцент", "Професор"), inst == SU, url %in% adv$url)
  eligible <- unique(adv$url[!is.na(staff_of[adv$a])])       # the advisor is himself an SU academic

  stats <- function(p) {
    S <- data.frame(eid = J$eid, url = J$url, p = p, s = unname(staff_of[p]))
    # advisor on a later appointment jury
    h <- S %>% inner_join(app %>% select(eid), by = "eid") %>% inner_join(adv, by = c("url", "p" = "a")) %>% pull(eid)
    a <- app %>% filter(url %in% eligible) %>% mutate(hit = eid %in% h)
    br <- tapply(a$hit, a$rank, mean)
    # repeat evaluator: the same person on an earlier jury of the same candidate
    Si <- S %>% distinct(eid, url, p) %>% inner_join(juries %>% select(eid, order), by = "eid")
    rp <- Si %>% filter(eid %in% app$eid) %>%
      inner_join(Si, by = c("url", "p"), suffix = c("", ".before"), relationship = "many-to-many") %>%
      filter(order.before < order) %>% pull(eid)
    # network among SU academics, evaluator -> candidate
    E <- S %>% filter(!is.na(s), s != url) %>% distinct(from = s, to = url)
    ar <- paste(E$from, E$to)
    tw <- inner_join(E, E, by = c("to" = "from"), suffix = c("", "2"), relationship = "many-to-many") %>% filter(to2 != from)
    c(adv_all = mean(app$eid %in% h), adv_ca = br[["Главен асистент"]], adv_doc = br[["Доцент"]], adv_prof = br[["Професор"]],
      adv_person = mean((a %>% group_by(url) %>% summarise(h = any(hit)))$h),
      repeat_share = mean(app$eid %in% rp), edges = nrow(E),
      recip = sum(paste(E$to, E$from) %in% ar) / 2,
      cycles3 = sum(paste(tw$to2, tw$from) %in% ar) / 3,
      trans = sum(paste(tw$from, tw$to2) %in% ar))
  }

  # permutation within field x period strata, keeping jury sizes and evaluator activity
  groups <- split(seq_len(nrow(J)), J$stratum)
  permute <- function() {
    p <- J$pid
    for (idx in groups) {
      p[idx] <- p[idx][sample.int(length(idx))]
      for (round in 1:20) {
        key <- paste(J$eid[idx], p[idx])
        self <- !is.na(staff_of[p[idx]]) & staff_of[p[idx]] == J$url[idx]
        bad <- idx[self | duplicated(key) | duplicated(key, fromLast = TRUE)]
        if (length(bad) == 0) break
        for (b in bad) {                         # swap each conflicting slot with a random slot of the stratum
          s <- idx[sample.int(length(idx), 1)]
          tmp <- p[b]; p[b] <- p[s]; p[s] <- tmp
        }
      }
    }
    p
  }

  obs <- stats(J$pid)
  B <- t(replicate(n_perm, stats(permute())))
  res <- data.frame(statistic = names(obs), observed = obs, benchmark_mean = colMeans(B),
                    p2.5 = apply(B, 2, quantile, 0.025), p97.5 = apply(B, 2, quantile, 0.975),
                    share_perm_as_extreme = sapply(names(obs), function(s)
                      if (s == "cycles3") mean(B[, s] <= obs[s]) else mean(B[, s] >= obs[s])))
  res$ratio <- res$observed / res$benchmark_mean
  sizes <- c(juries = nrow(juries), slots = nrow(J), strata = length(groups), app_juries = nrow(app),
             elig_ca = sum(app$url %in% eligible & app$rank == "Главен асистент"),
             elig_doc = sum(app$url %in% eligible & app$rank == "Доцент"),
             elig_prof = sum(app$url %in% eligible & app$rank == "Професор"),
             elig_people = length(intersect(eligible, app$url)))
  list(obs = obs, B = B, res = res, sizes = sizes)
}

ALL <- c("A1", "A2", "B1", "B2", "B3", "C1", "C2", "C3", "C4", "C5", "D1", "D2", "D3", "D4", "D5")
main <- run_network(ALL, N_PERM)
robust <- run_network(setdiff(ALL, c("C1", "C2", "C3", "C4", "C5")), N_PERM_ROBUST)

write.csv(main$res, "output/tables/network_benchmark.csv", row.names = FALSE)
write.csv(robust$res, "output/tables/network_benchmark_without_provisional.csv", row.names = FALSE)
saveRDS(list(obs = main$obs, B = main$B, robust = robust$res), "output/network.rds")

cat("Main analysis, all matches\n"); print(main$sizes)
print(data.frame(main$res[1], round(main$res[-1], 3)), row.names = FALSE)
cat("\nRobustness, provisional matches (tiers C1 to C5) treated as separate people\n"); print(robust$sizes)
print(data.frame(robust$res[1], round(robust$res[-1], 3)), row.names = FALSE)
