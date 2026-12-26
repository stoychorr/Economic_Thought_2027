# =============================================================================
# cdse_openalex.R
# Publication records of Mannheim CDSE graduates (2018-2026) from OpenAlex
#
# STAGE 1  finds candidate OpenAlex author profiles for every graduate and
#          writes review_candidates.csv in 3_data/3_mannheim. Open it, check the
#          `keep` column (TRUE = this profile belongs to the graduate; several
#          TRUE rows per person = split profiles that get merged).
# STAGE 2  reads the reviewed file, pulls all works of the kept profiles,
#          counts top-5 and top-field journal articles, computes citations
#          and h-index on the merged works, joins first placements scraped
#          from the GESS page and writes person-level and summary tables.
#
# Run with STAGE <- 1, review the CSV, then set STAGE <- 2 and run again.
# =============================================================================

# ---- 0. Setup ---------------------------------------------------------------
pkgs <- c("httr2", "dplyr", "purrr", "tidyr", "stringr", "stringi",
          "stringdist", "readr", "tibble", "rvest")
missing_pkgs <- pkgs[!pkgs %in% rownames(installed.packages())]
if (length(missing_pkgs)) install.packages(missing_pkgs)
invisible(lapply(pkgs, library, character.only = TRUE))

STAGE         <- 2
MAILTO        <- "stoyco.rusinov@csd.eu"  # your email
# OpenAlex has required a (free) API key since Feb 2026. Get one at
# https://openalex.org/settings/api and store it once in the environment
# variable OPENALEX_API_KEY, for example with usethis::edit_r_environ().
API_KEY       <- Sys.getenv("OPENALEX_API_KEY")   # the key is never written in this file
if (API_KEY == "")
  stop("Set the environment variable OPENALEX_API_KEY first (free key at openalex.org/settings/api).")
OUT_DIR       <- "../../3_data/3_mannheim"   # run the script from its own folder
PLACEMENT_URL <- "https://www.uni-mannheim.de/gess/alumni-placements/cdse-placements/"
dir.create(OUT_DIR, showWarnings = FALSE)

`%||%` <- function(a, b) if (is.null(a)) b else a

# ---- 1. Graduates (named entries on the CDSE placement page) ---------------
# Cohort years as transcribed from the placement page; worth a quick check.
grads <- tibble::tribble(
  ~name,                         ~cohort,
  "Ursula Berresheim",           2026, "Paul Hild",                2026,
  "Michael Hilweg-Waldeck",      2026, "Marina Hoch",              2026,
  "Daniel Linnenbrink",          2026, "Jasmina Simon",            2026,
  "Matilde Cappelletti",         2025, "Thibault Cézanne",         2025,
  "Yulia Evsyukova",             2025, "Giacomo Ferraro",          2025,
  "Johannes Gessner",            2025, "Tania Guerra Rosero",      2025,
  "Felix Köhler",                2025, "Sandra Kurniawati",        2025,
  "So Jin Lee",                  2025, "Chiara Malavasi",          2025,
  "David Müller",                2025, "Yann Müller",              2025,
  "Daniel Overbeck",             2025, "Max Riegel",               2025,
  "Daniel Runge",                2025, "Felix Rusche",             2025,
  "Sabine Stillger",             2025, "Andrii Tarasenko",         2025,
  "Hannes Twieling",             2025, "Jakob von Ditfurth",       2025,
  "Giovanni Ballarin",           2024, "Lukas Diebold",            2024,
  "Jacopo Gambato",              2024, "Lukas Mahler",             2024,
  "Laura Montenbruck",           2024, "Andrés Plúas-López",       2024,
  "Jonathan Stäbler",            2024, "Lukas Hack",               2024,
  "Suzanne Bellue",              2023, "Tommaso Gasparini",        2023,
  "Carl-Christian Groh",         2023, "Oliver Pfäuti",            2023,
  "Martin Reinhard",             2023, "Marco Reuter",             2023,
  "Mark Jeffrey Spils",          2023, "Anh Thi Dam",              2023,
  "Johannes Dittrich",           2022, "Johannes Gönsch",          2022,
  "Jasper Haller",               2022, "Federico Innocenti",       2022,
  "Daniil Larionov",             2022, "Tsung-Hsien Li",           2022,
  "Alexander Matusche",          2022, "Michaela Paffenholz",      2022,
  "Timo Reinelt",                2022, "Linnéa Rohde",             2022,
  "Karl Schulz",                 2022, "Sebastian Seitz",          2022,
  "Jan Sun",                     2022,
  "Andrey Alexandrov",           2021, "Majed Dodin",              2021,
  "Moritz Drechsel-Grau",        2021, "Raphael Epperson",         2021,
  "Felix Holub",                 2021, "Claudia Noack",            2021,
  "Tomasz Olma",                 2021, "Matthias Stelter",         2021,
  "Johannes Wacks",              2021, "Nils Wehrhöfer",           2021,
  "Alessandra Allocca",          2020, "Robert Aue",               2020,
  "Sebastian Camarero Garcia",   2020, "Niklas Garnadt",           2020,
  "Fabian Greimel",              2020, "Simona Helmsmüller",       2020,
  "Yasemin Özdemir",             2020, "Alexander Rohlf",          2020,
  "Yihan Yan",                   2020,
  "Hanno Foerster",              2019, "Xin Gao",                  2019,
  "Lukas Henkel",                2019, "Ruben Hipp",               2019,
  "Vahe Krrikyan",               2019, "Justin Leduc",             2019,
  "Tim Obermeier",               2019,
  "Albrecht Bohne",              2018, "Francesco Paolo Conteduca", 2018,
  "Tobias Etzel",                2018, "Ekaterina Kazakova",       2018,
  "Daria Khromenkova",           2018, "Niccolò Lomys",            2018,
  "Mario Meier",                 2018, "Sebastian Merkel",         2018,
  "Laura Pohlan",                2018, "Marcel Preuß",             2018,
  "Chia-Yu Tsai",                2018, "Xiaodi Wang",              2018
)

