"""UN World Urbanization Prospects: the cities table (D179).

One file from the UN Population Division, <revision>-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz:
one row per city and year, 1975 to 2050 (projected after the revision's year). A city is a cluster of
1 km grid cells of at least 1,500 people per km2 holding at least 50,000 people (the Degree of
Urbanisation). Measured 2026-11-29 on WUP2025: 779,718 rows, 16,828 cities in 194 countries, 34 columns,
(City_Code, Year) unique; population in thousands. A run writes raw/un/wup_cities/<run_id>.parquet with
the file's 34 columns as sent, plus revision and last_modified (the file's HTTP Last-Modified).

Rules applied here, as in loaders/un.py:
- The revision is named in config/sources.yaml (un.wup_revision). Revisions come every few years
  (2014, 2018, 2025) under a new file name; nothing here guesses the next one.
- The file is landed only when it has changed: a HEAD request reads its Last-Modified, and when raw
  already holds a landing with that stamp for this revision nothing is downloaded (an empty landing,
  D121). No Last-Modified stops the load: staging dates the vintage by it.
- Parsing is strict: the header line must name exactly COLUMNS, in order, and every value must read as
  its declared type. Fields are quoted when they hold a comma ("China, Hong Kong SAR").
- The download goes to <data root>/tmp/<run_id>/ and is removed whether or not the load succeeds.
"""

import gzip
import shutil

import duckdb

from pharos import config
from pharos.loaders.un import SchemaDriftError, download, head
from pharos.paths import data_root
from pharos.runs import write_raw

SOURCE, DATASET = "un", "wup_cities"
URL = "https://population.un.org/wup/assets/Download/Cities/{revision}-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz"
# the file's columns, with the types DuckDB read them as on 2026-11-29 (every row scanned); Notes is kept as text
COLUMNS = {"LocID": "BIGINT", "Location": "VARCHAR", "Notes": "VARCHAR", "ISO3_Code": "VARCHAR",
           "ISO2_Code": "VARCHAR", "City_Code": "BIGINT", "City_Name": "VARCHAR", "Capital": "BIGINT",
           "Year": "BIGINT", "PWCent_Latitude": "DOUBLE", "PWCent_Longitude": "DOUBLE", "Pop_plausibility": "VARCHAR",
           "Pop_1Jan": "DOUBLE", "AREA_km2_1Jan": "DOUBLE", "BU_km2_1Jan": "DOUBLE", "BU_m2_per_capita_1Jan": "DOUBLE",
           "percPop_1Jan": "DOUBLE", "percAREA_km2_1Jan": "DOUBLE", "percBU_km2_1Jan": "DOUBLE", "TimeMid": "DOUBLE",
           "Pop": "DOUBLE", "AREA_km2": "DOUBLE", "Pop_density": "DOUBLE", "BU_km2": "DOUBLE",
           "BU_m2_per_capita": "DOUBLE", "percPop": "DOUBLE", "percAREA_km2": "DOUBLE", "percBU_km2": "DOUBLE",
           "Pop_rate": "DOUBLE", "AREA_km2_rate": "DOUBLE", "BU_km2_rate": "DOUBLE", "percPop_rate": "DOUBLE",
           "percAREA_km2_rate": "DOUBLE", "percBU_km2_rate": "DOUBLE"}


def landed(revision: str):
    """The newest Last-Modified raw holds for this revision, or None."""
    folder = data_root() / "raw" / SOURCE / DATASET
    files = sorted(f.as_posix() for f in folder.glob("*.parquet"))
    if not files:
        return None
    return duckdb.sql(f"SELECT max(last_modified) FROM read_parquet({files}, union_by_name = true) "
                      f"WHERE revision = '{revision}'").fetchone()[0]


def load(run_id: str) -> int:
    """Land the configured revision's cities file if it changed. Returns the rows landed."""
    revision = config.sources()["un"]["wup_revision"]
    if not isinstance(revision, str) or not revision.startswith("WUP") or not revision[3:].isdigit():
        raise SchemaDriftError(f"un.wup_revision must read WUP<year>, got {revision!r} (sources.yaml)")
    url = URL.format(revision=revision)
    stamp, held = head(url), landed(revision)
    con = duckdb.connect()
    if held is not None and stamp == held:
        empty = con.sql("SELECT " + ", ".join(f"NULL::{t} AS {c}" for c, t in COLUMNS.items())
                        + ", NULL::VARCHAR AS revision, NULL::TIMESTAMPTZ AS last_modified WHERE false")
        write_raw(empty, SOURCE, DATASET, run_id, last_modified=stamp,
                  note=f"unchanged: {revision} Last-Modified {stamp:%Y-%m-%d %H:%M} UTC is already landed")
        con.close()
        return 0

    tmp = data_root() / "tmp" / run_id / DATASET
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        gz = tmp / f"{revision}-cities.csv.gz"
        stamp = download(url, gz)
        with gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            header = f.readline().rstrip("\r\n").split(",")
        if header != list(COLUMNS):
            raise SchemaDriftError(f"{url}: columns {header}, expected {list(COLUMNS)}")
        columns = ", ".join(f"'{c}': '{t}'" for c, t in COLUMNS.items())
        rows = con.sql(f"""
            SELECT *, '{revision}' AS revision, TIMESTAMPTZ '{stamp.isoformat()}' AS last_modified
            FROM read_csv('{gz.as_posix()}', header = true, quote = '"', columns = {{{columns}}})""")
        n = len(rows)
        if n == 0:
            raise SchemaDriftError(f"{url}: the file holds no rows")
        write_raw(rows, SOURCE, DATASET, run_id, last_modified=stamp)
        con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for folder in (tmp.parent, tmp.parent.parent):   # tmp/<run_id>/, then tmp/, once empty
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()
    return n
