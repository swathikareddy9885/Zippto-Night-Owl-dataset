
import streamlit as st
import pandas as pd
import numpy as np
import io
import zipfile
import requests
import json
import re

# --------------------------------------------------
# PAGE SETTINGS
# --------------------------------------------------
st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    page_icon="🌙",
    layout="wide"
)

st.title("🌙 Zippto Night Owl Analytics")
st.subheader("Are late-night orders making or losing money?")
st.caption("Business performance | Night: 12 AM–4 AM IST")

ZIP_URL = (
    "https://raw.githubusercontent.com/swathikareddy9885/"
    "Zippto-Night-Owl-dataset/main/"
    "1797833337810-zippto_night_owl_v1.1%20%281%29.zip"
)

LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
NIGHT_STORE_COST = 2300
PACKAGING_COST = 7
GROSS_MARGIN = 0.22


# --------------------------------------------------
# LOAD ALL FILES FROM THE ZIP
# --------------------------------------------------
@st.cache_data(show_spinner="Loading the full Zippto dataset...")
def load_files():
    response = requests.get(ZIP_URL, timeout=180)
    response.raise_for_status()

    data = {}

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for filename in archive.namelist():
            lower_name = filename.lower()

            if lower_name.endswith(".csv"):
                key = lower_name.split("/")[-1]
                data[key] = pd.read_csv(archive.open(filename))

            elif lower_name.endswith(".json"):
                key = lower_name.split("/")[-1]
                data[key] = json.load(archive.open(filename))

    if "orders.csv" not in data:
        raise ValueError("orders.csv was not found inside the ZIP file.")

    return data


try:
    files = load_files()
    orders_raw = files["orders.csv"].copy()
except Exception as error:
    st.error(f"Unable to load the dataset: {error}")
    st.stop()


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------
def find_column(df, possible_names):
    """Find a column without depending on capitalization."""
    lookup = {str(col).strip().lower(): col for col in df.columns}

    for name in possible_names:
        if name.lower() in lookup:
            return lookup[name.lower()]

    return None


def clean_city(value):
    if pd.isna(value):
        return "Unknown"

    value = str(value).strip().lower()

    city_map = {
        "bangalore": "Bengaluru",
        "bengaluru": "Bengaluru",
        "blr": "Bengaluru",
        "bombay": "Mumbai",
        "mumbai": "Mumbai",
        "gurgaon": "Gurugram",
        "gurugram": "Gurugram",
        "hyderabad": "Hyderabad",
        "hyd": "Hyderabad"
    }

    return city_map.get(value, value.title())


def to_number(series):
    return pd.to_numeric(series, errors="coerce").fillna(0)


def is_true(series):
    return (
        series.astype(str).str.strip().str.lower()
        .isin(["true", "1", "yes", "y"])
    )


def money(value):
    return f"₹{value:,.2f}"


# --------------------------------------------------
# CLEAN ORDER DATA
# --------------------------------------------------
orders = orders_raw.copy()
raw_row_count = len(orders_raw)

required_columns = [
    "order_id", "customer_id", "city", "created_at",
    "status", "gmv", "discount", "delivery_fee",
    "promised_minutes", "delivered_minutes", "is_test"
]

missing = [col for col in required_columns if col not in orders.columns]

if missing:
    st.error("Required columns are missing from orders.csv:")
    st.write(missing)
    st.write("Available columns:", list(orders.columns))
    st.stop()

# Count exact duplicate rows before removing them.
exact_duplicate_count = int(orders.duplicated().sum())
orders = orders.drop_duplicates().copy()

# Identify timestamps that explicitly contain a timezone.
raw_time = orders["created_at"].astype(str).str.strip()

has_timezone = raw_time.str.contains(
    r"(Z|[+-]\d{2}:?\d{2})$",
    case=False,
    regex=True,
    na=False
)

# Parse explicit timezone timestamps as UTC, then convert to IST.
orders["created_at_ist"] = pd.Series(
    pd.NaT,
    index=orders.index,
    dtype="datetime64[ns, Asia/Kolkata]"
)

orders.loc[has_timezone, "created_at_ist"] = (
    pd.to_datetime(
        raw_time[has_timezone],
        format="mixed",
        utc=True,
        errors="coerce"
    ).dt.tz_convert("Asia/Kolkata")
)

