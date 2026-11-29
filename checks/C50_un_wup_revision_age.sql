-- id: C50
-- severity: warn
-- gate: no
-- group: wup
-- description: the newest UN World Urbanization Prospects revision served is 8 or more calendar years older than the clock's year (D179)
-- ack_key: revision
--
-- Revisions have come 4 to 7 years apart (2014, 2018, 2025), so 8 years means one is likely missed
-- (defaulted at the landed level, D127). The revision's year is read from its name (WUP2025).
-- Reads the served wup_cities table at view time. A monitor: never blocks (D17). Clear it by naming
-- the new revision in config/sources.yaml (un.wup_revision) and running `pharos wup`.

SELECT max(w.revision) AS revision, year(any_value(c.now)) AS this_year
FROM clock AS c
LEFT JOIN wup_cities AS w ON true
HAVING max(w.revision) IS NULL
    OR year(any_value(c.now)) - CAST(substr(max(w.revision), 4) AS INTEGER) >= 8
