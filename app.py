import os, datetime, json
import duckdb
import pandas as pd
import numpy as np
import streamlit as st
import altair as alt
import matplotlib.pyplot as plt
import matplotlib as mpl
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.collections import PatchCollection
from shapely import from_wkt
from shapely.geometry import Polygon as ShapelyPolygon, MultiPolygon


from src.usecases.avg_trip_duration import get_avg_trip_duration
from src.usecases.frequent_routes   import get_frequent_routes


st.set_page_config(page_title="Taxi Data Dashboard (Combined)", page_icon="🚖", layout="wide")
st.title("🚖Taxi Data Dashboard")

DB_PATH = ".\\taxi.duckdb"

@st.cache_resource
def get_con(db_path: str):
    try:
        return duckdb.connect(db_path, read_only=True)
    except Exception:
        return duckdb.connect(db_path)

con = get_con(DB_PATH)


tables = con.execute("""
    SELECT table_name FROM duckdb_tables() WHERE table_name='trips';
""").fetchall()
if not tables:
    st.error("Tabelle 'trips' nicht gefunden.")
    st.stop()


hours = con.execute("""
    SELECT DISTINCT hour FROM trips WHERE hour IS NOT NULL ORDER BY hour;
""").fetchdf()["hour"].tolist()


st.sidebar.header("Globale Filter")
hour_filter = st.sidebar.multiselect("Stunden auswählen (optional)", options=hours, default=hours)

st.sidebar.markdown("---")
st.sidebar.markdown("**Zeit-Bucket-Definitionen:**")
st.sidebar.text("""Night (21–5)
Morning Rush (6–9)
Mid-day (10–14)
Evening Rush (15–19)
Late Evening (20–21)""")


st.sidebar.markdown("---")
st.sidebar.caption("Optionale Datumsfilter (für ⏱️ Avg Trip Duration)")
default_start = datetime.date(2015, 1, 1)
default_end   = datetime.date.today()
start_date_glob = st.sidebar.date_input("Start", value=default_start, key="glob_start")
end_date_glob   = st.sidebar.date_input("Ende",  value=default_end,   key="glob_end")


def resolve_shapefile_path(path: str) -> str | None:
    """Akzeptiert Ordner oder .shp-Datei; liefert Pfad zur .shp oder None."""
    if os.path.isdir(path):
        for name in os.listdir(path):
            if name.lower().endswith(".shp"):
                return os.path.join(path, name)
        return None
    return path if os.path.exists(path) and path.lower().endswith(".shp") else None

def ensure_spatial_loaded(con):
    try:
        con.execute("INSTALL spatial;")
    except Exception:
        pass
    con.execute("LOAD spatial;")



tab1, tab2, tab3, tab4 = st.tabs(["Avg Trip Duration", "Frequent Routes", "Tip Map & Pricing", "Cost Analysis & Top Pickup Zones"])



with tab1:
    st.subheader("Average Trip Duration Analysis")

    
    c1, c2 = st.columns(2)
    with c1:
        start_date = st.date_input("Start Date (optional)", value=start_date_glob, key="t1_start")
    with c2:
        end_date   = st.date_input("End Date (optional)",   value=end_date_glob,   key="t1_end")

    @st.cache_data(show_spinner=False)
    def load_avg_trip_duration(sd, ed):
        
        return get_avg_trip_duration(sd, ed)

    data = load_avg_trip_duration(start_date, end_date)

    if not data:
        st.warning("No data found.")
    else:
        df = pd.DataFrame(data, columns=["trip_date", "avg_trip_duration_min", "avg_trip_distance_miles"])

        
        st.caption("Hinweis: Stundenfilter wirkt hier nicht, da die Daten tagesbasiert aggregiert sind.")

        st.markdown("**Average Trip Duration (Minutes)**")
        st.line_chart(df.set_index("trip_date")["avg_trip_duration_min"])

        st.markdown("**Average Trip Distance (Miles)**")
        st.line_chart(df.set_index("trip_date")["avg_trip_distance_miles"])

        st.caption("Query läuft direkt auf DuckDB (über Usecase-Funktion).")



