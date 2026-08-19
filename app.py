import io
from datetime import datetime

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(
    page_title="NWA Housing Pulse",
    page_icon="🏡",
    layout="wide",
)

NWA_METRO = "Fayetteville-Springdale-Rogers, AR"
QUICK_CITIES = [
    "Siloam Springs",
    "Bentonville",
    "Rogers",
    "Springdale",
    "Fayetteville",
]
NWA_CITIES = QUICK_CITIES + [
    "Bella Vista",
    "Centerton",
    "Pea Ridge",
    "Prairie Grove",
    "Lowell",
    "Farmington",
    "Cave Springs",
    "Gentry",
    "Tontitown",
]

ZHVI_URL = (
    "https://files.zillowstatic.com/research/public_csvs/zhvi/"
    "City_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"
)
INVENTORY_URLS = [
    "https://files.zillowstatic.com/research/public_csvs/invt_fs/City_invt_fs_uc_sfrcondo_sm_month.csv",
    "https://files.zillowstatic.com/research/public_csvs/invt_fs/City_invt_fs_uc_sfrcondo_month.csv",
]
DOM_URLS = [
    "https://files.zillowstatic.com/research/public_csvs/median_days_to_pending/City_median_days_to_pending_uc_sfrcondo_sm_month.csv",
    "https://files.zillowstatic.com/research/public_csvs/median_days_to_pending/City_median_days_to_pending_uc_sfrcondo_month.csv",
    "https://files.zillowstatic.com/research/public_csvs/mean_days_to_pending/City_mean_days_to_pending_uc_sfrcondo_sm_month.csv",
]
SALE_URLS = [
    "https://files.zillowstatic.com/research/public_csvs/median_sale_price/City_median_sale_price_uc_sfrcondo_sm_sa_month.csv",
    "https://files.zillowstatic.com/research/public_csvs/median_sale_price/City_median_sale_price_uc_sfrcondo_month.csv",
]


def money(value):
    if pd.isna(value):
        return "—"
    return f"${value:,.0f}"


def pct(value):
    if pd.isna(value):
        return "—"
    return f"{value:+.1f}%"


def days(value):
    if pd.isna(value):
        return "—"
    return f"{value:.0f} days"


def latest_date_cols(df):
    return [c for c in df.columns if str(c)[:4].isdigit()]


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def fetch_csv(url):
    resp = requests.get(url, timeout=90)
    resp.raise_for_status()
    return pd.read_csv(io.StringIO(resp.text))


@st.cache_data(ttl=60 * 60 * 24, show_spinner=True)
def load_dataset(kind):
    urls = {
        "zhvi": [ZHVI_URL],
        "inventory": INVENTORY_URLS,
        "dom": DOM_URLS,
        "sale": SALE_URLS,
    }[kind]
    last_error = None
    for url in urls:
        try:
            df = fetch_csv(url)
            if "StateName" in df.columns and "State" not in df.columns:
                df = df.rename(columns={"StateName": "State"})
            ar = df[df["State"].isin(["AR", "Arkansas"])].copy()
            if ar.empty:
                continue
            return ar
        except Exception as exc:
            last_error = exc
    return last_error


def melt_city(df, city, value_name):
    if df is None or isinstance(df, Exception) or df.empty:
        return pd.DataFrame(columns=["date", value_name])
    row = df[df["RegionName"].str.lower() == city.lower()]
    if row.empty:
        return pd.DataFrame(columns=["date", value_name])
    date_cols = latest_date_cols(row)
    series = row.iloc[0][date_cols].dropna()
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(series.index),
            value_name: pd.to_numeric(series.values, errors="coerce"),
        }
    )
    return out.dropna()


def latest_and_yoy(series_df, value_name):
    if series_df.empty:
        return None, None, None
    latest = series_df.iloc[-1]
    latest_val = latest[value_name]
    latest_date = latest["date"]
    year_ago = series_df[series_df["date"] <= latest_date - pd.DateOffset(years=1)]
    yoy = None
    if not year_ago.empty and year_ago.iloc[-1][value_name]:
        prev = year_ago.iloc[-1][value_name]
        yoy = (latest_val - prev) / prev * 100
    return latest_val, yoy, latest_date