# Timestamps without timezone information are treated as IST.
orders.loc[~has_timezone, "created_at_ist"] = (
    pd.to_datetime(
        raw_time[~has_timezone],
        format="mixed",
        errors="coerce"
    ).dt.tz_localize("Asia/Kolkata")
)

utc_stamped_rows = int(has_timezone.sum())

orders["city"] = orders["city"].apply(clean_city)

for col in ["gmv", "discount", "delivery_fee",
            "promised_minutes", "delivered_minutes"]:
    orders[col] = to_number(orders[col])

orders["is_test_clean"] = is_true(orders["is_test"])

orders["status_clean"] = (
    orders["status"].astype(str).str.strip().str.lower()
)

# Remove test orders and rows without a valid timestamp.
orders = orders[
    (~orders["is_test_clean"]) &
    (orders["created_at_ist"].notna())
].copy()

# Identify refund rows. Refund rows may have negative GMV or refund status.
refund_status = orders["status_clean"].str.contains(
    "refund", na=False
)

refund_rows = orders[
    (orders["gmv"] < 0) | refund_status
].copy()

# Delivered order rows are kept separate from refund rows.
order_rows = orders[
    (orders["gmv"] >= 0) & (~refund_status)
].copy()

delivered = order_rows[
    order_rows["status_clean"].isin(
        ["delivered", "complete", "completed"]
    )
].copy()

# Remove duplicate order IDs from delivered orders.
duplicate_order_rows = int(
    delivered.duplicated(subset=["order_id"], keep="first").sum()
)

delivered = delivered.drop_duplicates(
    subset=["order_id"],
    keep="first"
).copy()

# Identify refunds by order ID, then aggregate their absolute amounts.
refund_rows["refund_amount"] = refund_rows["gmv"].abs()

refund_by_order = (
    refund_rows.groupby("order_id")["refund_amount"]
    .sum()
    .reset_index()
)

delivered = delivered.merge(
    refund_by_order,
    on="order_id",
    how="left"
)

delivered["refund_amount"] = (
    delivered["refund_amount"].fillna(0)
)

# --------------------------------------------------
# TIME PERIOD AND NIGHT / DAY FLAGS
# --------------------------------------------------
delivered["order_date"] = delivered["created_at_ist"].dt.date
delivered["hour"] = delivered["created_at_ist"].dt.hour

delivered["is_night"] = delivered["hour"].between(0, 3)

since_launch = delivered[
    delivered["created_at_ist"] >= LAUNCH_DATE
].copy()

if since_launch.empty:
    st.error("No delivered orders were found after the launch date.")
    st.stop()

# --------------------------------------------------
# LOAD STORE AND COST FILES
# --------------------------------------------------
stores = files.get("stores.csv", pd.DataFrame())
rider_costs = files.get("cost_rider_by_hour.csv", pd.DataFrame())
experiment = files.get("experiment_assignment.csv", pd.DataFrame())

if stores.empty:
    st.error("stores.csv is missing or empty in the ZIP file.")
    st.stop()

store_id_col = find_column(stores, ["store_id"])
store_city_col = find_column(stores, ["city"])
night_enabled_col = find_column(stores, ["night_enabled"])

if not all([store_id_col, store_city_col, night_enabled_col]):
    st.error("Could not identify the required columns in stores.csv.")
    st.write("Available columns:", list(stores.columns))
    st.stop()

stores = stores.copy()
stores["city_clean"] = stores[store_city_col].apply(clean_city)
stores["night_enabled_clean"] = is_true(stores[night_enabled_col])

# Rider cost by hour.
if not rider_costs.empty:
    hour_col = find_column(rider_costs, ["hour"])
    rider_cost_col = find_column(
        rider_costs,
        ["rider_cost_per_order", "cost_per_order"]
    )
else:
    hour_col = None
    rider_cost_col = None

if hour_col and rider_cost_col:
    rider_costs[hour_col] = to_number(rider_costs[hour_col])
    rider_costs[rider_cost_col] = to_number(rider_costs[rider_cost_col])

    rider_cost_map = dict(
        zip(rider_costs[hour_col], rider_costs[rider_cost_col])
    )