with tab2:
    st.subheader("Most Frequent Taxi Routes")

    min_distance = st.slider("Minimum trip distance (miles)", 0, 10, 0)

    @st.cache_data(show_spinner=False)
    def load_frequent_routes(min_distance: int):
        
        return get_frequent_routes(min_distance)

    data = load_frequent_routes(min_distance)

    if not data:
        st.warning("No routes found.")
    else:
        df = pd.DataFrame(data, columns=["PULocationID", "DOLocationID", "Trip Count", "Avg Distance (miles)"])

        
        
        st.caption(f"Aktiver Stundenfilter (Info): {hour_filter if hour_filter else '—'}")

        st.subheader("All Route Aggregations (no data loss)")
        st.dataframe(df, use_container_width=True, height=600)
        st.caption("Alle Routen werden aggregiert dargestellt.")




with tab3:
    st.subheader("Tip Amount by Pickup Zone & Cost-Analyses")

    
    col_map_opts1, col_map_opts2, col_map_opts3 = st.columns(3)
    with col_map_opts1:
        map_metric = st.selectbox("Mapmetrics", ["avg_tip", "sum_tip"], index=0)
    with col_map_opts2:
        map_hour = st.selectbox("Hours", ["All"] + [str(h) for h in hours], index=0)
    with col_map_opts3:
        min_trips_map = st.number_input("Min. trips per zone", min_value=0, value=30, step=10)

    cA, cB, cC = st.columns(3)
    with cA:
        show_all_ids = st.checkbox("Show LocationIDs ", value=False)
    with cB:
        top_n_labels = st.number_input("Top-N Zones", min_value=0, value=0, step=5)
    with cC:
        fig_size = st.slider("Figursize", 6, 14, 10)

    shp_default = os.path.join(os.getcwd(), "shape")
    shp_path = st.text_input("Shapefile-Ordner oder .shp-Datei", value=shp_default)

    
    con.execute("""
    CREATE OR REPLACE TEMP VIEW trips_enriched AS
    SELECT * ,
      CASE
        WHEN (hour BETWEEN 21 AND 23) OR (hour BETWEEN 0 AND 5) THEN 'Night (21–5)'
        WHEN hour BETWEEN 6 AND 9  THEN 'Morning Rush (6–9)'
        WHEN hour BETWEEN 10 AND 14 THEN 'Mid-day (10–14)'
        WHEN hour BETWEEN 15 AND 19 THEN 'Evening Rush (15–19)'
        ELSE 'Late Evening (20–21)'
      END AS time_bucket
    FROM trips;
    """)

    
    shp_file_path = resolve_shapefile_path(shp_path)
    if not shp_file_path:
        st.error(f"Shapefile nicht gefunden. Prüfe Pfad/Ordner: {shp_path}")
    else:
        sel_metric = "AVG(tip) AS metric" if map_metric == "avg_tip" else "SUM(tip) AS metric"
        legend_title = "Avg tip ($)" if map_metric == "avg_tip" else "Total tips ($)"

        hour_clause = ""
        if map_hour != "All":
            hval = int(map_hour)
            hour_clause = f" AND hour = {hval}"

        if hour_filter and map_hour == "All":
            
            hour_clause = f" AND hour IN ({','.join(map(str, hour_filter))})"

        df_map = con.execute(f"""
            SELECT PULocationID, COUNT(*) AS trips, {sel_metric}
            FROM trips
            WHERE tip IS NOT NULL {hour_clause}
            GROUP BY PULocationID
            HAVING COUNT(*) >= {int(min_trips_map)}
            ORDER BY PULocationID;
        """).fetchdf()

        ensure_spatial_loaded(con)
        shp_path_fixed = shp_file_path.replace("\\", "/")
        zones = con.execute(f"""
            SELECT 
                CAST("LocationID" AS INTEGER) AS LocationID,
                "zone" AS zone,
                "borough" AS borough,
                ST_AsText(ST_Transform(geom, 'EPSG:2263', 'EPSG:4326')) AS wkt
            FROM ST_Read('{shp_path_fixed}');
        """).fetchdf()

        dfz = zones.merge(df_map, left_on="LocationID", right_on="PULocationID", how="left")
        dfz["geometry"] = dfz["wkt"].apply(lambda t: from_wkt(t) if t else None)

        patches, values = [], []
        def add_poly(poly: ShapelyPolygon, v):
            if poly.is_empty:
                return
            x, y = poly.exterior.coords.xy
            xy = np.column_stack([x, y])
            patches.append(MplPolygon(xy))
            values.append(v)

        for _, row in dfz.iterrows():
            geom, val = row["geometry"], row.get("metric")
            if geom is None:
                continue
            if isinstance(geom, ShapelyPolygon):
                add_poly(geom, val)
            elif isinstance(geom, MultiPolygon):
                for p in geom.geoms:
                    add_poly(p, val)

        values_arr = np.array([np.nan if (v is None or pd.isna(v)) else float(v) for v in values])
        fig, ax = plt.subplots(figsize=(fig_size, fig_size))

        cmap = mpl.cm.OrRd
        valid = values_arr[~np.isnan(values_arr)]
        if valid.size > 0:
            q = np.quantile(valid, [0, .2, .4, .6, .8, 1.0])
            def class_idx(v):
                if np.isnan(v): return -1
                for i in range(5):
                    if q[i] <= v <= q[i+1]:
                        return i
                return 4
            bin_idx = np.array([class_idx(v) for v in values_arr])
            norm = mpl.colors.Normalize(vmin=0, vmax=4)
            facecolors = [(0.85,0.85,0.85,1.0) if bi==-1 else cmap(norm(bi)) for bi in bin_idx]
        else:
            facecolors = [(0.85,0.85,0.85,1.0)] * len(patches)

        pc = PatchCollection(patches, facecolor=facecolors, edgecolor="black", linewidths=0.35)
        ax.add_collection(pc)
        ax.set_aspect("equal", adjustable="datalim")
        ax.autoscale_view()
        ax.set_axis_off()

        if show_all_ids:
            for _, row in dfz.iterrows():
                g = row["geometry"]
                if g is None: 
                    continue
                c = g.centroid
                ax.text(c.x, c.y, str(int(row["LocationID"])), ha="center", va="center", fontsize=6, color="black")

        if top_n_labels and top_n_labels > 0:
            top = dfz.dropna(subset=["metric"]).sort_values("metric", ascending=False).head(int(top_n_labels))
            for _, row in top.iterrows():
                g = row["geometry"].centroid
                ax.annotate(f"{int(row['LocationID'])}\n{row['metric']:.2f}",
                            xy=(g.x, g.y), xytext=(2, 2),
                            textcoords="offset points", fontsize=8, weight="bold", color="black")

        title = f"{legend_title} by Pickup Zone"
        if map_hour != "All":
            title += f" — hour {map_hour}"
        elif hour_filter and len(hour_filter) < len(hours):
            title += f" — hours {hour_filter}"
        ax.set_title(title)

        st.pyplot(fig, clear_figure=True)

    st.markdown("---")

    
    st.subheader("📈 Peak-Cost by hour")

    
    where_hour = ""
    if hour_filter and len(hour_filter) < len(hours):
        where_hour = f" AND hour IN ({','.join(map(str, hour_filter))})"

    UC2 = con.execute(f"""
        SELECT
          hour,
          COUNT(*) AS trips,
          AVG(cost / NULLIF(distance,0)) AS price_per_mile,
          AVG(cost) AS avg_cost
        FROM trips
        WHERE distance > 0 AND cost > 0 {where_hour}
        GROUP BY hour
        ORDER BY hour;
    """).fetchdf()

    chart2 = (
        alt.Chart(UC2)
        .mark_line(point=True)
        .encode(
            x=alt.X("hour:O", title="Hour (0–23)"),
            y=alt.Y("price_per_mile:Q", title="Preis pro Meile"),
            tooltip=list(UC2.columns),
        )
        .properties(height=360)
    )
    st.altair_chart(chart2, use_container_width=True)
    st.dataframe(UC2, use_container_width=True)

    
    st.subheader("Price per mile by time buckets")

    UC3 = con.execute(f"""
        SELECT
          time_bucket,
          COUNT(*) AS trips,
          AVG(cost / NULLIF(distance,0)) AS price_per_mile
        FROM (
            SELECT *,
              CASE
                WHEN (hour BETWEEN 21 AND 23) OR (hour BETWEEN 0 AND 5) THEN 'Night (21–5)'
                WHEN hour BETWEEN 6 AND 9  THEN 'Morning Rush (6–9)'
                WHEN hour BETWEEN 10 AND 14 THEN 'Mid-day (10–14)'
                WHEN hour BETWEEN 15 AND 19 THEN 'Evening Rush (15–19)'
                ELSE 'Late Evening (20–21)'
              END AS time_bucket
            FROM trips
            WHERE distance > 0 AND cost > 0 {where_hour}
        )
        GROUP BY time_bucket
        ORDER BY
          CASE time_bucket
            WHEN 'Night (21–5)' THEN 1
            WHEN 'Morning Rush (6–9)' THEN 2
            WHEN 'Mid-day (10–14)' THEN 3
            WHEN 'Evening Rush (15–19)' THEN 4
            WHEN 'Late Evening (20–21)' THEN 5
          END;
    """).fetchdf()

    chart3 = (
        alt.Chart(UC3)
        .mark_bar()
        .encode(
            x=alt.X("time_bucket:N", title="time-bucket"),
            y=alt.Y("price_per_mile:Q", title="Ø Price pre mile"),
            tooltip=list(UC3.columns),
        )
        .properties(height=360)
    )
    st.altair_chart(chart3, use_container_width=True)
    st.dataframe(UC3, use_container_width=True)


