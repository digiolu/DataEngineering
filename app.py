# app.py — Taxi Data Dashboard (DuckDB + Streamlit + pydeck map, no GeoPandas)

import os, json, numpy as np
import duckdb
import pandas as pd
import streamlit as st
import altair as alt
import pydeck as pdk

st.set_page_config(page_title="Taxi Data Dashboard", layout="wide")

# --------------------------
# DB connection (prefer read-only to avoid locks)
# --------------------------
DB_PATH = "taxi.duckdb"

@st.cache_resource
def get_con(db_path: str):
    try:
        return duckdb.connect(db_path, read_only=True)
    except Exception:
        return duckdb.connect(db_path)

con = get_con(DB_PATH)

# --------------------------
# Sanity check
# --------------------------
tables = con.execute("SELECT table_name FROM duckdb_tables() WHERE table_name='trips';").fetchall()
if not tables:
    st.error("Tabelle 'trips' nicht gefunden.")
    st.stop()

# --------------------------
# Sidebar filters
# --------------------------
st.sidebar.header("Filter")

hours = con.execute("SELECT DISTINCT hour FROM trips WHERE hour IS NOT NULL ORDER BY hour;").fetchdf()["hour"].tolist()
hour_filter = st.sidebar.multiselect("Stunden auswählen (optional)", options=hours, default=hours)

st.sidebar.markdown("---")
st.sidebar.markdown("**Zeit-Bucket-Definitionen:**")
st.sidebar.text("""Night (21–5)
Morning Rush (6–9)
Mid-day (10–14)
Evening Rush (15–19)
Late Evening (20–21)""")

# shapefile: allow folder or .shp file
st.sidebar.markdown("---")
default_shp = os.path.join(os.getcwd(), "shape")  # <-- your folder with the shapefile
shp_path = st.sidebar.text_input("Shapefile-Ordner oder .shp-Datei", value=default_shp)
map_metric = st.sidebar.selectbox("Kartenmetrik", ["avg_tip", "sum_tip"], index=0)
map_hour = st.sidebar.selectbox("Karten-Stunde", ["All"] + [str(h) for h in hours], index=0)
min_trips_map = st.sidebar.number_input("Min. Fahrten je Zone (Map)", min_value=0, value=30, step=10)

# --------------------------
# View with time_bucket
# --------------------------
# Build time_bucket view (TEMP so it works in read-only)
con.execute("""
CREATE OR REPLACE TEMP VIEW trips_enriched AS
SELECT *,
  CASE
    WHEN (hour BETWEEN 21 AND 23) OR (hour BETWEEN 0 AND 5) THEN 'Night (21–5)'
    WHEN hour BETWEEN 6 AND 9  THEN 'Morning Rush (6–9)'
    WHEN hour BETWEEN 10 AND 14 THEN 'Mid-day (10–14)'
    WHEN hour BETWEEN 15 AND 19 THEN 'Evening Rush (15–19)'
    ELSE 'Late Evening (20–21)'
  END AS time_bucket
FROM trips;
""")


# --------------------------
# USE CASE 1 — Top tip rate
# --------------------------
st.header("Use Case 1 — Zonen & Stunden mit höchsten Trinkgeldern (Tip Rate)")

UC1 = con.execute(f"""
SELECT
  PULocationID,
  hour,
  COUNT(*) AS trips,
  AVG(tip) AS avg_tip,
  AVG(cost) AS avg_cost,
  AVG(tip / NULLIF(cost,0)) AS tip_rate
FROM trips
WHERE tip IS NOT NULL AND cost > 0
  AND hour IN ({",".join([str(h) for h in hour_filter])})
GROUP BY PULocationID, hour
HAVING trips >= 30
ORDER BY tip_rate DESC
LIMIT 20;
""").fetchdf()

st.dataframe(UC1, use_container_width=True)

if not UC1.empty:
    chart1 = (
        alt.Chart(UC1)
        .mark_bar()
        .encode(
            x=alt.X("PULocationID:O", title="Zone"),
            y=alt.Y("tip_rate:Q", title="Ø Tipp-Rate"),
            color=alt.Color("hour:O", title="Stunde"),
            tooltip=list(UC1.columns),
        )
        .properties(height=360)
    )
    st.altair_chart(chart1, use_container_width=True)


