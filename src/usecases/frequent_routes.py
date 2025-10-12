# src/usecases/frequent_routes.py
from src.utils.duckdb_utils import run_query

def get_frequent_routes(min_distance=0):
    """
    Returns all route pairs aggregated with trip count and average distance.
    No LIMIT — shows all data.
    """
    query = f"""
    SELECT
        PULocationID,
        DOLocationID,
        COUNT(*) AS trip_count,
        ROUND(AVG(trip_distance), 2) AS avg_distance_miles
    FROM trips
    WHERE trip_distance > {min_distance}
      AND PULocationID IS NOT NULL
      AND DOLocationID IS NOT NULL
    GROUP BY PULocationID, DOLocationID
    ORDER BY trip_count DESC;
    """
    return run_query(query)