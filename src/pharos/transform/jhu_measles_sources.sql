-- jhu_measles_sources: raw Johns Hopkins source links -> one staging row per raw row.
--
-- Input (bound by stage_landed):
--   raw_jhu_measles_sources  State, Source_Link, commit_sha, commit_date,
--                            run_id, loaded_at
--
-- One row per state and link: the health department releases and news reports
-- the county file was compiled from. A list as of one commit: obs_date,
-- available_date and vintage are all the UTC date of the commit that last
-- changed the file.

SELECT
    State                                                             AS state,
    Source_Link                                                       AS source_link,
    commit_sha,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS obs_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS available_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS vintage,
    run_id,
    loaded_at
FROM raw_jhu_measles_sources