# --------------------------
# USE CASE 1 — Map (Tip Amount by Pickup Zone) — S
# --------------------------
st.header("Use Case 1 — Karte (Tip Amount by Pickup Zone) — statisch")

# UI extras for the static map
col_map_opts1, col_map_opts2, col_map_opts3 = st.columns(3)
with col_map_opts1:
    show_all_ids = st.checkbox("Alle LocationIDs anzeigen", value=False)
with col_map_opts2:
    top_n_labels = st.number_input("Top-N Zonen mit Wert beschriften", min_value=0, value=0, step=5)
with col_map_opts3:
    fig_size = st.slider("Figurgröße", 6, 14, 10)

def resolve_shapefile_path(path: str) -> str | None:
    """Accept a folder or a .shp path; return full path to .shp or None."""
    if os.path.isdir(path):
        for name in os.listdir(path):
            if name.lower().endswith(".shp"):
                return os.path.join(path, name)
        return None
    return path if os.path.exists(path) and path.lower().endswith(".shp") else None

shp_file_path = resolve_shapefile_path(shp_path)
if not shp_file_path:
    st.error(f"Shapefile nicht gefunden. Prüfe Pfad/Ordner: {shp_path}")
else:
    # choose metric
    if map_metric == "avg_tip":
        sel_metric = "AVG(tip) AS metric"
        legend_title = "Avg tip ($)"
    else:
        sel_metric = "SUM(tip) AS metric"
        legend_title = "Total tips ($)"

    # aggregate for map
    if map_hour == "All":
        df_map = con.execute(f"""
            SELECT PULocationID, COUNT(*) AS trips, {sel_metric}
            FROM trips
            WHERE tip IS NOT NULL
            GROUP BY PULocationID
            HAVING COUNT(*) >= {int(min_trips_map)}
            ORDER BY PULocationID;
        """).fetchdf()
    else:
        hval = int(map_hour)
        df_map = con.execute(f"""
            SELECT PULocationID, COUNT(*) AS trips, {sel_metric}
            FROM trips
            WHERE tip IS NOT NULL AND hour = {hval}
            GROUP BY PULocationID
            HAVING COUNT(*) >= {int(min_trips_map)}
            ORDER BY PULocationID;
        """).fetchdf()

    # read shapefile (as WKT for robustness) via DuckDB Spatial
    try:
        con.execute("INSTALL spatial;")
    except Exception:
        pass
    con.execute("LOAD spatial;")

    shp_path_fixed = shp_file_path.replace("\\", "/")
    zones = con.execute(f"""
        SELECT CAST("LocationID" AS INTEGER) AS LocationID,
               ST_AsText(geom) AS wkt
        FROM ST_Read('{shp_path_fixed}');
    """).fetchdf()

    # join
    df = zones.merge(df_map, left_on="LocationID", right_on="PULocationID", how="left")

    # WKT → shapely
    from shapely import from_wkt
    from shapely.geometry import Polygon as ShapelyPolygon, MultiPolygon

    df["geometry"] = df["wkt"].apply(lambda t: from_wkt(t) if t else None)

    # Build polygon patches
    import matplotlib.pyplot as plt
    import matplotlib as mpl
    from matplotlib.patches import Polygon as MplPolygon
    from matplotlib.collections import PatchCollection
    import numpy as np

    patches, values, centroids = [], [], []
    def add_poly(poly: ShapelyPolygon, v):
        if poly.is_empty:
            return
        x, y = poly.exterior.coords.xy
        xy = np.column_stack([x, y])
        patches.append(MplPolygon(xy))
        values.append(v)
        centroids.append(poly.centroid)

    for _, row in df.iterrows():
        geom, val = row["geometry"], row["metric"]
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
        # 5 quantile classes
        q = np.quantile(valid, [0, .2, .4, .6, .8, 1.0])
        def class_idx(v):
            if np.isnan(v): return -1
            # left-closed bins
            for i in range(5):
                if q[i] <= v <= q[i+1]:
                    return i
            return 4

        bin_idx = np.array([class_idx(v) for v in values_arr])
        norm = mpl.colors.Normalize(vmin=0, vmax=4)
        facecolors = [(0.85,0.85,0.85,1.0) if bi==-1 else cmap(norm(bi)) for bi in bin_idx]
    else:
        facecolors = [(0.85,0.85,0.85,1.0)] * len(patches)
        q = None

    pc = PatchCollection(patches, facecolor=facecolors, edgecolor="black", linewidths=0.35)
    ax.add_collection(pc)
    ax.set_aspect("equal", adjustable="datalim")
    ax.autoscale_view()
    ax.set_axis_off()

    # Labels
    if show_all_ids:
        # map patches back to df rows (approx via centroids in order they were added)
        idx = 0
        for _, row in df.iterrows():
            g = row["geometry"]
            if g is None: continue
            if isinstance(g, ShapelyPolygon):
                c = g.centroid
                ax.text(c.x, c.y, str(int(row["LocationID"])), ha="center", va="center", fontsize=6, color="black")
                idx += 1
            elif isinstance(g, MultiPolygon):
                # label once at multipolygon centroid
                c = g.centroid
                ax.text(c.x, c.y, str(int(row["LocationID"])), ha="center", va="center", fontsize=6, color="black")

    if top_n_labels and top_n_labels > 0:
        top = df.dropna(subset=["metric"]).sort_values("metric", ascending=False).head(int(top_n_labels))
        for _, row in top.iterrows():
            g = row["geometry"].centroid
            ax.annotate(f"{int(row['LocationID'])}\n{row['metric']:.2f}",
                        xy=(g.x, g.y), xytext=(2, 2),
                        textcoords="offset points", fontsize=8, weight="bold", color="black")

    title = f"{legend_title} by Pickup Zone"
    if map_hour != "All":
        title += f" — hour {map_hour}"
    ax.set_title(title)

    st.pyplot(fig, clear_figure=True)

    # Legend table
    if valid.size > 0:
        st.markdown(f"**Legend: {legend_title} (quantiles)**")
        leg = pd.DataFrame({
            "range": [f"{q[i]:.2f} – {q[i+1]:.2f}" for i in range(5)],
            "color": ["lightest → darkest (OrRd)"][0:1]  # simple note; choropleth shows ramp
        })
        st.table(leg)