# ---- 2. Journal lists -------------------------------------------------------
TOP5 <- c("american economic review", "econometrica",
          "quarterly journal of economics", "journal of political economy",
          "review of economic studies")
# print and electronic ISSNs of the top 5, as a backup to name matching
TOP5_ISSN_RX <- "0002-8282|1944-7981|0012-9682|1468-0262|0033-5533|1531-4650|0022-3808|1537-534X|0034-6527|1467-937X"

TOP_FIELD <- c(
  "review of economics and statistics", "economic journal",
  "journal of the european economic association",
  "american economic journal applied economics",
  "american economic journal economic policy",
  "american economic journal macroeconomics",
  "american economic journal microeconomics",
  "american economic review insights",
  "journal of political economy microeconomics",
  "journal of political economy macroeconomics",
  "journal of monetary economics", "journal of public economics",
  "journal of labor economics", "rand journal of economics",
  "quantitative economics", "theoretical economics",
  "journal of econometrics", "journal of economic theory",
  "journal of finance", "journal of financial economics",
  "review of financial studies", "journal of development economics",
  "journal of human resources", "journal of urban economics",
  "journal of international economics", "management science")

# working-paper series and repositories that OpenAlex sometimes types as journals
NONJOURNAL_RX <- regex(paste(
  "ssrn|repec|national bureau|nber|cesifo|iza discussion|cepr|arxiv",
  "research square|econstor|working paper|discussion paper|dataverse|icpsr",
  "madoc|repository|zenodo|randomized controlled|hal|data center", sep = "|"),
  ignore_case = TRUE)

ECON_FIELDS <- c("Economics, Econometrics and Finance",
                 "Decision Sciences",
                 "Business, Management and Accounting")
MANNHEIM_RX <- regex("mannheim|\\bzew\\b|european economic research",
                     ignore_case = TRUE)

# ---- 3. Helpers -------------------------------------------------------------
norm_name <- function(x) {
  x |> stri_trans_general("Latin-ASCII") |> tolower() |>
    str_replace_all("[^a-z ]", " ") |> str_squish()
}
norm_journal <- function(x) {
  x |> stri_trans_general("Latin-ASCII") |> tolower() |>
    str_replace_all("&", " and ") |> str_replace_all("[^a-z0-9 ]", " ") |>
    str_squish() |> str_remove("^the ")
}
h_index <- function(cites) {
  cites <- sort(cites[!is.na(cites)], decreasing = TRUE)
  sum(cites >= seq_along(cites))
}

oa_get <- function(path, ...) {
  request("https://api.openalex.org") |>
    req_url_path_append(path) |>
    req_url_query(..., api_key = API_KEY, mailto = MAILTO) |>
    req_user_agent(paste0("cdse-openalex-script (mailto:", MAILTO, ")")) |>
    req_throttle(rate = 5) |>
    req_retry(max_tries = 6,
              # a 429 with a long Retry-After means the daily budget is gone:
              # fail at once instead of sleeping until midnight UTC
              is_transient = \(r) {
                s <- resp_status(r)
                if (s == 429) {
                  ra <- suppressWarnings(as.numeric(resp_header(r, "Retry-After") %||% "0"))
                  return(is.na(ra) || ra <= 120)
                }
                s %in% c(500, 502, 503, 504)
              },
              backoff = \(i) min(60, 2^i)) |>
    req_perform() |>
    resp_body_json(simplifyVector = FALSE)
}