def city_snapshot(city, zhvi, inventory, dom, sale):
    value_df = melt_city(zhvi, city, "home_value")
    inv_df = melt_city(inventory, city, "inventory")
    dom_df = melt_city(dom, city, "dom")
    sale_df = melt_city(sale, city, "sale_price")

    home_value, value_yoy, value_date = latest_and_yoy(value_df, "home_value")
    sale_price, sale_yoy, sale_date = latest_and_yoy(sale_df, "sale_price")
    inventory_val, inv_yoy, inv_date = latest_and_yoy(inv_df, "inventory")
    dom_val, dom_yoy, dom_date = latest_and_yoy(dom_df, "dom")

    return {
        "city": city,
        "home_value": home_value,
        "value_yoy": value_yoy,
        "value_date": value_date,
        "sale_price": sale_price,
        "sale_yoy": sale_yoy,
        "inventory": inventory_val,
        "inventory_yoy": inv_yoy,
        "dom": dom_val,
        "dom_yoy": dom_yoy,
        "value_history": value_df,
        "dom_history": dom_df,
        "inventory_history": inv_df,
        "sale_history": sale_df,
        "as_of": value_date or sale_date or inv_date or dom_date,
    }


def nwa_average(zhvi):
    if zhvi is None or isinstance(zhvi, Exception):
        return None, None, None
    metro = zhvi[zhvi["Metro"].fillna("").str.contains("Fayetteville-Springdale-Rogers", na=False)]
    if metro.empty:
        metro = zhvi[zhvi["RegionName"].isin(NWA_CITIES)]
    date_cols = latest_date_cols(metro)
    if not date_cols:
        return None, None, None
    latest_col = date_cols[-1]
    latest_ts = pd.to_datetime(latest_col)
    year_ago_ts = latest_ts - pd.DateOffset(years=1)
    year_ago_candidates = [
        c for c in date_cols if pd.to_datetime(c) <= year_ago_ts
    ]
    latest = pd.to_numeric(metro[latest_col], errors="coerce").median()
    yoy = None
    if year_ago_candidates:
        prev = pd.to_numeric(metro[year_ago_candidates[-1]], errors="coerce").median()
        if pd.notna(prev) and prev:
            yoy = (latest - prev) / prev * 100
    return latest, yoy, latest_ts


st.title("NWA Housing Pulse")
st.caption(
    "Arkansas housing snapshot for working realtors. Defaults to Northwest Arkansas. "
    "Home values come from Zillow Research (ZHVI). Inventory and days-to-pending are loaded when Zillow publishes a matching city file."
)

with st.spinner("Loading latest public market files…"):
    zhvi = load_dataset("zhvi")
    inventory = load_dataset("inventory")
    dom = load_dataset("dom")
    sale = load_dataset("sale")

if isinstance(zhvi, Exception) or zhvi is None:
    st.error("Could not load Zillow home-value data. Refresh in a minute and try again.")
    st.stop()

ar_cities = sorted(zhvi["RegionName"].dropna().unique().tolist())
nwa_default_cities = [c for c in NWA_CITIES if c in ar_cities]

if "selected_city" not in st.session_state:
    st.session_state.selected_city = "Fayetteville"

st.subheader("Quick cities")
cols = st.columns(len(QUICK_CITIES) + 1)
if cols[0].button("All NWA", use_container_width=True):
    st.session_state.selected_city = "NWA"
for i, city in enumerate(QUICK_CITIES, start=1):
    if cols[i].button(city, use_container_width=True):
        st.session_state.selected_city = city

left, right = st.columns([2, 1])
with left:
    search = st.selectbox(
        "Search any Arkansas city",
        options=["NWA"] + ar_cities,
        index=(["NWA"] + ar_cities).index(st.session_state.selected_city)
        if st.session_state.selected_city in (["NWA"] + ar_cities)
        else 0,
    )
    st.session_state.selected_city = search
with right:
    uploaded = st.file_uploader(
        "Optional: drop a NABOR MLS export (CSV)",
        type=["csv"],
        help="Not required. Public Zillow numbers load automatically. MLS can refine local DOM later.",
    )

