import streamlit as st
import pandas as pd

st.set_page_config(
    page_title="Zippto Night Owl Dashboard",
    page_icon="🌙",
    layout="wide"
)

st.title("🌙 Zippto Night Owl")
st.subheader("Are late-night orders making or losing money?")

st.write("Analysis of Zippto grocery delivery orders.")

uploaded_file = st.file_uploader("Upload orders CSV", type=["csv"])

if uploaded_file is not None:
    df = pd.read_csv(uploaded_file)

    df = df.drop_duplicates()
    df["created_at"] = pd.to_datetime(
        df["created_at"], format="mixed", utc=True, errors="coerce"
    )
    df["created_at_ist"] = df["created_at"].dt.tz_convert("Asia/Kolkata")
    df["city"] = df["city"].str.strip().str.title()

    city_mapping = {
        "Bombay": "Mumbai",
        "Blr": "Bengaluru",
        "Bangalore": "Bengaluru",
        "Gurgaon": "Gurugram",
        "Hyd": "Hyderabad"
    }
    df["city"] = df["city"].replace(city_mapping)

    df["hour"] = df["created_at_ist"].dt.hour
    df["time_period"] = "Day"
    df.loc[df["hour"].between(0, 3), "time_period"] = "Night"

    delivered = df[
        (df["status"] == "DELIVERED") &
        (~df["is_test"])
    ].copy()

    st.sidebar.header("Filters")
    cities = st.sidebar.multiselect(
        "Select cities",
        sorted(delivered["city"].dropna().unique()),
        default=sorted(delivered["city"].dropna().unique())
    )

    periods = st.sidebar.multiselect(
        "Select time period",
        ["Day", "Night"],
        default=["Day", "Night"]
    )

    filtered = delivered[
        delivered["city"].isin(cities) &
        delivered["time_period"].isin(periods)
    ]

    st.subheader("Key Performance Indicators")

    c1, c2, c3 = st.columns(3)
    c1.metric("Delivered Orders", f"{len(filtered):,}")
    c2.metric("Total GMV", f"₹{filtered['gmv'].sum():,.2f}")
    c3.metric("Average GMV", f"₹{filtered['gmv'].mean():,.2f}")

    st.subheader("Orders by Time Period")
    st.bar_chart(filtered["time_period"].value_counts())

    st.subheader("GMV by City")
    st.bar_chart(filtered.groupby("city")["gmv"].sum())

    st.subheader("Average GMV: Night vs Day")
    st.bar_chart(filtered.groupby("time_period")["gmv"].mean())

    st.subheader("On-Time Delivery")

    filtered["on_time"] = (
        filtered["delivered_minutes"] <= filtered["promised_minutes"]
    )

    on_time = filtered.groupby("time_period")["on_time"].mean() * 100
    st.bar_chart(on_time)

    st.subheader("Data Preview")
    st.dataframe(filtered.head(100), use_container_width=True)

else:
    st.info("Please upload your orders.csv file to view the dashboard.")