AUTHOR_SELECT <- paste("id", "display_name", "display_name_alternatives",
                       "works_count", "cited_by_count", "summary_stats",
                       "affiliations", "last_known_institutions", "topics",
                       sep = ",")

parse_author <- function(a, grad) {
  aff  <- map_chr(a$affiliations %||% list(),
                  \(x) x$institution$display_name %||% NA_character_)
  lki  <- map_chr(a$last_known_institutions %||% list(),
                  \(x) x$display_name %||% NA_character_)
  tp   <- a$topics %||% list()
  fld  <- map_chr(tp, \(t) t$field$display_name %||% NA_character_)
  cnt  <- map_dbl(tp, \(t) as.numeric(t$count %||% 0))
  econ <- if (sum(cnt) > 0) sum(cnt[fld %in% ECON_FIELDS]) / sum(cnt) else NA_real_
  alts <- unlist(a$display_name_alternatives %||% list())
  sims <- stringsim(norm_name(grad), norm_name(c(a$display_name, alts)),
                    method = "jw")
  tibble(grad_name     = grad,
         id            = str_remove(a$id, "https://openalex.org/"),
         display_name  = a$display_name %||% NA_character_,
         name_sim      = round(max(sims, na.rm = TRUE), 3),
         works         = as.integer(a$works_count %||% NA),
         cites         = as.integer(a$cited_by_count %||% NA),
         h_index_oa    = as.integer(a$summary_stats$h_index %||% NA),
         econ_share    = round(econ, 2),
         mannheim_link = any(str_detect(c(aff, lki), MANNHEIM_RX), na.rm = TRUE),
         last_inst     = paste(na.omit(lki), collapse = "; "),
         affiliations  = paste(head(na.omit(aff), 8), collapse = "; "))
}

find_candidates <- function(grad) {
  res <- oa_get("authors", search = grad, per_page = 25,
                select = AUTHOR_SELECT)$results
  if (!length(res)) {
    res <- oa_get("authors", search = stri_trans_general(grad, "Latin-ASCII"),
                  per_page = 25, select = AUTHOR_SELECT)$results
  }
  if (!length(res)) return(tibble(grad_name = grad))
  map_dfr(res, parse_author, grad = grad)
}

fetch_works <- function(ids) {
  out <- list(); cursor <- "*"
  repeat {
    r <- oa_get("works",
                filter   = paste0("author.id:", paste(ids, collapse = "|")),
                per_page = 200, cursor = cursor,
                select   = "id,doi,title,publication_year,type,cited_by_count,primary_location")
    out    <- c(out, r$results)
    cursor <- r$meta$next_cursor
    if (is.null(cursor) || !length(r$results)) break
  }
  map_dfr(out, \(w) {
    src <- w$primary_location$source
    tibble(work_id     = str_remove(w$id, "https://openalex.org/"),
           doi         = w$doi %||% NA_character_,
           title       = w$title %||% NA_character_,
           year        = as.integer(w$publication_year %||% NA),
           type        = w$type %||% NA_character_,
           cites       = as.integer(w$cited_by_count %||% 0),
           source      = src$display_name %||% NA_character_,
           source_type = src$type %||% NA_character_,
           issn        = paste(unlist(src$issn %||% list()), collapse = ";"))
  })
}

tier_of <- function(source, issn) {
  j <- norm_journal(source)
  case_when(j %in% TOP5 | str_detect(coalesce(issn, ""), TOP5_ISSN_RX) ~ "top5",
            j %in% TOP_FIELD ~ "top_field",
            TRUE ~ "other")
}

