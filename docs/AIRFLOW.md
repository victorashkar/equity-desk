# Scheduling the refresh with Apache Airflow

`dags/equity_desk_dag.py` defines two Airflow DAGs. Their tasks call the
functions in `src/equity_desk/pipeline.py`, the same functions
`python -m equity_desk.refresh` runs one after another, so a scheduled run
and a manual refresh do exactly the same work.

| DAG | Schedule (UTC) | Tasks |
|---|---|---|
| `equity_desk_fundamentals` | Sundays 06:00 (`0 6 * * 0`) | fetch, validate, load, compute, schema_tests, index, freshness_report |
| `equity_desk_market` | every day 23:00 (`0 23 * * *`) | fetch, validate, load, compute, schema_tests, freshness_report |

Fundamentals change when a company files, a few times a year per company,
so once a week is enough. Prices and the Treasury curve change every
trading day, and the quarterly Treasury exchange rates can be amended on any
day (one request, so they go with the daily run); 23:00 UTC is after the US close in both winter (21:00 UTC) and
summer (20:00 UTC), so each run gets that day's closing stock and ETF bars;
Binance's daily crypto candles close at 00:00 UTC, so it gets the candle of
the day before. The market DAG has no index task
because prices do not change the filing passages.

## What each task does

| Task | Function | What it does | Fails when |
|---|---|---|---|
| fetch | `pipeline.fetch(scope, as_of)` | Fundamentals: SEC ticker map, company facts and submissions of the 100 companies, then the latest 10-K and 10-Q text (`library.build_library`); documents already filed come from the `data/raw` cache; then the G10 series from FRED (skipped with a message when `FRED_API_KEY` is not set) and the OECD. Market: Treasury yield curves from 2017 to the year of the run's logical date (a year with no rows yet is skipped and listed in `fetch_stats.json`), ten years of Yahoo daily prices for the 100 companies and 2 ETFs, Binance daily candles for 2 crypto pairs, and the Treasury Reporting Rates of Exchange since June 2015; then bitcoin's and ether's supply from CoinGecko into `data/local` (skipped with a message when `COINGECKO_API_KEY` is not set). Each part replaces only its own entries in `data/extract/manifest.json`. | A download keeps failing (the task retries twice, 15 minutes apart). |
| validate | `pipeline.validate(as_of)` | Reads the extract before anything is loaded: every manifest file exists and has a URL and retrieval date; every company has facts with us-gaap tags and submissions with a name and filings; every price file can be read and has the columns, no unreadable or repeated dates, no price cell that is not a number, no close that is blank, infinite or at or below zero, no high below low; every Treasury file has a 10-year column; every macro file listed has rows with real dates and numbers (a series without a file is no error); the exchange rate file has a positive rate and real dates in every row of the currencies the app reads. Gaps, jumps over 40% and splits are counted as warnings, since they can be real, and so is a year from 2017 to the year of the logical date with no Treasury file (`treasury_missing_years`; an offline run for 2027-01-04 on the committed extract lists 2027). | Any error. The warehouse then keeps its last good tables. |
| load | `pipeline.load()` | Reloads every raw and staging table from the extract (and from `data/library` when it exists). A full reload takes seconds (13.7 s in the timed run below), so there is no incremental logic to get wrong. | |
| compute | `pipeline.compute()` | Runs the dbt model files: staging views, ratios, valuation snapshot, freshness. | |
| schema_tests | `pipeline.schema_tests()` | Runs `dbt test` on the tables compute just wrote: the 559 schema tests in `src/equity_desk/dbt/models` (unique keys, not null, relationships, accepted ranges on margins, one row per fiscal quarter, TTM only over four contiguous quarters, TTM growth only over eight, percentiles from 0 to 1 with the count of companies ranked). Logs one line such as `dbt schema tests: 159 run, 158 pass, 1 warn, 0 fail, 0 error` and the warn-only review list. dbt's files go to `dbt_target/` next to the warehouse file. Without the `dbt` extra installed it logs that it was skipped. | A test fails or errors. The index and freshness report then do not run on the broken marts. |
| index | `pipeline.index()` | Builds the TF-IDF passage index and scores it on the 22 hand-labelled search queries. The app builds the same index when it starts; this task shows the new passages index and still find the labelled answers. | There are no passages. |
| freshness_report | `pipeline.freshness_report()` | Days since each source table was retrieved, against the age its schedule allows (prices and yields 4 days, fundamentals and filing text 8), and the date of the latest close per symbol. Prints a table and writes `freshness_report.json` next to the warehouse file. | Never: a stale table is listed, not raised, because the app still works on older data and its footer shows the same ages. |

