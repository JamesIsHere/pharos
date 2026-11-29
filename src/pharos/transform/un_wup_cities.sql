-- un_wup_cities: raw UN World Urbanization Prospects city rows -> one staging row per raw row (D179).
--
-- Input (bound by stage_landed):
--   raw_un_wup_cities  the file's 34 columns as sent (LocID ... percBU_km2_rate), revision, last_modified,
--                      run_id, loaded_at
--
-- Columns are renamed to snake_case; values are untouched. Population is in thousands, as the UN sends;
-- areas in km2; built-up area per person in m2; perc_* are the city's share of its country (%); *_rate
-- columns are yearly rates of change (%). The *_1jan columns are the same measures on 1 January.
-- pop_plausibility is the UN's grade of each city-year figure (High, Moderate, Low).
--
-- obs_date: July 1 of the year. The file dates the main figures mid-year (TimeMid = Year + 0.5);
-- stage_landed stops the group on a row that is not.
-- vintage: the UTC date of the file's HTTP Last-Modified (WUP2025: 2025-12-01). The UN re-posts a
-- revision's file when it corrects it, and that is a new vintage. Defaulted at the landed level (D127).
-- available_date: the same date. Years after the revision's year are projections, so obs_date runs past
-- available_date there; no column in the file marks them.

SELECT
    LocID                                            AS loc_id,
    Location                                         AS location,
    Notes                                            AS notes,
    ISO3_Code                                        AS iso3_code,
    ISO2_Code                                        AS iso2_code,
    City_Code                                        AS city_code,
    City_Name                                        AS city_name,
    Capital                                          AS capital,
    "Year"                                           AS year,
    PWCent_Latitude                                  AS pwcent_latitude,
    PWCent_Longitude                                 AS pwcent_longitude,
    Pop_plausibility                                 AS pop_plausibility,
    Pop_1Jan                                         AS pop_1jan,
    AREA_km2_1Jan                                    AS area_km2_1jan,
    BU_km2_1Jan                                      AS bu_km2_1jan,
    BU_m2_per_capita_1Jan                            AS bu_m2_per_capita_1jan,
    percPop_1Jan                                     AS perc_pop_1jan,
    percAREA_km2_1Jan                                AS perc_area_km2_1jan,
    percBU_km2_1Jan                                  AS perc_bu_km2_1jan,
    TimeMid                                          AS time_mid,
    Pop                                              AS pop,
    AREA_km2                                         AS area_km2,
    Pop_density                                      AS pop_density,
    BU_km2                                           AS bu_km2,
    BU_m2_per_capita                                 AS bu_m2_per_capita,
    percPop                                          AS perc_pop,
    percAREA_km2                                     AS perc_area_km2,
    percBU_km2                                       AS perc_bu_km2,
    Pop_rate                                         AS pop_rate,
    AREA_km2_rate                                    AS area_km2_rate,
    BU_km2_rate                                      AS bu_km2_rate,
    percPop_rate                                     AS perc_pop_rate,
    percAREA_km2_rate                                AS perc_area_km2_rate,
    percBU_km2_rate                                  AS perc_bu_km2_rate,
    revision,
    make_date(CAST("Year" AS INTEGER), 7, 1)         AS obs_date,
    CAST(last_modified AT TIME ZONE 'UTC' AS DATE)   AS available_date,
    CAST(last_modified AT TIME ZONE 'UTC' AS DATE)   AS vintage,
    run_id,
    loaded_at
FROM raw_un_wup_cities
