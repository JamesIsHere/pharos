-- jhu_measles_county: raw Johns Hopkins county rows -> one staging row per raw row.
--
-- Input (bound by stage_landed):
--   raw_jhu_measles_county  location_name, location_id, location_type, date,
--                           outcome_type, value (text, as sent), commit_sha,
--                           commit_date, run_id, loaded_at
--
-- One row per county, report date and kind of count (outcome_type:
-- case_lab-confirmed, case_local, case_imported, case_unvaccinated,
-- case_vaccinated). value is the count added on that report date, not a
-- running total. state is the part of location_name after the comma.
--
-- obs_date: the report date.
-- vintage, available_date: the UTC date of the commit that last changed the
-- file. Defaulted at the landed level (D127): the first landing dates every
-- row, however old its report date, to that one commit; a later commit is a
-- new vintage of the whole file and the earlier one stays.

SELECT
    location_name,
    location_id,
    location_type,
    split_part(location_name, ', ', -1)                               AS state,
    CAST(date AS DATE)                                                AS report_date,
    outcome_type,
    CAST(value AS DOUBLE)                                             AS value,
    commit_sha,
    CAST(date AS DATE)                                                AS obs_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS available_date,
    CAST(CAST(commit_date AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS DATE) AS vintage,
    run_id,
    loaded_at
FROM raw_jhu_measles_county
