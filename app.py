
import streamlit as st
import pandas as pd
import numpy as np
import io
import zipfile
import requests

st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon="🌙",
    layout="wide"
)

ZIP_URL = "https://raw.githubusercontent.com/swathikareddy9885/Zippto-Night-Owl-dataset/main/1797833337810-zippto_night_owl_v1.1%20%281%29.zip"

@st.cache_data
def load_data():
    response = requests.get(ZIP_URL, timeout=120)
    response.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        files = [
            name for name in archive.namelist()
            if name.lower().endswith("orders.csv")
        ]

        if not files:
            raise ValueError("orders.csv not found inside ZIP file")

        df = pd.read_csv(archive.open(files[0]))

    return df

st.title("🌙 Zippto Night Owl Analytics")
st.subheader("Are late-night orders making or losing money?")
st.write("Business performance | Night: 12 AM–4 AM IST")

try:
    orders = load_data()
except Exception as e:
    st.error(f"Dataset loading failed: {e}")
    st.stop()

st.success(f"Dataset loaded: {len(orders):,} raw rows")

orders = orders.drop_duplicates().copy()

orders["city"] = orders["city"].astype(str).str.strip().str.title()

city_map = {
    "Bombay": "Mumbai",
    "Blr": "Bengaluru",
    "Bangalore": "Bengaluru",
    "Gurgaon": "Gurugram",
    "Hyd": "Hyderabad"
}
orders["city"] = orders["city"].replace(city_map)

orders["created_at"] = pd.to_datetime(
    orders["created_at"],
    format="mixed",
    utc=True,
    errors="coerce"
)

orders["created_at_ist"] = orders["created_at"].dt.tz_convert(
    "Asia/Kolkata"
)

orders["hour"] = orders["created_at_ist"].dt.hour

orders["time_period"] = np.where(
    orders["hour"].between(0, 3),
    "Night",
    "Day"
)

orders["status"] = orders["status"].astype(str).str.upper()

orders = orders[
    ~orders["is_test"].astype(str).str.lower().isin(
        ["true", "1", "yes"]
    )
].copy()

st.sidebar.header("Dashboard Filters")

cities = ["All"] + sorted(orders["city"].dropna().unique().tolist())

selected_city = st.sidebar.selectbox("Select City", cities)
selected_period = st.sidebar.selectbox(
    "Select Period", ["All", "Night", "Day"]
)

filtered = orders.copy()

if selected_city != "All":
    filtered = filtered[filtered["city"] == selected_city]

if selected_period != "All":
    filtered = filtered[
        filtered["time_period"] == selected_period
    ]

delivered = filtered[
    filtered["status"] == "DELIVERED"
].copy()

night = delivered[delivered["time_period"] == "Night"]
day = delivered[delivered["time_period"] == "Day"]

st.header("📊 Key Performance Indicators")

night_share = (
    len(night) / len(delivered) * 100
    if len(delivered) else 0
)

c1, c2, c3, c4 = st.columns(4)

c1.metric("Delivered Orders", f"{len(delivered):,}")
c2.metric("Total GMV", f"₹{delivered['gmv'].sum():,.2f}")
c3.metric(
    "Average GMV / Order",
    f"₹{delivered['gmv'].mean():,.2f}"
    if len(delivered) else "₹0"
)
c4.metric("Night Order Share", f"{night_share:.2f}%")

st.divider()

left, right = st.columns(2)

with left:
    st.subheader("Orders: Night vs Day")
    st.bar_chart(delivered["time_period"].value_counts())

with right:
    st.subheader("Average GMV: Night vs Day")
    st.bar_chart(delivered.groupby("time_period")["gmv"].mean())

st.header("🏙️ City-wise GMV")
st.bar_chart(
    delivered.groupby("city")["gmv"].sum().sort_values(
        ascending=False
    )
)

st.header("🚴 On-time Delivery")

valid = delivered.dropna(
    subset=["delivered_minutes", "promised_minutes"]
).copy()

if len(valid):
    valid["on_time"] = (
        valid["delivered_minutes"] <= valid["promised_minutes"]
    )
    on_time = valid.groupby("time_period")["on_time"].mean() * 100
    st.bar_chart(on_time)
else:
    st.info("No valid delivery-time records available.")

st.header("💸 Refund Analysis")

refund_rates = (
    filtered.assign(
        refunded=filtered["status"].eq("REFUNDED")
    )
    .groupby("time_period")["refunded"].mean() * 100
)

st.bar_chart(refund_rates)

st.metric(
    "Refunded Orders",
    f"{(filtered['status'] == 'REFUNDED').sum():,}"
)

st.header("👥 Customer Repeat Analysis")

customer_counts = delivered.groupby("customer_id").size()
repeat_rate = (
    (customer_counts > 1).mean() * 100
    if len(customer_counts) else 0
)

st.metric("Overall Repeat Customer Rate", f"{repeat_rate:.2f}%")

st.header("📋 Data Preview")
st.dataframe(filtered.head(100), use_container_width=True)

st.caption("Source: Zippto Night Owl dataset | Currency: INR")
