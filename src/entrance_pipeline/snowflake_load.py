"""Optional Snowflake target. Requires `pip install .[snowflake]` and a Snowflake account.

Creates the tables in sql/snowflake_setup.sql first. Data lands in a staging table through
write_pandas, then moves into the main table with geometry converted to GEOGRAPHY.
Connection settings come from environment variables:
SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PASSWORD, SNOWFLAKE_WAREHOUSE,
SNOWFLAKE_DATABASE, SNOWFLAKE_SCHEMA, and optionally SNOWFLAKE_ROLE.
"""

from __future__ import annotations

import logging
import os

import pandas as pd

log = logging.getLogger(__name__)


def _connect():
    import snowflake.connector

    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"],
        warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.environ["SNOWFLAKE_SCHEMA"],
        role=os.environ.get("SNOWFLAKE_ROLE"),
    )


def load_snapshot_to_snowflake(snapshot_date: str, gdf) -> int:
    from snowflake.connector.pandas_tools import write_pandas

    df = pd.DataFrame(gdf.drop(columns="geometry"))
    df["geom_wkt"] = gdf.geometry.to_wkt()
    df["entry_allowed"] = df["entry_allowed"].astype(object).where(df["entry_allowed"].notna())
    df["exit_allowed"] = df["exit_allowed"].astype(object).where(df["exit_allowed"].notna())
    df.columns = [c.upper() for c in df.columns]

    con = _connect()
    try:
        cur = con.cursor()
        cur.execute("CREATE OR REPLACE TEMPORARY TABLE ENTRANCE_STAGE LIKE ENTRANCE_STAGE_TEMPLATE")
        ok, _, nrows, _ = write_pandas(con, df, "ENTRANCE_STAGE", quote_identifiers=False)
        if not ok:
            raise RuntimeError("write_pandas failed")
        cur.execute("BEGIN")
        cur.execute("DELETE FROM ENTRANCE_SNAPSHOTS WHERE SNAPSHOT_DATE = %s", (snapshot_date,))
        cur.execute(
            """
            INSERT INTO ENTRANCE_SNAPSHOTS
            SELECT TO_DATE(%s), STATION_ID, COMPLEX_ID, GTFS_STOP_ID, STOP_NAME,
                   CONSTITUENT_STATION_NAME, BOROUGH, DIVISION, LINE, DAYTIME_ROUTES,
                   ENTRANCE_TYPE, ENTRY_ALLOWED, EXIT_ALLOWED, LON, LAT, X_FT, Y_FT,
                   TO_GEOGRAPHY(GEOM_WKT)
            FROM ENTRANCE_STAGE
            """,
            (snapshot_date,),
        )
        cur.execute("COMMIT")
        log.info("Loaded %d rows to Snowflake for %s", nrows, snapshot_date)
        return nrows
    except Exception:
        con.cursor().execute("ROLLBACK")
        raise
    finally:
        con.close()