summarise_person <- function(w) {
  empty <- tibble(n_items = 0L, journal_articles = 0L, top5 = 0L,
                  top_field = 0L, top5_journals = "", top_field_journals = "",
                  citations = 0L, h_index = 0L, first_pub_year = NA_integer_)
  if (is.null(w) || !nrow(w)) return(empty)
  w <- w |>
    distinct(work_id, .keep_all = TRUE) |>
    mutate(tier    = tier_of(source, issn),
           journal = source_type %in% "journal" &
                     type %in% c("article", "review") &
                     !str_detect(coalesce(source, ""), NONJOURNAL_RX),
           tkey    = str_sub(norm_journal(coalesce(title, "")), 1, 80))
  pubs <- w |>
    filter(journal) |>
    arrange(factor(tier, c("top5", "top_field", "other"))) |>
    distinct(tkey, .keep_all = TRUE)
  tibble(n_items            = nrow(w),
         journal_articles   = nrow(pubs),
         top5               = sum(pubs$tier == "top5"),
         top_field          = sum(pubs$tier == "top_field"),
         top5_journals      = paste(pubs$source[pubs$tier == "top5"], collapse = "; "),
         top_field_journals = paste(pubs$source[pubs$tier == "top_field"], collapse = "; "),
         citations          = sum(w$cites, na.rm = TRUE),
         h_index            = h_index(w$cites),
         first_pub_year     = if (nrow(pubs)) min(pubs$year, na.rm = TRUE) else NA_integer_)
}

get_placements <- function(url = PLACEMENT_URL) {
  page <- request(url) |>
    req_user_agent("Mozilla/5.0 (Windows NT 10.0; Win64; x64)") |>
    req_perform() |>
    resp_body_string() |>
    read_html()
  tabs <- html_elements(page, "table")
  out <- map_dfr(tabs, \(tab) {
    t <- as.data.frame(html_table(tab, header = FALSE))
    if (ncol(t) < 2) return(NULL)
    hdr <- which(str_detect(t[[1]], regex("^\\s*name\\s*$", ignore_case = TRUE)))
    if (length(hdr)) t <- t[-seq_len(hdr[1]), , drop = FALSE]
    tibble(name = str_squish(t[[1]]), first_placement = str_squish(t[[2]]))
  }) |>
    mutate(key = norm_name(name)) |>
    filter(key != "", !str_detect(key, "further placement")) |>
    distinct(key, .keep_all = TRUE)
  message("Placements scraped: ", nrow(out))
  out
}

categorise <- function(p) {
  p0 <- coalesce(p, "")
  case_when(
    p0 == "" ~ NA_character_,
    str_detect(p0, regex(paste(
      "central bank|bundesbank|banque de france|bank of (italy|england|canada|spain|finland|japan|korea|portugal)",
      "norges bank|riksbank|european central|\\becb\\b|\\bimf\\b|international monetary|oecd",
      "world bank|council of economic experts|ministry|chancellery|commission|\\bamla\\b",
      "\\bbis\\b|federal reserve|parliament|government", sep = "|"),
      ignore_case = TRUE)) ~ "Central bank / public",
    str_detect(p0, regex(paste(
      "\\bzew\\b|\\biza\\b|\\bdiw\\b|\\bifo\\b|\\biab\\b|\\brwi\\b|max planck|\\bifs\\b",
      "mercator|leibniz|\\biwh\\b|\\bwzb\\b|kiel institute", sep = "|"),
      ignore_case = TRUE)) ~ "Research institute",
    str_detect(p0, regex(paste(
      "universit|college|school of|professor|postdoc|post-doc|lecturer|\\beth\\b",
      "crest|ensae|sciences po|\\btse\\b|toulouse|bocconi|\\blse\\b|\\bucl\\b",
      "cunef|\\bdice\\b|tinbergen", sep = "|"),
      ignore_case = TRUE)) ~ "Academia",
    str_detect(p0, regex("bank|capital|asset|investment|insurance|ratings|finance|credit",
                         ignore_case = TRUE)) ~ "Private finance",
    TRUE ~ "Other private / consulting")
}

# ---- 4. Stage 1  candidate profiles ------------------------------------------
if (STAGE == 1) {
  cands <- map_dfr(grads$name, \(g) {
    message("Searching ", g)
    tryCatch(find_candidates(g), error = \(e) {
      if (inherits(e, "httr2_http_429"))
        stop("OpenAlex daily budget exhausted (429). Check the API key or wait until midnight UTC.")
      warning(g, ": ", conditionMessage(e)); tibble(grad_name = g)
    })
  })

  review <- cands |> filter(is.na(id) | name_sim >= 0.88)
  review <- bind_rows(review,
                      tibble(grad_name = setdiff(grads$name, review$grad_name))) |>
    mutate(score = 0.5 * name_sim + 0.3 * coalesce(econ_share, 0) +
                   0.2 * coalesce(mannheim_link, FALSE),
           keep  = !is.na(id) & name_sim >= 0.92 &
                   (coalesce(econ_share, 0) >= 0.3 | coalesce(mannheim_link, FALSE))) |>
    group_by(grad_name) |>
    mutate(flag = case_when(all(is.na(id))   ~ "no profile found",
                            sum(keep) == 0   ~ "no confident match, check manually",
                            sum(keep) > 1    ~ "several kept, split profile or namesake?",
                            TRUE             ~ "")) |>
    ungroup() |>
    left_join(grads, by = c("grad_name" = "name")) |>
    arrange(cohort, grad_name, desc(score)) |>
    relocate(cohort, grad_name, keep, flag)

  write_csv(review, file.path(OUT_DIR, "review_candidates.csv"), na = "")
  message("\nWrote ", file.path(OUT_DIR, "review_candidates.csv"),
          "\nGraduates needing a look: ",
          n_distinct(review$grad_name[review$flag != ""]), " of ", nrow(grads),
          "\nEdit the keep column, save, then set STAGE <- 2 and rerun.")
}

