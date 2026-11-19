-- jhu_measles_onset_weekly: raw Johns Hopkins six-state weekly rows -> one staging row per raw row.
--
-- Input (bound by stage_landed):
--   raw_jhu_measles_onset_weekly  week_start, week_end, PA_cases, SC_cases,
--                                 TX_cases, UT_cases, WI_cases, OH_cases (text,
--                                 as sent), commit_sha, commit_date, run_id,
--                                 loaded_at
--
-- One row per week (Sunday to Saturday); each state's column is its cases by
-- week of rash onset. The six states are the file's columns, kept as columns.
--
-- obs_date: the week's last day.
-- vintage, available_date: the UTC date of the commit that last changed the
-- file (defaulted at the landed level, D127, as in jhu_measles_county).

SELECT
    CAST(week_start AS DATE)                                          AS week_start,
    CAST(week_end AS DATE)                                            AS week_end,
    CAST(PA_cases AS DOUBLE)                                          AS pa_cases,
    CAST(SC_cases AS DOUBLE)                                          AS sc_cases,
    CAST(TX_cases AS DOUBLE)                                          AS tx_cases,
    CAST(UT_cases AS DOUBLE)                                          AS ut_cases,
    CAST(WI_cases AS DOUBLE)                                          AS wi_cases,
    CAST(OH_cases AS DOUBLE)                                          AS oh_cases,
    commit_sha,
    CAST(week_end AS DATE)                                            AS obs_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS available_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS vintage,
    run_id,
    loaded_at
FROM raw_jhu_measles_onset_weekly
