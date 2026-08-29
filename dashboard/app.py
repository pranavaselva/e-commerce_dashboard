"""
SellerSignal -- Seller Trust Dashboard

Run with:
    streamlit run app.py
"""

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

from kpi_utils import load_and_enrich, peer_benchmark, gmv_at_risk

st.set_page_config(page_title="SellerSignal", layout="wide")


@st.cache_data
def get_data():
    return load_and_enrich("seller_monthly_metrics.csv")


df = get_data()

st.title("SellerSignal")
st.caption("Which seller behaviours consistently reduce customer trust over time.")

# ============================================================
# Sidebar filters
# ============================================================
st.sidebar.header("Filters")

categories = st.sidebar.multiselect(
    "Category", sorted(df['category'].unique()), default=sorted(df['category'].unique())
)
regions = st.sidebar.multiselect(
    "Region", sorted(df['region'].unique()), default=sorted(df['region'].unique())
)
months = sorted(df['month'].unique())
month_range = st.sidebar.select_slider(
    "Month range", options=months, value=(months[0], months[-1])
)
only_flagged = st.sidebar.checkbox("Only show trust-drift-flagged seller-months")

filtered = df[
    df['category'].isin(categories)
    & df['region'].isin(regions)
    & (df['month'] >= month_range[0])
    & (df['month'] <= month_range[1])
]
if only_flagged:
    filtered = filtered[filtered['trust_drift_flag'] == 1]

if filtered.empty:
    st.warning("No data matches the current filters.")
    st.stop()

# ============================================================
# Top-line KPI cards (Tier 1)
# ============================================================
st.subheader("Overview")

at_risk_gmv, total_gmv = gmv_at_risk(filtered)
flagged_sellers = filtered.loc[filtered['trust_drift_flag'] == 1, 'seller_id'].nunique()
streak_3plus = filtered.loc[filtered['consecutive_decline_streak'] >= 3, 'seller_id'].nunique()

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Sellers in view", filtered['seller_id'].nunique())
c2.metric("Flagged sellers", flagged_sellers)
c3.metric("3+ month decline streak", streak_3plus)
c4.metric("Avg return rate", f"{filtered['return_rate'].mean():.1%}")
c5.metric("GMV at risk", f"${at_risk_gmv:,.0f}", f"{at_risk_gmv / total_gmv:.1%} of total")

st.divider()

# ============================================================
# Tier 3: Trust Score leaderboard
# ============================================================
st.subheader("Trust Score -- lowest first (highest priority)")

latest_month = filtered['month'].max()
latest = filtered[filtered['month'] == latest_month].sort_values('trust_score')

st.caption(f"Showing latest month in range: {latest_month}")
st.dataframe(
    latest[[
        'seller_id', 'seller_name', 'category', 'region',
        'trust_score', 'trust_score_mom_change',
        'return_rate', 'avg_sentiment_score',
        'consecutive_decline_streak', 'trust_drift_flag'
    ]].round(2),
    use_container_width=True,
    hide_index=True,
)

st.divider()

# ============================================================
# Tier 2: Sellers on a sustained decline streak
# ============================================================
st.subheader("Sellers on a 3+ month consecutive decline")

at_risk_table = (
    filtered[filtered['consecutive_decline_streak'] >= 3]
    .sort_values(['consecutive_decline_streak', 'return_rate'], ascending=[False, False])
)

if at_risk_table.empty:
    st.info("No sellers currently on a 3+ month decline streak with these filters.")
else:
    st.dataframe(
        at_risk_table[[
            'seller_id', 'seller_name', 'month', 'return_rate',
            'avg_sentiment_score', 'consecutive_decline_streak',
            'return_rate_trend_slope', 'trust_drift_flag'
        ]].round(3),
        use_container_width=True,
        hide_index=True,
    )

st.divider()

# ============================================================
# Seller drill-down
# ============================================================
st.subheader("Seller drill-down")

