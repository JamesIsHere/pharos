"""Measles cases: CDC's weekly notifiable-disease tables and the Johns Hopkins compilation of state releases.

CDC (data.cdc.gov, three datasets), landed as one raw dataset, cdc/nndss_measles:
- x9gk-5huc, NNDSS Weekly Data, 2022 on: the rows whose label starts 'Measles'
  (measured 2026-11-18: 35,560 rows, 70 reporting areas, two labels).
- 7xhe-mv2e (2020) and 9k8a-cbgx (2021), NNDSS Table 1V: one row per area and
  week with the imported and indigenous columns side by side. Each is asked
  for twice, once per label, with its columns named as the 2022 dataset names
  them (m1 current week, m2 previous 52 weeks max, m3 cumulative this year,
  m4 cumulative last year, each with its flag). The renaming is done by the
  request; no value is changed. The 2019 table is not landed: its measles
  columns change meaning at week 52.
Every CDC row carries the site's own row id and the times the row was created
and last updated; staging dates the vintage by the update time. All values are
landed as text, as sent. Columns not asked for: location1, location2,
sort_order, geocode, and in the 2020 and 2021 tables the malaria columns.

Johns Hopkins (github.com/CSSEGISandData/measles_data), three raw datasets:
- jhu/measles_county: measles_county_all_updates_detailed.csv, one row per
  county, report date and kind of count. It holds every row of
  measles_county_all_updates.csv (compared 2026-11-18), which is not landed.
- jhu/measles_onset_weekly: Top_states_time_series.csv, six states by week of
  rash onset. The six are columns; a different set stops the load.
- jhu/measles_sources: data_sources_by_state.csv, the releases compiled.
Each file is fetched at the commit that last changed it, and carries that
commit's id and date; staging dates the vintage by the commit date.

Parsing is strict: each response's header must name exactly the columns
expected, in order, and no response may be empty. Everything is fetched on
every run (about 6 MB); a row or a file that did not change stages to nothing
new.
"""

import io
import json
import urllib.parse
import urllib.request

import polars as pl

from pharos.runs import write_raw

UA = {"User-Agent": "pharos"}
TIMEOUT = 300
CDC = "https://data.cdc.gov/resource/{dataset}.csv?"
LIMIT = 1_000_000
M = ("m1", "m1_flag", "m2", "m2_flag", "m3", "m3_flag", "m4", "m4_flag")
CDC_COLUMNS = [":id", ":created_at", ":updated_at", "states", "year", "week", "label", *M]
LABELS = {"imported": "Measles, Imported", "indigenous": "Measles, Indigenous"}
TABLE_1V = {"7xhe-mv2e": 2020, "9k8a-cbgx": 2021}
REPO = "CSSEGISandData/measles_data"
JHU = {   # raw dataset -> (file, its columns)
    "measles_county": ("measles_county_all_updates_detailed.csv",
                       ["location_name", "location_id", "location_type", "date", "outcome_type", "value"]),
    "measles_onset_weekly": ("Top_states_time_series.csv",
                             ["week_start", "week_end", "PA_cases", "SC_cases", "TX_cases", "UT_cases", "WI_cases",
                              "OH_cases"]),
    "measles_sources": ("data_sources_by_state.csv", ["State", "Source_Link"]),
}


class SchemaDriftError(RuntimeError):
    pass


def http_get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as r:
        return r.read()


get = http_get   # a module attribute, so a test can swap in a file reader


def read(content: bytes, columns: list[str], what: str) -> pl.DataFrame:
    """The CSV as text columns; stops unless its header is exactly `columns` and it has rows."""
    frame = pl.read_csv(io.BytesIO(content), infer_schema=False)
    if frame.columns != columns:
        raise SchemaDriftError(f"{what}: columns {frame.columns}, expected {columns}")
    if frame.height == 0:
        raise SchemaDriftError(f"{what}: no rows")
    return frame


def cdc(dataset: str, select: str, where: str | None = None) -> pl.DataFrame:
    query = {"$select": f":id,:created_at,:updated_at,{select}", "$order": ":id", "$limit": LIMIT}
    if where:
        query["$where"] = where
    columns = [c for c in CDC_COLUMNS if c != "label" or "label" in select]
    frame = read(get(CDC.format(dataset=dataset) + urllib.parse.urlencode(query)), columns, f"CDC {dataset}")
    if frame.height >= LIMIT:
        raise SchemaDriftError(f"CDC {dataset}: {frame.height:,} rows, the request's limit; rows may be missing")
    return frame.with_columns(pl.lit(dataset).alias("dataset"))


def load_cdc() -> pl.DataFrame:
    parts = [cdc("x9gk-5huc", "states,year,week,label," + ",".join(M), "label like 'Measles%'")]
    for dataset, year in TABLE_1V.items():
        for kind, label in LABELS.items():
            stem = f"measles_{kind}"
            names = (f"{stem}_current", f"{stem}_current_1", f"{stem}_previous", f"{stem}_previous_1",
                     f"{stem}_cum_{year}", f"{stem}_cum_{year}_1", f"{stem}_cum_{year - 1}", f"{stem}_cum_{year - 1}_1")
            select = "reporting_area as states,mmwr_year as year,mmwr_week as week," + ",".join(
                f"{name} as {m}" for name, m in zip(names, M))
            parts.append(cdc(dataset, select).with_columns(pl.lit(label).alias("label")))
    order = ["dataset", ":id", ":created_at", ":updated_at", "states", "year", "week", "label", *M]
    return pl.concat([p.select(order) for p in parts]).rename(
        {":id": "row_id", ":created_at": "row_created_at", ":updated_at": "row_updated_at"})


def load_jhu(file: str, columns: list[str]) -> pl.DataFrame:
    """The file as of the commit that last changed it, with that commit's id and date."""
    commits = json.loads(get(f"https://api.github.com/repos/{REPO}/commits?per_page=1&path={file}"))
    if not isinstance(commits, list) or len(commits) != 1:
        raise SchemaDriftError(f"{REPO}/{file}: no commit found for the file")
    sha, when = commits[0]["sha"], commits[0]["commit"]["committer"]["date"]
    frame = read(get(f"https://raw.githubusercontent.com/{REPO}/{sha}/{file}"), columns, f"{REPO}/{file}")
    return frame.with_columns(pl.lit(sha).alias("commit_sha"), pl.lit(when).alias("commit_date"))


def load(run_id: str) -> None:
    """Fetch everything, then write: a source that fails leaves no raw file for this run."""
    weekly = load_cdc()
    jhu = {dataset: load_jhu(file, columns) for dataset, (file, columns) in JHU.items()}
    write_raw(weekly, "cdc", "nndss_measles", run_id)
    write_raw(jhu["measles_county"], "jhu", "measles_county", run_id)
    write_raw(jhu["measles_onset_weekly"], "jhu", "measles_onset_weekly", run_id)
    write_raw(jhu["measles_sources"], "jhu", "measles_sources", run_id)