else:
    rider_cost_map = {}

# Fallback values from the assignment cost sheet.
def rider_cost_for_hour(hour):
    if hour in rider_cost_map:
        return float(rider_cost_map[hour])
    if 0 <= hour <= 3:
        return 58
    if 4 <= hour <= 5 or 22 <= hour <= 23:
        return 42
    return 34


# --------------------------------------------------
# CONTRIBUTION MARGIN CALCULATION
# --------------------------------------------------
def add_order_costs(df):
    df = df.copy()

    df["rider_cost"] = df["hour"].apply(rider_cost_for_hour)

    # Net revenue = 22% of (GMV - discount) + delivery fee.
    df["net_revenue"] = (
        GROSS_MARGIN *
        (df["gmv"] - df["discount"]) +
        df["delivery_fee"]
    )

    df["variable_cost"] = (
        df["rider_cost"] + PACKAGING_COST
    )

    df["contribution_before_store_cost"] = (
        df["net_revenue"] - df["variable_cost"]
    )

    return df


since_launch = add_order_costs(since_launch)
delivered = add_order_costs(delivered)

night_orders = since_launch[since_launch["is_night"]].copy()
day_orders = since_launch[~since_launch["is_night"]].copy()

# Count all calendar nights from launch through the last data date.
last_date = since_launch["created_at_ist"].max().date()
number_of_nights = (
    pd.Timestamp(last_date) -
    pd.Timestamp("2026-09-28")
).days + 1

enabled_stores = stores[stores["night_enabled_clean"]].copy()
total_enabled_store_nights = len(enabled_stores) * number_of_nights
total_fixed_night_cost = (
    total_enabled_store_nights * NIGHT_STORE_COST
)

night_cm_total = (
    night_orders["contribution_before_store_cost"].sum()
    - total_fixed_night_cost
)

night_cm_per_order = (
    night_cm_total / len(night_orders)
    if len(night_orders) else np.nan
)

day_cm_total = day_orders["contribution_before_store_cost"].sum()

day_cm_per_order = (
    day_cm_total / len(day_orders)
    if len(day_orders) else np.nan
)

# --------------------------------------------------
# MAIN KPIs
# --------------------------------------------------
total_delivered = len(delivered)
launch_delivered = len(since_launch)

total_gmv = delivered["gmv"].sum()
average_gmv = delivered["gmv"].mean()

night_share = (
    len(night_orders) / launch_delivered * 100
    if launch_delivered else 0
)

night_avg_gmv = night_orders["gmv"].mean()
day_avg_gmv = day_orders["gmv"].mean()

night_on_time = (
    (night_orders["delivered_minutes"] <=
     night_orders["promised_minutes"]).mean() * 100
    if len(night_orders) else np.nan
)

day_on_time = (
    (day_orders["delivered_minutes"] <=
     day_orders["promised_minutes"]).mean() * 100
    if len(day_orders) else np.nan
)

# --------------------------------------------------
# REFUND RATE
# --------------------------------------------------
night_refunds = night_orders["refund_amount"].sum()
day_refunds = day_orders["refund_amount"].sum()

night_gmv = night_orders["gmv"].sum()
day_gmv = day_orders["gmv"].sum()

night_refund_rate = (
    night_refunds / night_gmv * 100 if night_gmv else 0
)

day_refund_rate = (
    day_refunds / day_gmv * 100 if day_gmv else 0
)

# --------------------------------------------------
# NIGHT REPEAT RATE
# --------------------------------------------------
night_customer_counts = (
    night_orders.groupby("customer_id")["order_id"].nunique()
)

customers_with_night_order = len(night_customer_counts)
repeat_night_customers = int((night_customer_counts >= 2).sum())

night_repeat_rate = (
    repeat_night_customers / customers_with_night_order * 100
    if customers_with_night_order else 0
)

# --------------------------------------------------
# CITY-WISE NET GMV AND NIGHT CONTRIBUTION
# --------------------------------------------------
city_gmv = (
    since_launch.groupby("city")
    .agg(
        gross_gmv=("gmv", "sum"),
        refunds=("refund_amount", "sum"),
        orders=("order_id", "nunique")
    )
    .reset_index()
)