seller_options = sorted(filtered['seller_id'].unique())
seller_pick = st.selectbox("Choose a seller", seller_options)
seller_df = df[df['seller_id'] == seller_pick].sort_values('month')
seller_name = seller_df['seller_name'].iloc[0]
seller_cat = seller_df['category'].iloc[0]
seller_region = seller_df['region'].iloc[0]

st.markdown(f"**{seller_name}** &nbsp;|&nbsp; {seller_cat} &nbsp;|&nbsp; {seller_region}")

col_a, col_b = st.columns(2)

with col_a:
    fig_rate = go.Figure()
    fig_rate.add_trace(go.Scatter(
        x=seller_df['month'], y=seller_df['return_rate'],
        mode='lines+markers', name='Return rate'
    ))
    fig_rate.add_trace(go.Scatter(
        x=seller_df['month'], y=seller_df['return_rate_delta_vs_baseline'],
        mode='lines', name='Delta vs baseline', line=dict(dash='dot')
    ))
    fig_rate.add_hline(y=0, line_dash="dash", line_color="gray")
    fig_rate.update_layout(title="Return rate & baseline delta", height=350)
    st.plotly_chart(fig_rate, use_container_width=True)

with col_b:
    fig_sent = go.Figure()
    fig_sent.add_trace(go.Scatter(
        x=seller_df['month'], y=seller_df['avg_sentiment_score'],
        mode='lines+markers', name='Sentiment'
    ))
    fig_sent.add_trace(go.Scatter(
        x=seller_df['month'], y=seller_df['sentiment_rolling_3m'],
        mode='lines', name='3-month rolling avg', line=dict(dash='dot')
    ))
    fig_sent.update_layout(title="Sentiment & 3-month trend", height=350)
    st.plotly_chart(fig_sent, use_container_width=True)

fig_score = px.line(
    seller_df, x='month', y='trust_score', markers=True,
    title="Trust score over time"
)
fig_score.add_hrect(y0=0, y1=40, fillcolor="red", opacity=0.08, line_width=0)
st.plotly_chart(fig_score, use_container_width=True)

st.markdown("**Decline streak by month**")
st.bar_chart(seller_df.set_index('month')['consecutive_decline_streak'])

st.divider()

# ============================================================
# Tier 4: Peer benchmark
# ============================================================
st.subheader("Peer benchmark -- is this seller unusual for its category/region?")

bench = peer_benchmark(df)
seller_latest = seller_df.iloc[-1]
peer_row = bench[(bench['category'] == seller_cat) & (bench['region'] == seller_region)].iloc[0]

pb1, pb2 = st.columns(2)
pb1.metric(
    "Return rate vs peers",
    f"{seller_latest['return_rate']:.1%}",
    f"{(seller_latest['return_rate'] - peer_row['peer_avg_return_rate']):+.1%} vs peer avg",
    delta_color="inverse",
)
pb2.metric(
    "Sentiment vs peers",
    f"{seller_latest['avg_sentiment_score']:.2f}",
    f"{(seller_latest['avg_sentiment_score'] - peer_row['peer_avg_sentiment']):+.2f} vs peer avg",
)

with st.expander("See full peer benchmark table"):
    st.dataframe(bench.round(3), use_container_width=True, hide_index=True)

st.divider()

# ============================================================
# Guardrail: response time correlation check
# ============================================================
st.subheader("Guardrail check -- response time is a symptom, not the cause")

corr_return = filtered['avg_response_time_hours'].corr(filtered['return_rate'])
corr_orders = filtered['avg_response_time_hours'].corr(filtered['total_orders'])

g1, g2 = st.columns(2)
g1.metric("Response time vs return rate correlation", f"{corr_return:.2f}")
g2.metric("Response time vs order volume correlation", f"{corr_orders:.2f}")

st.caption(
    "Response time correlates strongly with return rate but not with order volume -- "
    "this rules out 'seller is just busy' and supports both being symptoms of the same "
    "underlying operational-strain month, rather than response time causing returns. "
    "Shown here as context, deliberately excluded from the trust score above."
)