with tab4:
    st.subheader("Cost Analysis & Top Pickup Zones")
    
    st.text("Cost per Taxi Type Plots:")
    st.write("These plots show the average cost amount grouped by taxi type (yellow, green and For-Hire-Vehicles), first in total dollar amounts and secondly divided by the driven miles.")
    
    where_hour = ""
    if hour_filter and len(hour_filter) < len(hours):
        where_hour = f" AND hour IN ({','.join(map(str, hour_filter))})"

    @st.cache_data(show_spinner=False)
    def load_type_costs(_con, hour_clause):
        df = _con.execute(f"""
            SELECT 
                type,
                AVG(cost) AS avg_cost
            FROM trips
            WHERE cost > 0 {hour_clause}
            GROUP BY type
            ORDER BY type
        """).fetchdf()
        return df

    df_type1 = load_type_costs(con, where_hour)

    if df_type1.empty:
        st.warning("No cost data found for selected filters.")
    else:
        st.subheader("Average cost amount per trip type")
        st.bar_chart(
            df_type1.set_index("type")["avg_cost"],
            height=400,
            use_container_width=True)
        
        st.caption("Each bar shows the average cost amount (USD) per trip type.")
        st.write("**Average cost values (USD):**")
        for _, row in df_type1.iterrows():
            st.write(f"- {row['type']}: ${row['avg_cost']:.2f}")
        

    @st.cache_data(show_spinner=False)
    def load_type_per_mile(_con, hour_clause):
        df = _con.execute(f"""
            SELECT 
                type,
                AVG(
                    CASE 
                        WHEN distance > 0 
                        THEN cost / distance 
                        ELSE NULL 
                    END
                ) AS cost_per_mile
            FROM trips
            WHERE cost > 0 AND distance > 0 {hour_clause}
            GROUP BY type
            ORDER BY type
        """).fetchdf()
        return df

    df_type2 = load_type_per_mile(con, where_hour)

    if df_type2.empty:
        st.warning("No per-mile cost data found for selected filters.")
    else:
        st.subheader("Average cost per mile by trip type")
        st.bar_chart(
            df_type2.set_index("type")["cost_per_mile"],
            height=400,
            use_container_width=True)
        st.caption("Each bar shows the average cost per mile (USD) per trip type.")
        st.write("**Average cost per mile (USD):**")
        for _, row in df_type2.iterrows():
            st.write(f"- {row['type']}: ${row['cost_per_mile']:.2f}")
    

    st.markdown("---")
    st.text("Map plot:")
    st.write("This plot shows the 10 taxi zones with the most pickups with their respective counts of started trips in the data.")

    @st.cache_data(show_spinner=False)
    def load_zone_trip_counts(_con, hour_clause):
        return _con.execute(f"""
            SELECT 
                PULocationID AS LocationID,
                COUNT(*) AS count
            FROM trips
            WHERE PULocationID IS NOT NULL {hour_clause}
            GROUP BY PULocationID
            ORDER BY count DESC
        """).fetchdf()

    df_zones = load_zone_trip_counts(con, where_hour)

    shp_default = os.path.join(os.getcwd(), "shape")
    shp_path_map = st.text_input("Shapefile path for map", value=shp_default, key="vendor_shp")

    shp_file_path = resolve_shapefile_path(shp_path_map)
    if not shp_file_path:
        st.error(f"Shapefile not found at: {shp_path_map}")
    else:
        ensure_spatial_loaded(con)
        shp_path_fixed = shp_file_path.replace("\\", "/")
        
        zones = con.execute(f"""
            SELECT 
                CAST("LocationID" AS INTEGER) AS LocationID,
                "zone" AS zone,
                "borough" AS borough,
                ST_AsText(geom) AS wkt
            FROM ST_Read('{shp_path_fixed}');
        """).fetchdf()
        
        gdf = zones.merge(df_zones, on="LocationID", how="left")
        gdf["count"] = gdf["count"].fillna(0)
        gdf["geometry"] = gdf["wkt"].apply(lambda t: from_wkt(t) if t else None)

        top_10_location_ids = gdf.sort_values("count", ascending=False).head(10)["LocationID"].tolist()
        
        fig3, ax3 = plt.subplots(1, 1, figsize=(12, 8))
        
        top_zones = (
            gdf[['LocationID', 'zone', 'count']]
            .sort_values('count', ascending=False)
            .head(10)
            .reset_index(drop=True)
        )
        top_zones["rank"] = range(1, 11)

        # Create lookup for rank by LocationID
        rank_lookup = dict(zip(top_zones["LocationID"], top_zones["rank"]))
                
        for idx, row in gdf.iterrows():
            geom = row['geometry']
            if geom is None:
                continue
                
            if isinstance(geom, ShapelyPolygon):
                x, y = geom.exterior.coords.xy
                ax3.fill(x, y, color='lightblue', edgecolor='black', linewidth=0.5, alpha=0.7)
            elif isinstance(geom, MultiPolygon):
                for poly in geom.geoms:
                    x, y = poly.exterior.coords.xy
                    ax3.fill(x, y, color='lightblue', edgecolor='black', linewidth=0.5, alpha=0.7)
                    
        for idx, row in gdf.iterrows():
            if row['LocationID'] in top_10_location_ids and row['geometry'] is not None:
                geom = row['geometry']
                dark_color = '#2B6CB0'  
                if isinstance(geom, ShapelyPolygon):
                    x, y = geom.exterior.coords.xy
                    ax3.fill(x, y, color=dark_color, edgecolor='black', linewidth=0.8, alpha=0.9)
                elif isinstance(geom, MultiPolygon):
                    for poly in geom.geoms:
                        x, y = poly.exterior.coords.xy
                        ax3.fill(x, y, color=dark_color, edgecolor='black', linewidth=0.8, alpha=0.9)
        
        # for idx, row in gdf.iterrows():
        #     if row['LocationID'] in top_10_location_ids and row['geometry'] is not None:
        #         centroid = row['geometry'].centroid
        #         ax3.text(centroid.x, centroid.y, 
        #                 str(int(row['count'])), ha='center', va='center',fontsize=8, fontweight='bold')
        
        for idx, row in gdf.iterrows():
            if row['LocationID'] in rank_lookup and row['geometry'] is not None:
                centroid = row['geometry'].centroid
                rank = rank_lookup[row['LocationID']]
                ax3.text(
                    centroid.x, centroid.y,
                    str(rank),
                    ha='center', va='center',
                    fontsize=10, fontweight='bold',
                    color='white'
                )
        
        ax3.set_title("Top 10 Pickup Zones", fontsize=16, fontweight='bold')
        ax3.set_xticks([])
        ax3.set_yticks([])
        ax3.set_aspect('equal')
        
        st.pyplot(fig3)
        
        st.subheader("Top 10 Pickup Zones by Trip Count")
        top_zones = gdf[['LocationID', 'zone', 'count']].sort_values('count', ascending=False).head(10)
        top_zones["ranking"] = top_zones["count"].rank(method="dense", ascending=False)
        top_zones = top_zones[["ranking", "zone", "count"]]
        st.dataframe(top_zones, use_container_width=True)

st.caption("Alle Queries laufen direkt auf DuckDB. Shapefile wird lokal gelesen (DuckDB Spatial).")