city_gmv["net_gmv"] = (
    city_gmv["gross_gmv"] - city_gmv["refunds"]
)

city_gmv = city_gmv.sort_values(
    "net_gmv", ascending=False
)

city_night = (
    night_orders.groupby("city")
    .agg(
        night_orders=("order_id", "nunique"),
        contribution_before_store_cost=(
            "contribution_before_store_cost", "sum"
        )
    )
    .reset_index()
)

enabled_by_city = (
    enabled_stores.groupby("city_clean")[store_id_col]
    .nunique()
    .to_dict()
)

city_night["enabled_stores"] = (
    city_night["city"].map(enabled_by_city).fillna(0)
)

city_night["fixed_store_cost"] = (
    city_night["enabled_stores"] *
    number_of_nights *
    NIGHT_STORE_COST
)

city_night["night_contribution"] = (
    city_night["contribution_before_store_cost"] -
    city_night["fixed_store_cost"]
)

city_night["cm_per_night_order"] = (
    city_night["night_contribution"] /
    city_night["night_orders"].replace(0, np.nan)
)

city_night = city_night.sort_values(
    "cm_per_night_order", ascending=True
)

# --------------------------------------------------
# EXPERIMENT ANALYSIS
# --------------------------------------------------
experiment_result = pd.DataFrame()
experiment_message = None

if not experiment.empty:
    exp_user_col = find_column(
        experiment,
        ["customer_id", "user_id", "assigned_user_id"]
    )

    exp_group_col = find_column(
        experiment,
        ["variant", "experiment_group", "group",
         "treatment", "assignment", "arm"]
    )

    if exp_user_col and exp_group_col:
        exp = experiment[[exp_user_col, exp_group_col]].copy()
        exp.columns = ["customer_id", "experiment_group"]

        exp["experiment_group"] = (
            exp["experiment_group"].astype(str).str.strip().str.lower()
        )

        night_counts = (
            night_orders.groupby("customer_id")["order_id"]
            .nunique()
            .reset_index(name="night_orders")
        )

        exp = exp.merge(
            night_counts,
            on="customer_id",
            how="left"
        )

        exp["night_orders"] = exp["night_orders"].fillna(0)

        experiment_result = (
            exp.groupby("experiment_group")
            .agg(
                assigned_users=("customer_id", "nunique"),
                night_orders=("night_orders", "sum")
            )
            .reset_index()
        )

        experiment_result["night_orders_per_user"] = (
            experiment_result["night_orders"] /
            experiment_result["assigned_users"].replace(0, np.nan)
        )
    else:
        experiment_message = (
            "Experiment columns could not be identified. "
            f"Available columns: {list(experiment.columns)}"
        )
else:
    experiment_message = "experiment_assignment.csv was not found."


# --------------------------------------------------
# DASHBOARD DISPLAY
# --------------------------------------------------
st.success(f"Full dataset loaded: {raw_row_count:,} raw rows")

st.caption(
    f"Analysis period since launch: 28 Sep 2026 to {last_date}"
)

st.markdown("## 📊 Key Performance Indicators")

c1, c2, c3, c4 = st.columns(4)

c1.metric("Delivered Orders", f"{total_delivered:,}")
c2.metric("Total GMV", money(total_gmv))
c3.metric("Average GMV / Order", money(average_gmv))
c4.metric("Night Order Share", f"{night_share:.2f}%")

st.divider()

# --------------------------------------------------
# QUESTION 1
# --------------------------------------------------
st.markdown("## 1. Delivered orders after cleaning")
st.metric("Delivered orders across all 16 weeks", f"{total_delivered:,}")

# --------------------------------------------------
# QUESTION 2
# --------------------------------------------------
st.markdown("## 2. Net GMV by city since launch")
st.caption("Net GMV = delivered-order GMV minus linked refunds.")

st.dataframe(
    city_gmv[["city", "gross_gmv", "refunds", "net_gmv", "orders"]]
    .style.format({
        "gross_gmv": "₹{:,.2f}",
        "refunds": "₹{:,.2f}",
        "net_gmv": "₹{:,.2f}"
    }),
    use_container_width=True
)

