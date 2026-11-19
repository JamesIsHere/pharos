-- cdc_nndss_measles: raw CDC weekly measles rows -> one staging row per raw row.
--
-- Input (bound by stage_landed):
--   raw_cdc_nndss_measles  dataset, row_id, row_created_at, row_updated_at,
--                          states, year, week, label, m1 .. m4 and their flags
--                          (all text, as sent), run_id, loaded_at
--
-- One row per reporting area, MMWR year, MMWR week and label ('Measles,
-- Imported' or 'Measles, Indigenous'). m1 to m4 are named by what CDC's column
-- list calls them; counts are cast to numbers, flags are kept as sent.
-- cum_ytd is cumulative for the year, so a week's new cases are the change
-- from the week before; nothing is differenced here.
--
-- area: the reporting area in capitals with 'U.S.' written 'US' (CDC writes
-- both). Reporting areas include regions and totals, and New York City apart
-- from New York.
-- obs_date: the Saturday that ends the MMWR week (week 1 is the week, Sunday
-- to Saturday, that holds January 4).
-- vintage, available_date: the UTC date CDC last updated the row. Measured
-- 2026-11-18 on the 2022-on dataset: a week's rows are posted 4 days after the
-- week ends at the earliest, 5 at the median, and some far later (2025 week
-- 39: 52 days; 2023 week 12: 2026-02-26). Defaulted at the landed level
-- (D127): a row CDC rewrites is a new vintage and the earlier one stays.

SELECT
    dataset,
    row_id,
    states                                               AS reporting_area,
    replace(upper(states), 'U.S. ', 'US ')               AS area,
    CAST(year AS INTEGER)                                AS year,
    CAST(week AS INTEGER)                                AS week,
    label,
    CAST(m1 AS DOUBLE)                                   AS current_week,
    m1_flag                                              AS current_week_flag,
    CAST(m2 AS DOUBLE)                                   AS previous_52_weeks_max,
    m2_flag                                              AS previous_52_weeks_max_flag,
    CAST(m3 AS DOUBLE)                                   AS cum_ytd,
    m3_flag                                              AS cum_ytd_flag,
    CAST(m4 AS DOUBLE)                                   AS cum_ytd_previous_year,
    m4_flag                                              AS cum_ytd_previous_year_flag,
    CAST(row_created_at AS TIMESTAMPTZ)                  AS row_created_at,
    CAST(row_updated_at AS TIMESTAMPTZ)                  AS row_updated_at,
    make_date(CAST(year AS INTEGER), 1, 4)
        - CAST(isodow(make_date(CAST(year AS INTEGER), 1, 4)) % 7 AS INTEGER)
        + 7 * (CAST(week AS INTEGER) - 1) + 6            AS obs_date,
    CAST(CAST(row_updated_at AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS available_date,
    CAST(CAST(row_updated_at AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS vintage,
    run_id,
    loaded_at
FROM raw_cdc_nndss_measles
