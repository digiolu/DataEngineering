# import streamlit as st
# from src.usecases.frequent_routes import get_frequent_routes

# st.set_page_config(page_title="Frequent Routes", page_icon="🚕")
# st.title("🚕 Most Frequent Taxi Routes")

# min_distance = st.slider("Minimum trip distance (miles)", 0, 10, 0)

# @st.cache_data
# def load_data(min_distance):
#     return get_frequent_routes(min_distance)

# data = load_data(min_distance)

# if not data:
#     st.warning("No routes found.")
# else:
#     puloc, doloc, count, avgdist = zip(*data)
#     st.subheader("All Route Aggregations (no data loss)")
#     st.dataframe(
#         list(zip(puloc, doloc, count, avgdist)),
#         columns=["PULocationID", "DOLocationID", "Trip Count", "Avg Distance (miles)"],
#         use_container_width=True,
#         height=600
#     )
#     st.caption("All routes are shown (aggregated).")


# src/dashboards/frequent_routes_app.py
import streamlit as st
import pandas as pd
from src.usecases.frequent_routes import get_frequent_routes

st.set_page_config(page_title="Frequent Routes", page_icon="🚕")
st.title("🚕 Most Frequent Taxi Routes")

min_distance = st.slider("Minimum trip distance (miles)", 0, 10, 0)

@st.cache_data
def load_data(min_distance):
    return get_frequent_routes(min_distance)

data = load_data(min_distance)

if not data:
    st.warning("No routes found.")
else:
    df = pd.DataFrame(data, columns=["PULocationID", "DOLocationID", "Trip Count", "Avg Distance (miles)"])
    
    st.subheader("All Route Aggregations (no data loss)")
    st.dataframe(df, use_container_width=True, height=600)
    
    st.caption("All routes are shown (aggregated).")