Data age is measured against today (UTC) after a download, and against the
run's logical date (or the time it was triggered) in an offline run, so a dry
run on the extract retrieved on 2026-12-22 reports every table 0 days old
whenever it is run.

### Two runs at the same time

DuckDB lets one process write a database file only while no other process
has it open, even read-only. When both DAGs ran together in the standalone
scheduler during development, the market run's freshness report was reading
the warehouse as the fundamentals run's compute started, and compute failed
with "Could not set lock on file". Every step that opens the warehouse now
takes one file lock (`data/equity_desk.duckdb.lock`), and fetch, validate
and load also lock the extract, so overlapping runs wait for each other.
After the change two overlapping runs both succeeded, and
`tests/test_pipeline.py` holds the lock and a read-only connection in a
second process to check that compute waits instead of failing.

The app also keeps the warehouse open read-only while it runs, so stop
`python -m equity_desk.app` before a scheduled run writes to the same file,
or set the run's `db_path` parameter to another file.

## Running Airflow standalone on your machine

Airflow pins many packages, so give it its own virtual environment. It
needs Python 3.11 or newer; the CI job uses Airflow 3.4.1 with the
constraints file Airflow publishes for that version.

```bash
python3.11 -m venv .venv-airflow
source .venv-airflow/bin/activate
AIRFLOW_VERSION=3.4.1
pip install "apache-airflow==${AIRFLOW_VERSION}" -e ".[dev]" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-3.11.txt"

export AIRFLOW_HOME="$PWD/.airflow"            # Airflow's own files; ignored by git
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export SEC_USER_AGENT="Your Name your.email@example.com"   # SEC asks for a contact
```

