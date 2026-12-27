
import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    page_icon="🌙",
    layout="wide"
)

DATA_URL = "https://raw.githubusercontent.com/swathikareddy9885/Zippto-Night-Owl-dataset/main/orders.csv"

st.title("🌙 Zippto Night Owl Analytics")
st.subheader("Are late-night orders making or losing money?")
st.caption("Business performance analysis | Night: 12 AM–4 AM IST")

@st.cache_data
def load_data():
    df = pd.read_csv(DATA_URL)
    df = df.drop_duplicates()

    df["city"] = df["city"].astype(str).str.strip().str.title()

    city_map = {
        "Bombay": "Mumbai",
        "Blr": "Bengaluru",
        "Bangalore": "Bengaluru",
        "Gurgaon": "Gurugram",
        "Hyd": "Hyderabad"
    }
    df["city"] = df["city"].replace(city_map)

    df["created_at"] = pd.to_datetime(
        df["created_at"],
        format="mixed",
        utc=True,
        errors="coerce"
    )

    df["created_at_ist"] = (
        df["created_at"].dt.tz_convert("Asia/Kolkata")
    )

    df["hour"] = df["created_at_ist"].dt.hour

    df["time_period"] = np.where(
        df["hour"].between(0, 3),
        "Night",
        "Day"
    )

    df["status"] = df["status"].astype(str).str.upper()

    return df


try:
    orders = load_data()
except Exception as error:
    st.error(f"Dataset loading error: {error}")
    st.stop()

# Remove test orders
orders = orders[
    ~orders["is_test"].astype(str).str.lower().isin(
        ["true", "1", "yes"]
    )
].copy()

# Sidebar filters
st.sidebar.header("Dashboard Filters")

cities = ["All"] + sorted(orders["city"].dropna().unique().tolist())

selected_city = st.sidebar.selectbox(
    "Choose City",
    cities
)

selected_period = st.sidebar.selectbox(
    "Choose Time Period",
    ["All", "Night", "Day"]
)

filtered = orders.copy()

if selected_city != "All":
    filtered = filtered[filtered["city"] == selected_city]

if selected_period != "All":
    filtered = filtered[
        filtered["time_period"] == selected_period
    ]

# Delivered orders
delivered = filtered[
    filtered["status"] == "DELIVERED"
].copy()

night = delivered[
    delivered["time_period"] == "Night"
]

day = delivered[
    delivered["time_period"] == "Day"
]

# KPI section
st.header("📊 Key Performance Indicators")

total_orders = len(delivered)
total_gmv = delivered["gmv"].sum()
average_gmv = delivered["gmv"].mean()
night_share = (
    len(night) / len(delivered) * 100
    if len(delivered) else 0
)

c1, c2, c3, c4 = st.columns(4)

c1.metric("Delivered Orders", f"{total_orders:,}")
c2.metric("Total GMV", f"₹{total_gmv:,.2f}")
c3.metric("Average GMV / Order", f"₹{average_gmv:,.2f}")
c4.metric("Night Order Share", f"{night_share:.2f}%")

st.divider()

# Night versus Day
st.header("🌙 Night vs ☀️ Day Performance")

comparison = pd.DataFrame({
    "Orders": [
        len(night),
        len(day)
    ],
    "Average GMV": [
        night["gmv"].mean(),
        day["gmv"].mean()
    ]
}, index=["Night", "Day"])

left, right = st.columns(2)

with left:
    st.subheader("Order Volume")
    st.bar_chart(comparison["Orders"])

with right:
    st.subheader("Average GMV per Order")
    st.bar_chart(comparison["Average GMV"])

# City performance
st.header("🏙️ City-wise Performance")

city_gmv = (
    delivered.groupby("city")["gmv"]
    .sum()
    .sort_values(ascending=False)
)

st.bar_chart(city_gmv)

st.dataframe(
    delivered.groupby("city").agg(
        Delivered_Orders=("order_id", "count"),
        Total_GMV=("gmv", "sum"),
        Average_GMV=("gmv", "mean")
    ).round(2),
    use_container_width=True
)

# On-time delivery
st.header("🚴 Delivery Performance")

required_columns = [
    "delivered_minutes",
    "promised_minutes"
]

if all(col in delivered.columns for col in required_columns):

    valid = delivered.dropna(
        subset=required_columns
    ).copy()

    valid["on_time"] = (
        valid["delivered_minutes"]
        <= valid["promised_minutes"]
    )

    on_time = (
        valid.groupby("time_period")["on_time"]
        .mean() * 100
    )

    st.subheader("On-time Delivery Rate (%)")
    st.bar_chart(on_time)

# Refund analysis
st.header("💸 Refund Analysis")

refunds = filtered[
    filtered["status"] == "REFUNDED"
]

refund_rates = (
    filtered.assign(
        refunded=filtered["status"].eq("REFUNDED")
    )
    .groupby("time_period")["refunded"]
    .mean() * 100
)

st.subheader("Refund Rate by Time Period (%)")
st.bar_chart(refund_rates)

r1, r2 = st.columns(2)
r1.metric("Refunded Orders", f"{len(refunds):,}")
r2.metric(
    "Overall Refund Rate",
    f"{len(refunds) / len(filtered) * 100:.2f}%"
    if len(filtered) else "0%"
)

# Customer repeat analysis
st.header("👥 Customer Repeat Analysis")

if "customer_id" in delivered.columns:

    customer_orders = (
        delivered.groupby("customer_id")
        .size()
        .reset_index(name="order_count")
    )

    repeat_customers = customer_orders[
        customer_orders["order_count"] > 1
    ]

    repeat_rate = (
        len(repeat_customers) / len(customer_orders) * 100
        if len(customer_orders) else 0
    )

    st.metric(
        "Overall Repeat Customer Rate",
        f"{repeat_rate:.2f}%"
    )

    st.caption(
        "This is the overall repeat customer rate, "
        "not a night-specific repeat rate."
    )

# Experiment analysis
st.header("🧪 Free Delivery Experiment")

st.info(
    "Experiment results require the experiment_assignment.csv "
    "file. They are not calculated from the orders file alone."
)

# Data preview
st.header("📋 Data Preview")

st.dataframe(
    filtered.head(100),
    use_container_width=True
)

st.success("Dashboard loaded successfully.")

st.caption(
    "Source: Zippto Night Owl dataset | "
    "Currency: INR | Time zone: IST"
)
