# import datetime
# import streamlit as st
# from src.usecases.avg_trip_duration import get_avg_trip_duration

# st.set_page_config(page_title="Average Trip Duration", page_icon="⏱️")
# st.title("⏱️ Average Trip Duration Analysis")

# # Set default dates
# default_start = datetime.date(2015, 1, 1)
# default_end = datetime.date.today()

# col1, col2 = st.columns(2)
# with col1:
#     start_date = st.date_input("Start Date (optional)", value=default_start)
# with col2:
#     end_date = st.date_input("End Date (optional)", value=default_end)

# @st.cache_data
# def load_data(start_date, end_date):
#     return get_avg_trip_duration(start_date, end_date)

# data = load_data(start_date, end_date)

# if not data:
#     st.warning("No data found.")
# else:
#     dates, durations, distances = zip(*data)
#     st.subheader("Average Trip Duration (Minutes)")
#     st.line_chart(dict(zip(dates, durations)))
#     st.subheader("Average Trip Distance (Miles)")
#     st.line_chart(dict(zip(dates, distances)))
#     st.caption("Query runs directly on DuckDB. No data loss, no sampling.")


# src/dashboards/avg_trip_duration_app.py
import datetime
import streamlit as st
import pandas as pd
from src.usecases.avg_trip_duration import get_avg_trip_duration

st.set_page_config(page_title="Average Trip Duration", page_icon="⏱️")
st.title("⏱️ Average Trip Duration Analysis")

# Default dates
default_start = datetime.date(2015, 1, 1)
default_end = datetime.date.today()

col1, col2 = st.columns(2)
with col1:
    start_date = st.date_input("Start Date (optional)", value=default_start)
with col2:
    end_date = st.date_input("End Date (optional)", value=default_end)

@st.cache_data
def load_data(start_date, end_date):
    return get_avg_trip_duration(start_date, end_date)

data = load_data(start_date, end_date)

if not data:
    st.warning("No data found.")
else:
    df = pd.DataFrame(data, columns=["trip_date", "avg_trip_duration_min", "avg_trip_distance_miles"])
    
    st.subheader("Average Trip Duration (Minutes)")
    st.line_chart(df.set_index("trip_date")["avg_trip_duration_min"])
    
    st.subheader("Average Trip Distance (Miles)")
    st.line_chart(df.set_index("trip_date")["avg_trip_distance_miles"])
    
    st.caption("Query runs directly on DuckDB. All data included.")
