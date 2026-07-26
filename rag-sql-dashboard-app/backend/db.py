import sqlite3
import pandas as pd
from config import SQLITE_PATH

def read_only_conn():
    # Read-only connection prevents DB writes
    uri = f"file:{SQLITE_PATH}?mode=ro"
    return sqlite3.connect(uri, uri=True, check_same_thread=False)

def run_sql(sql: str) -> pd.DataFrame:
    with read_only_conn() as conn:
        return pd.read_sql_query(sql, conn)