selected = st.session_state.selected_city
nwa_value, nwa_yoy, nwa_date = nwa_average(zhvi)

if selected == "NWA":
    st.markdown("### Northwest Arkansas")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Typical NWA home value", money(nwa_value), pct(nwa_yoy))
    m2.metric("Cities in view", f"{len(nwa_default_cities)}")
    m3.metric("Data as of", nwa_date.strftime("%b %Y") if nwa_date is not None else "—")
    m4.metric("Source", "Zillow ZHVI")

    rows = [city_snapshot(city, zhvi, inventory, dom, sale) for city in QUICK_CITIES]
    table = pd.DataFrame(
        [
            {
                "City": r["city"],
                "Typical home value": r["home_value"],
                "YoY value": r["value_yoy"],
                "Median sale price": r["sale_price"],
                "Inventory": r["inventory"],
                "Days to pending": r["dom"],
            }
            for r in rows
        ]
    )
    st.dataframe(
        table.style.format(
            {
                "Typical home value": lambda x: money(x),
                "YoY value": lambda x: pct(x),
                "Median sale price": lambda x: money(x),
                "Inventory": lambda x: "—" if pd.isna(x) else f"{x:,.0f}",
                "Days to pending": lambda x: days(x),
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

    histories = []
    for r in rows:
        hist = r["value_history"].copy()
        if hist.empty:
            continue
        hist["city"] = r["city"]
        histories.append(hist)
    if histories:
        chart = pd.concat(histories)
        fig = px.line(
            chart,
            x="date",
            y="home_value",
            color="city",
            title="Typical home values — last available history",
        )
        fig.update_layout(yaxis_title="Home value", xaxis_title="", legend_title="")
        st.plotly_chart(fig, use_container_width=True)
else:
    snap = city_snapshot(selected, zhvi, inventory, dom, sale)
    st.markdown(f"### {selected}, Arkansas")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Typical home value", money(snap["home_value"]), pct(snap["value_yoy"]))
    m2.metric("Median sale price", money(snap["sale_price"]), pct(snap["sale_yoy"]))
    m3.metric("Active inventory", "—" if pd.isna(snap["inventory"]) else f"{snap['inventory']:,.0f}", pct(snap["inventory_yoy"]))
    m4.metric("Days to pending", days(snap["dom"]), pct(snap["dom_yoy"]))

    c1, c2 = st.columns(2)
    with c1:
        if not snap["value_history"].empty:
            fig = px.line(snap["value_history"], x="date", y="home_value", title="Typical home value")
            fig.update_layout(yaxis_title="", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)
        if not snap["sale_history"].empty:
            fig = px.line(snap["sale_history"], x="date", y="sale_price", title="Median sale price")
            fig.update_layout(yaxis_title="", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)
    with c2:
        if not snap["inventory_history"].empty:
            fig = px.line(snap["inventory_history"], x="date", y="inventory", title="For-sale inventory")
            fig.update_layout(yaxis_title="", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)
        if not snap["dom_history"].empty:
            fig = px.line(snap["dom_history"], x="date", y="dom", title="Days to pending")
            fig.update_layout(yaxis_title="", xaxis_title="")
            st.plotly_chart(fig, use_container_width=True)
        if snap["inventory_history"].empty and snap["dom_history"].empty:
            st.info(
                "Zillow did not publish inventory or days-to-pending for this city in the current files. "
                "Home values still update automatically. A NABOR CSV can fill this gap later."
            )

if uploaded is not None:
    try:
        mls = pd.read_csv(uploaded)
        st.subheader("NABOR file preview")
        st.dataframe(mls.head(25), use_container_width=True)
        st.caption(f"{len(mls):,} rows loaded. Next version can map your columns to DOM and inventory.")
    except Exception as exc:
        st.warning(f"Could not read that CSV yet: {exc}")

st.divider()
st.markdown(
    """
**How updates work**  
The app downloads Zillow Research city files when someone opens it, then caches them for 24 hours.  
Zillow typically refreshes around the 16th of each month.

**What this is not**  
This is not a Reventure clone and does not include their paid forecast score.  
It is a personal Arkansas dashboard using public data.

Data: [Zillow Research](https://www.zillow.com/research/data/)
"""
)
