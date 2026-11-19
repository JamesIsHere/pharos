-- id: C49
-- severity: warn
-- gate: no
-- group: measles
-- description: the newest CDC week in the served measles table ended more than 21 days before the clock's date
-- ack_key: newest_week_end
--
-- CDC posts a week's table on the Wednesday or Thursday after the week ends:
-- 4 days after at the earliest and 5 at the median over 254 weeks, 2022 to
-- 2026-11-18. So the newest week served is 4 to 11 days old when nothing is
-- missed, and up to 18 across a skipped holiday week. 21 days is two postings
-- missed (defaulted at the landed level, D127). Reads the served nndss_measles
-- table at view time. A monitor: never blocks (D17). Clear it by running
-- `pharos measles`; if it stays, CDC has not posted (2025 weeks 39 and 40
-- came 52 and 58 days late).

SELECT max(m.obs_date) AS newest_week_end, CAST(any_value(c.now) AS DATE) AS today
FROM clock AS c
LEFT JOIN nndss_measles AS m ON true
HAVING max(m.obs_date) IS NULL
    OR CAST(any_value(c.now) AS DATE) > max(m.obs_date) + INTERVAL 21 DAY