# --------------------------
# USE CASE 2 — Peak prices per hour
# --------------------------
st.header("Use Case 2 — Peak-Preise nach Stunde")

UC2 = con.execute("""
SELECT
  hour,
  COUNT(*) AS trips,
  AVG(cost / NULLIF(distance,0)) AS price_per_mile,
  AVG(cost) AS avg_cost
FROM trips
WHERE distance > 0 AND cost > 0
GROUP BY hour
ORDER BY hour;
""").fetchdf()

chart2 = (
    alt.Chart(UC2)
    .mark_line(point=True)
    .encode(
        x=alt.X("hour:O", title="Stunde (0–23)"),
        y=alt.Y("price_per_mile:Q", title="Preis pro Meile"),
        tooltip=list(UC2.columns),
    )
    .properties(height=360)
)
st.altair_chart(chart2, use_container_width=True)
st.dataframe(UC2, use_container_width=True)

# --------------------------
# USE CASE 3 — Price per mile by time bucket
# --------------------------
st.header("Use Case 2b — Preis pro Meile nach Zeit-Bucket")

UC3 = con.execute("""
SELECT
  time_bucket,
  COUNT(*) AS trips,
  AVG(cost / NULLIF(distance,0)) AS price_per_mile
FROM trips_enriched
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
        x=alt.X("time_bucket:N", title="Zeit-Bucket"),
        y=alt.Y("price_per_mile:Q", title="Ø Preis pro Meile"),
        tooltip=list(UC3.columns),
    )
    .properties(height=360)
)
st.altair_chart(chart3, use_container_width=True)
st.dataframe(UC3, use_container_width=True)



# --------------------------
# Footer
# --------------------------
st.markdown("---")
st.caption("Taxi Dashboard — powered by DuckDB & Streamlit 🚕")
