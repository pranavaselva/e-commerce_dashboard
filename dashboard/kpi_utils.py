"""
kpi_utils.py

Shared KPI logic for SellerSignal. This mirrors the calculations from
kpi_definition_business_metric_design.ipynb so the notebook and the
dashboard never drift out of sync -- change the math once, here.
"""

import pandas as pd
import numpy as np


def _consecutive_streak(is_declining: pd.Series) -> pd.Series:
    """Count consecutive True values, resetting to 0 the moment a False breaks the streak."""
    reset_groups = (~is_declining).cumsum()
    return is_declining.groupby(reset_groups).cumsum()


def _trailing_slope(series: pd.Series, window: int = 6) -> pd.Series:
    """Linear slope of `series` over a trailing `window`-month rolling window."""
    def slope(y):
        if len(y) < 2:
            return np.nan
        x = np.arange(len(y))
        return np.polyfit(x, y, 1)[0]
    return series.rolling(window, min_periods=2).apply(slope, raw=True)


def _min_max_norm(s: pd.Series) -> pd.Series:
    rng = s.max() - s.min()
    return (s - s.min()) / rng if rng != 0 else s * 0


def load_and_enrich(path: str = "seller_monthly_metrics.csv") -> pd.DataFrame:
    """
    Load the aggregated seller-monthly metrics file and compute every KPI
    defined in the notebook: declining-month flag, consecutive decline
    streak, rolling trends, trend slope, and the composite trust score.
    """
    m = pd.read_csv(path)
    m = m.sort_values(['seller_id', 'month']).reset_index(drop=True)

    # ---- Tier 2: Drift & Persistence ----
    m['is_declining_month'] = (
        (m['return_rate_delta_vs_baseline'] > 0) &
        (m['sentiment_delta_vs_baseline'] < 0)
    )

    m['consecutive_decline_streak'] = (
        m.groupby('seller_id')['is_declining_month'].transform(_consecutive_streak)
    )

    m['rating_rolling_3m'] = (
        m.groupby('seller_id')['avg_rating']
        .transform(lambda s: s.rolling(3, min_periods=1).mean())
    )
    m['sentiment_rolling_3m'] = (
        m.groupby('seller_id')['avg_sentiment_score']
        .transform(lambda s: s.rolling(3, min_periods=1).mean())
    )
    m['return_rate_trend_slope'] = (
        m.groupby('seller_id')['return_rate'].transform(_trailing_slope)
    )

    # ---- Tier 3: Composite Trust Score ----
    group_cols = ['category', 'region']
    m['sentiment_norm'] = m.groupby(group_cols)['avg_sentiment_score'].transform(_min_max_norm)
    m['return_rate_norm'] = m.groupby(group_cols)['return_rate'].transform(_min_max_norm)
    m['neg_reviews_norm'] = m.groupby(group_cols)['pct_negative_reviews'].transform(_min_max_norm)
    m['trend_penalty'] = m['consecutive_decline_streak'].clip(upper=6) / 6

    m['trust_score'] = 100 * (
        0.35 * m['sentiment_norm'].fillna(0.5) +
        0.35 * (1 - m['return_rate_norm'].fillna(0.5)) +
        0.15 * (1 - m['neg_reviews_norm'].fillna(0.5)) +
        0.15 * (1 - m['trend_penalty'])
    )
    m['trust_score_mom_change'] = m.groupby('seller_id')['trust_score'].diff()

    return m


def peer_benchmark(df: pd.DataFrame) -> pd.DataFrame:
    """Average return rate / sentiment per category x region -- for 'is this seller unusual' comparisons."""
    return (
        df.groupby(['category', 'region'])[['return_rate', 'avg_sentiment_score']]
        .mean()
        .rename(columns={'return_rate': 'peer_avg_return_rate',
                          'avg_sentiment_score': 'peer_avg_sentiment'})
        .reset_index()
    )


def gmv_at_risk(df: pd.DataFrame) -> tuple[float, float]:
    """Returns (gmv_at_risk, total_gmv) for sellers currently flagged as drifting."""
    at_risk = df.loc[df['trust_drift_flag'] == 1, 'total_gmv'].sum()
    total = df['total_gmv'].sum()
    return at_risk, total