# --------------------------------------------------
# QUESTION 3
# --------------------------------------------------
st.markdown("## 3. Night order share since launch")
st.metric("Night order share", f"{night_share:.2f}%")

# --------------------------------------------------
# QUESTION 4
# --------------------------------------------------
st.markdown("## 4. Average GMV per order: night vs day")

a, b = st.columns(2)
a.metric("Night average GMV", money(night_avg_gmv))
b.metric("Day average GMV", money(day_avg_gmv))

avg_chart = pd.DataFrame({
    "Period": ["Night", "Day"],
    "Average GMV": [night_avg_gmv, day_avg_gmv]
}).set_index("Period")

st.bar_chart(avg_chart)

# --------------------------------------------------
# QUESTION 5
# --------------------------------------------------
st.markdown("## 5. On-time delivery: night vs day")

a, b = st.columns(2)
a.metric("Night on-time rate", f"{night_on_time:.2f}%")
b.metric("Day on-time rate", f"{day_on_time:.2f}%")

ontime_chart = pd.DataFrame({
    "Period": ["Night", "Day"],
    "On-time delivery (%)": [night_on_time, day_on_time]
}).set_index("Period")

st.bar_chart(ontime_chart)

# --------------------------------------------------
# QUESTION 6
# --------------------------------------------------
st.markdown("## 6. Contribution margin per order")

st.write(
    "Net revenue = 22% × (GMV − discount) + delivery fee. "
    "Variable costs include rider cost and ₹7 packaging. "
    "Night contribution also subtracts ₹2,300 per enabled store "
    "for every night since launch, including nights with no orders."
)

a, b = st.columns(2)
a.metric("Night contribution / order", money(night_cm_per_order))
b.metric("Day contribution / order", money(day_cm_per_order))

cm_chart = pd.DataFrame({
    "Period": ["Night", "Day"],
    "Contribution margin per order": [
        night_cm_per_order, day_cm_per_order
    ]
}).set_index("Period")

st.bar_chart(cm_chart)

st.caption(
    f"Night fixed store costs included: {money(total_fixed_night_cost)} "
    f"({total_enabled_store_nights:,} enabled store-nights)."
)

# --------------------------------------------------
# QUESTION 7
# --------------------------------------------------
st.markdown("## 7. City with the most negative night contribution")

if not city_night.empty:
    worst_city = city_night.iloc[0]

    st.metric(
        "Lowest contribution margin per night order",
        worst_city["city"],
        delta=money(worst_city["cm_per_night_order"])
    )

    st.dataframe(
        city_night[
            ["city", "night_orders", "enabled_stores",
             "fixed_store_cost", "night_contribution",
             "cm_per_night_order"]
        ].style.format({
            "fixed_store_cost": "₹{:,.2f}",
            "night_contribution": "₹{:,.2f}",
            "cm_per_night_order": "₹{:,.2f}"
        }),
        use_container_width=True
    )

# --------------------------------------------------
# QUESTION 8
# --------------------------------------------------
st.markdown("## 8. Night repeat customer rate")

a, b, c = st.columns(3)
a.metric("Customers with night orders", f"{customers_with_night_order:,}")
b.metric("Repeat night customers", f"{repeat_night_customers:,}")
c.metric("Night repeat rate", f"{night_repeat_rate:.2f}%")

# --------------------------------------------------
# QUESTION 9
# --------------------------------------------------
st.markdown("## 9. Refund rate: night vs day")

a, b = st.columns(2)
a.metric("Night refunded GMV rate", f"{night_refund_rate:.2f}%")
b.metric("Day refunded GMV rate", f"{day_refund_rate:.2f}%")

refund_chart = pd.DataFrame({
    "Period": ["Night", "Day"],
    "Refund rate (%)": [night_refund_rate, day_refund_rate]
}).set_index("Period")

st.bar_chart(refund_chart)

# --------------------------------------------------
# QUESTION 10
# --------------------------------------------------
st.markdown("## 10. Duplicate order rows removed")

st.metric(
    "Duplicate delivered order IDs removed",
    f"{duplicate_order_rows:,}"
)

st.caption(
    f"Exact duplicate rows removed before order analysis: "
    f"{exact_duplicate_count:,}"
)