If raw.githubusercontent.com answers with errors (pip gives up after "too many
503 error responses"), pass the copy of the same file kept in this repo:
`--constraint ci/airflow-constraints-3.4.1-py3.11.txt`. The CI job downloads
the file with retries and falls back to that copy the same way.

Keep the virtual environment activated: `airflow standalone` starts its
parts by running `airflow` again, and fails with "No such file or directory:
'airflow'" when the command is not on the PATH.

**Try it without the network first.** `airflow dags test` runs every task of
one DAG in a single process and exits 1 if a task fails. With `offline` the
fetch task is skipped and the rest runs on `data/extract` as it is:

```bash
airflow db migrate
airflow dags test equity_desk_market 2026-12-22 -c '{"offline": true}'
airflow dags test equity_desk_fundamentals 2026-12-22 -c '{"offline": true}'
cat data/freshness_report.json
```

**Run the scheduler and the web UI.**

```bash
airflow standalone
```

It creates the metadata database, starts the scheduler, the DAG processor,
the triggerer and the API server with the UI on http://localhost:8080, and
prints a user name and password for the UI (they are kept in
`$AIRFLOW_HOME`, on your machine only). Set `AIRFLOW__API__PORT` to use
another port; do not use 8793, which Airflow's log server takes. New DAGs
start paused. Unpausing one makes the scheduler start the most recent run it
missed right away (`catchup` is off, so only one), and that run downloads
data. To watch the scheduler without downloading, start it with
`EQUITY_DESK_OFFLINE=1 airflow standalone`, which makes `offline` default to
true, or trigger a run with the configuration `{"offline": true}`.

Each run accepts two parameters, in the UI's "Trigger DAG" form or with
`airflow dags trigger <dag> -c '<json>'`:

| Parameter | Default | Meaning |
|---|---|---|
| `offline` | false (true when `EQUITY_DESK_OFFLINE=1`) | skip the download and use the extract as it is |
| `db_path` | empty, meaning `data/equity_desk.duckdb` | the warehouse file to write; the freshness report goes next to it |

A run that downloads changes the committed files under `data/extract`.
That is the point of a refresh, but check `git diff --stat data/extract`
before committing them.

## A scheduled run with real downloads

On 2026-12-30 both DAGs were unpaused in an Airflow home of their own and the
scheduler started the latest run each had missed, without `offline`. The daily
run succeeded. **The weekly run failed: the SEC refused its first request on
every try**, so how long a weekly run takes is still not known. The figures are
in `results/airflow_run.json`, and `tests/test_airflow_run.py` compares this
table with it.

| | `equity_desk_market` | `equity_desk_fundamentals` |
|---|---|---|
| Logical date (UTC) | 2026-12-29T23:00:00Z | 2026-12-27T06:00:00Z |
| Trigger | scheduled | scheduled |
| State | success | failed |
| Requests sent | 114 (0 failed) | 3 (3 failed) |
| Documents from the cache | 0 | 0 |
| Wall time | 93.4 s | 1,810.5 s, nearly all of it the two 15-minute pauses |

Seconds per task, all tries added up:

| Task | `equity_desk_market` | `equity_desk_fundamentals` |
|---|---|---|
| fetch | 58.8 | 3.5 (three tries, all refused) |
| validate | 4.0 | not started |
| load | 13.7 | not started |
| compute | 2.7 | not started |
| schema_tests | 8.4 | not started |
| index | no such task | not started |
| freshness_report | 1.0 | not started |

Machine: Apple M3 Ultra, 28 cores, 96 GB, macOS 26.5.1; other work was
running on it. The runs were made one after the other, on the code of commit `95b0588`.

**The daily run.** 102 requests went to Yahoo, 10 to the Treasury and 2 to
Binance, at most 2 in any one second. None came from the cache, by design:
prices and yields are what the run is for. The latest close moved from
2026-12-23 to 2026-12-29 and the latest Treasury curve from 2026-12-21 to
2026-12-29. 336 price rows were added and 295 dropped, because Yahoo's
ten-year window (and Binance's 1,000 candles) ends later each day and so also
starts later; 0 stored closes were restated. `raw.prices` went from 250,997
to 251,038 rows and `raw.treasury_yields` from 30,959 to 31,029. All
445 dbt schema tests ran on the new data: 443 passed, 2 are lists for review,
none failed.

**The weekly run.** Each try sent one request, for the ticker map, and got
HTTP 403 with a page titled "Request Rate Threshold Exceeded". Two earlier
tries that morning, also 15 minutes apart, got the same status, as did two
requests made by hand to read the page. That is seven requests in 50 minutes,
so they are unlikely to be the cause; the cause is not known (it could be other
traffic from the same address, or the contact in the User-Agent). Nothing was changed to get around the refusal. The
later tasks did not start and no SEC file changed.

**What it changed in the code.**

- The weekly fetch asked for every filed document again, although a filing
  does not change once it is filed. Replaying the fetch on the stored
  responses (no network) counts 5,055 requests with the old code (commit
  `baf05c6`), at least 632 s at 8 a second, and 587 now, at least 73 s:
  the ticker map, 100 fact files, 100 filing lists and 386 older pages of
  those lists. 4,772 reads come from the cache. Reading and trimming the
  documents took 108 s in the replay. These are counts and lower bounds, not
  the time of a real run. `tests/test_fundamentals_refresh.py` reproduces the
  fault offline.
- A refusal was logged as "HTTP 403" only. The error now has the title of the
  server's page, and the fetch task prints its request counts when it fails too.

To repeat it (dbt comes from the main virtual environment, see below):

```bash
mkdir -p .airflow/live/home .airflow/live/bin
cp -R data .airflow/live/data              # its own data directory and warehouse file
ln -s "$PWD/.venv/bin/dbt" .airflow/live/bin/dbt
source .venv-airflow/bin/activate
export AIRFLOW_HOME="$PWD/.airflow/live/home" EQUITY_DESK_DATA="$PWD/.airflow/live/data"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags" AIRFLOW__CORE__LOAD_EXAMPLES=False
export PATH="$PWD/.airflow/live/bin:$PATH"
export SEC_USER_AGENT="Your Name your.email@example.com"
airflow standalone                         # in a second terminal with the same settings:
airflow dags unpause equity_desk_market    # wait until it ends, then the other one
airflow dags unpause equity_desk_fundamentals
# with the main virtual environment, SEC_USER_AGENT set, EQUITY_DESK_DATA not set:
python scripts/airflow_run.py --home .airflow/live/home --data .airflow/live/data --replay
```

Everything under `.airflow/` is ignored by git, so `data/extract` does not
change. The script reads the database read-only, looks for the SEC contact in
the run's logs and in its own result, and writes nothing if it finds it
(11 log files checked, 0 with it).

## What was checked offline

On the development laptop (Apple Silicon, Airflow 3.4.1, Python 3.11, with
the full filing library of 97,203 passages in `data/library`):

- `airflow dags test` offline for 2026-12-22: both DAGs succeeded. The market
  DAG took 5.2 s; the fundamentals DAG took 17.0 s and 41.4 s in two runs,
  most of it the TF-IDF index over the 97,203 passages. Run again for the
  results run (Apple M3 Ultra, commit `5aaf97e`): 5.8 s and 17.9 s. The freshness report
  listed 100 companies, 58,094 XBRL facts, 10,776 price rows, 25,419
  Treasury yields and 97,203 passages, all 0 days old.
- `airflow standalone` with `EQUITY_DESK_OFFLINE=1`: the API server reported
  the metadata database, scheduler, triggerer and DAG processor healthy;
  unpausing started the missed scheduled runs (market for 2026-12-22 23:00,
  fundamentals for 2026-12-20 06:00), whose fetch tasks returned "skipped
  (offline)". The fundamentals run failed on the lock problem described
  above, which led to the fix. A run triggered from the command line then
  failed in compute because a run without a logical date carries a plain
  Python datetime; that is fixed and covered by
  `test_offline_run_without_a_logical_date`. After both fixes, two runs
  triggered together both succeeded.

In CI (`.github/workflows/ci.yml`, job `airflow`) a separate job installs
Airflow with the constraints file, runs `airflow db migrate`, the DAG tests
(`tests/test_dag.py`: the file imports with no errors, the two DAGs, their
task order, schedules and retries, and offline runs of both) and
`tests/test_pipeline.py`, then runs both DAGs offline with
`airflow dags test`. `data/library` is committed, so those runs load and
index the 100,206 passages of all 100 companies (97,203 when the runs above
were made, before the four Exhibit 13 documents were added), as on the laptop. The main test job
does not install Airflow and skips `tests/test_dag.py`.

The Airflow job does not install dbt-duckdb: resolving `apache-airflow==3.4.1` with its
constraints file together with the `dbt` extra did not finish in ten minutes of pip
backtracking on the development laptop, so the two are kept apart. In that job the
schema_tests task therefore logs "skipped, dbt-duckdb is not installed". The main
test job installs the `dbt` extra and runs the same `pipeline.schema_tests` step
three ways: in `tests/test_pipeline.py` (pass on the extract, and a planted unit
error in Apple's FY2024 gross profit that must stop the step), in
`python -m equity_desk.refresh --offline`, and as `dbt build`. To run the task for
real under Airflow, install dbt-duckdb in a virtual environment of its own and put
its `dbt` first on the scheduler's PATH.

`tests/test_dag.py` sets `AIRFLOW__CORE__DAGS_FOLDER` to this repo's `dags/`
before importing Airflow. Airflow's in-process test run writes the DAG to the
metadata database by parsing that folder; left at its default
(`$AIRFLOW_HOME/dags`), a freshly migrated database never receives the DAG
and the offline runs fail with "the dag is not serialized". Run
`airflow db migrate` once before the tests.
