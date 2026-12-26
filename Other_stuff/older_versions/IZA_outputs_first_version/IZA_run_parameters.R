list(data_dir = ".", members_file = "IZA_members.xlsx", members_sheet = "Members", 
    country_key = "work_iso3", output_dir = "IZA_outputs", cache_dir = "wb_cache", 
    baseline_year = 2021L, adjustment = "BH", min_observed_members = 1L, 
    wb_api = "https://api.worldbank.org/v2", wb_start_year = 2000L, 
    wb_end_year = 2025L, refresh_wb = FALSE, download_extra_indicators = TRUE, 
    run_sensitivities = FALSE, sample_n = 300L, sample_seed = 20261024L, 
    min_stratum_size = 5L, include_unresolved = TRUE)