# --------------------------------------------------
# QUESTION 11
# --------------------------------------------------
st.markdown("## 11. Raw rows with timezone-stamped timestamps")

st.metric(
    "Rows with explicit timezone information",
    f"{utc_stamped_rows:,}"
)

st.caption(
    "Timestamps with an explicit timezone were converted to IST. "
    "Timestamps without a timezone were interpreted as IST."
)

# --------------------------------------------------
# QUESTION 12
# --------------------------------------------------
st.markdown("## 12. Free-delivery experiment")

if not experiment_result.empty:
    st.dataframe(
        experiment_result,
        use_container_width=True
    )

    free_row = experiment_result[
        experiment_result["experiment_group"].str.contains(
            "free|treatment", na=False
        )
    ]

    control_row = experiment_result[
        experiment_result["experiment_group"].str.contains(
            "control", na=False
        )
    ]

    if len(free_row) == 1 and len(control_row) == 1:
        free_rate = float(free_row.iloc[0]["night_orders_per_user"])
        control_rate = float(control_row.iloc[0]["night_orders_per_user"])

        lift = (
            (free_rate - control_rate) / control_rate * 100
            if control_rate else np.nan
        )

        x, y, z = st.columns(3)
        x.metric("Free delivery orders / user", f"{free_rate:.4f}")
        y.metric("Control orders / user", f"{control_rate:.4f}")
        z.metric("Percentage lift", f"{lift:.2f}%")
    else:
        st.warning(
            "The experiment groups were loaded, but their labels could "
            "not be confidently matched to free_delivery and control. "
            "Check the group names below before reporting lift."
        )
else:
    st.warning(experiment_message)

# --------------------------------------------------
# DATA QUALITY AND ANSWER SUMMARY
# --------------------------------------------------
st.divider()
st.markdown("## 🔎 Data quality checks")

quality = pd.DataFrame({
    "Check": [
        "Raw rows loaded",
        "Exact duplicate rows removed",
        "Duplicate delivered order IDs removed",
        "Explicit timezone-stamped rows",
        "Delivered orders after cleaning",
        "Delivered orders since launch",
        "Refund rows identified"
    ],
    "Result": [
        raw_row_count,
        exact_duplicate_count,
        duplicate_order_rows,
        utc_stamped_rows,
        total_delivered,
        launch_delivered,
        len(refund_rows)
    ]
})

st.dataframe(quality, use_container_width=True)

st.markdown("## 📋 Assignment answer summary")

answers = pd.DataFrame({
    "Question": [
        "1. Delivered orders after cleaning",
        "2. Highest net GMV city",
        "3. Night order share since launch",
        "4. Average GMV per order (night)",
        "4. Average GMV per order (day)",
        "5. On-time rate (night)",
        "5. On-time rate (day)",
        "6. Contribution margin/order (night)",
        "6. Contribution margin/order (day)",
        "7. Lowest night contribution city",
        "8. Night repeat rate",
        "9. Refund rate (night)",
        "9. Refund rate (day)",
        "10. Duplicate delivered order IDs removed",
        "11. Explicit timezone-stamped raw rows"
    ],
    "Answer": [
        f"{total_delivered:,}",
        city_gmv.iloc[0]["city"] if len(city_gmv) else "N/A",
        f"{night_share:.2f}%",
        money(night_avg_gmv),
        money(day_avg_gmv),
        f"{night_on_time:.2f}%",
        f"{day_on_time:.2f}%",
        money(night_cm_per_order),
        money(day_cm_per_order),
        city_night.iloc[0]["city"] if len(city_night) else "N/A",
        f"{night_repeat_rate:.2f}%",
        f"{night_refund_rate:.2f}%",
        f"{day_refund_rate:.2f}%",
        f"{duplicate_order_rows:,}",
        f"{utc_stamped_rows:,}"
    ]
})

st.dataframe(answers, use_container_width=True)

st.caption(
    "Before submission, verify the experiment group labels and confirm "
    "that the dataset's refund rows and duplicate-row rules match the "
    "assignment instructions."
)

st.markdown("---")
st.caption("Zippto Night Owl Analytics | Data Analyst (Gen AI) Project")

