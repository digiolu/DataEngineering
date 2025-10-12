# src/utils/duckdb_utils.py
import duckdb
import os

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../data/tripdata.duckdb"))

def get_connection(read_only=True):
    """
    Returns a DuckDB connection.
    Use read_only=True to avoid concurrency issues on Windows.
    """
    return duckdb.connect(DB_PATH, read_only=read_only)

def run_query(query, params=None):
    con = get_connection(read_only=True)
    if params:
        result = con.execute(query, params).fetchall()
    else:
        result = con.execute(query).fetchall()
    con.close()
    return result
