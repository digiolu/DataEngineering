# src/usecases/avg_trip_duration.py
from src.utils.duckdb_utils import run_query
from datetime import date

def get_avg_trip_duration(start_date=None, end_date=None):
    """
    Returns average trip duration (minutes) and distance per day.
    Includes all data if no dates selected.
    """
    base_query = """
    SELECT
        CAST(tpep_pickup_datetime AS DATE) AS trip_date,
        ROUND(AVG(EXTRACT(EPOCH FROM (tpep_dropoff_datetime - tpep_pickup_datetime)) / 60.0), 2) AS avg_trip_duration_min,
        ROUND(AVG(trip_distance), 2) AS avg_trip_distance_miles
    FROM trips
    WHERE trip_distance > 0
    {where_clause}
    GROUP BY trip_date
    ORDER BY trip_date;
    """

    conditions = []
    params = []
    if start_date:
        conditions.append("CAST(tpep_pickup_datetime AS DATE) >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("CAST(tpep_pickup_datetime AS DATE) <= ?")
        params.append(end_date)

    where_clause = "AND " + " AND ".join(conditions) if conditions else ""
    query = base_query.format(where_clause=where_clause)
    return run_query(query, tuple(params))
