# 03_reform.R
# Section 5.2, effect of the 2010 reform on the timing of the first appointment.
# Sample: people whose first recorded SU position is an entry rank (assistant or chief assistant),
# because positions before 2010 are incompletely recorded in the register.

library(dplyr)
library(sandwich)
library(lmtest)
library(survival)

d <- readRDS("output/prepared.rds")

R <- d$P %>%
  filter(!is.na(phd_date), !is.na(faculty), first_rank %in% c("Асистент", "Главен асистент")) %>%
  mutate(delay = as.numeric(first_su - phd_date) / 365.25) %>%
  group_by(faculty) %>% filter(n() >= 20) %>% ungroup()
cat("Entry rank sample:", nrow(R), "\n")

# equal observation windows: PhD cohorts 2000 to 2019, hired at most five years after the PhD
W <- R %>%
  filter(as.numeric(format(phd_date, "%Y")) >= 2000, as.numeric(format(phd_date, "%Y")) <= 2019, delay <= 5) %>%
  mutate(post = as.numeric(format(phd_date, "%Y")) >= 2010,
         before = as.numeric(delay < 0),
         within1 = as.numeric(delay >= 0 & delay <= 1))
cat("Equal window sample:", nrow(W), "\n")
print(as.data.frame(W %>% group_by(post) %>%
  summarise(n = n(), before = round(100 * mean(before), 1), within1 = round(100 * mean(within1), 1), median_delay = round(median(delay), 2))))

for (y in c("before", "within1", "delay")) {
  m <- lm(as.formula(paste(y, "~ post + factor(faculty)")), data = W)
  ct <- coeftest(m, vcov = vcovCL(m, cluster = ~faculty, type = "HC1"))
  cat(sprintf("%-8s post2010 = %7.3f (SE %.3f, p = %.4f), N = %d\n", y, ct["postTRUE", 1], ct["postTRUE", 2], ct["postTRUE", 4], nobs(m)))
}

# Cox model among those hired after the PhD, stratified by faculty
Q <- W %>% filter(delay >= 0) %>% mutate(time = delay + 1 / 365)
cx <- coxph(Surv(time, rep(1, nrow(Q))) ~ post + strata(faculty), data = Q)
s <- summary(cx)
cat(sprintf("Cox hazard ratio post2010 = %.2f (95%% CI %.2f to %.2f), N = %d\n",
            s$conf.int[1, 1], s$conf.int[1, 3], s$conf.int[1, 4], nrow(Q)))