# ---- 5. Stage 2  works, journal counts, placements -----------------------------
if (STAGE == 2) {
  review <- read_csv(file.path(OUT_DIR, "review_candidates.csv"),
                     show_col_types = FALSE) |>
    mutate(keep = as.logical(keep))
  merged_names <- unique(review$grad_name[str_detect(coalesce(review$flag, ""), "^MERGED")])

  kept <- review |>
    filter(keep %in% TRUE, !is.na(id)) |>
    group_by(grad_name) |>
    summarise(openalex_ids = list(unique(id)), .groups = "drop")

  works <- kept |>
    mutate(works = map2(openalex_ids, grad_name, \(ids, g) {
      message("Works for ", g)
      tryCatch(fetch_works(ids), error = \(e) {
        if (inherits(e, "httr2_http_429"))
          stop("OpenAlex daily budget exhausted (429). Check the API key or wait until midnight UTC.")
        warning(g, ": ", conditionMessage(e)); NULL
      })
    }))

  # all matched works, for checking individual classifications
  works |>
    select(grad_name, works) |>
    unnest(works) |>
    mutate(tier = tier_of(source, issn)) |>
    write_csv(file.path(OUT_DIR, "works_all.csv"), na = "")

  person <- works |>
    mutate(stats = map(works, summarise_person),
           openalex_ids = map_chr(openalex_ids, paste, collapse = "|")) |>
    select(grad_name, openalex_ids, stats) |>
    unnest(stats)

  placements <- tryCatch(get_placements(), error = \(e) {
    warning("Placement scrape failed: ", conditionMessage(e))
    tibble(key = character(), first_placement = character())
  })

  person <- grads |>
    mutate(key = norm_name(name)) |>
    left_join(select(placements, key, first_placement), by = "key") |>
    left_join(person, by = c("name" = "grad_name")) |>
    mutate(matched  = !is.na(openalex_ids),
           category = categorise(first_placement),
           years_since_phd = 2026 - cohort) |>
    # profiles flagged MERGED in the review file mix in a namesake: journal
    # counts are checked by hand, but citations and h-index are not usable
    mutate(merged_profile = name %in% merged_names,
           citations = if_else(merged_profile, NA_integer_, as.integer(citations)),
           h_index   = if_else(merged_profile, NA_integer_, as.integer(h_index))) |>
    select(-key) |>
    arrange(cohort, name)

  write_csv(person, file.path(OUT_DIR, "graduates_publications.csv"), na = "")

  summarise_group <- function(d) {
    d |> summarise(
      graduates          = n(),
      matched            = sum(matched),
      share_any_top5     = round(mean(top5 > 0, na.rm = TRUE), 3),
      share_any_top_tier = round(mean((top5 + top_field) > 0, na.rm = TRUE), 3),
      mean_top5          = round(mean(top5, na.rm = TRUE), 2),
      mean_top_field     = round(mean(top_field, na.rm = TRUE), 2),
      median_articles    = median(journal_articles, na.rm = TRUE),
      median_citations   = median(citations, na.rm = TRUE),
      median_h           = median(h_index, na.rm = TRUE),
      .groups = "drop")
  }

  by_category <- person |> group_by(category) |> summarise_group()
  by_period <- person |>
    mutate(period = cut(cohort, c(2017, 2020, 2023, 2026),
                        labels = c("2018-2020", "2021-2023", "2024-2026"))) |>
    group_by(period) |> summarise_group()
  overall <- person |> summarise_group()

  write_csv(by_category, file.path(OUT_DIR, "summary_by_category.csv"), na = "")
  write_csv(by_period,   file.path(OUT_DIR, "summary_by_period.csv"),   na = "")

  print(overall); print(by_category); print(by_period)
  message("\nFiles in ", normalizePath(OUT_DIR))
}
