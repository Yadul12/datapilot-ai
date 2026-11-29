"""Pandas-powered Result Validation, Statistical Profiling & Anomaly Detection Service.

Used inside LangGraph node `validate_returned_data` to:
1. Validate row schema integrity, null rates, and non-finite (NaN / Inf) anomalies.
2. Compute numeric column statistics (min, max, mean, median, std, sum) via Pandas.
3. Compute concentration ratios (top-1 and top-3 share) and IQR statistical outliers.
4. Return sanitized JSON-safe rows and a structured DataProfileReport for downstream
   chart recommendation and grounded narrative synthesis.
"""

import math
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field


class NumericColumnProfile(BaseModel):
    column: str
    non_null_count: int
    null_count: int
    min_val: float
    max_val: float
    mean_val: float
    median_val: float
    sum_val: float
    std_val: float = 0.0
    top1_share_pct: float | None = None
    top3_share_pct: float | None = None
    outlier_count: int = 0


class DataProfileReport(BaseModel):
    valid: bool = True
    row_count: int = 0
    column_count: int = 0
    null_cells_total: int = 0
    anomalies_detected: list[str] = Field(default_factory=list)
    numeric_profiles: list[NumericColumnProfile] = Field(default_factory=list)
    statistical_highlights: list[str] = Field(default_factory=list)


def _clean_float(val: Any) -> float:
    try:
        f = float(val)
        return 0.0 if (math.isnan(f) or math.isinf(f)) else round(f, 4)
    except (TypeError, ValueError):
        return 0.0


def validate_and_profile_results(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], DataProfileReport]:
    """Validates and profiles returned PostgreSQL rows using a Pandas DataFrame."""
    if not rows or not columns:
        return (
            rows,
            DataProfileReport(
                valid=True,
                row_count=0,
                column_count=len(columns),
                anomalies_detected=["Query returned zero rows."],
            ),
        )

    df = pd.DataFrame(rows, columns=columns)
    anomalies: list[str] = []
    numeric_profiles: list[NumericColumnProfile] = []
    highlights: list[str] = []

    # Detect and sanitize non-finite floating point values
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            inf_mask = np.isinf(df[col].astype(float))
            if inf_mask.any():
                anomalies.append(f"Replaced {int(inf_mask.sum())} non-finite (Inf) value(s) in '{col}' with NULL.")
                df.loc[inf_mask, col] = np.nan

    null_cells_total = int(df.isna().sum().sum())
    if null_cells_total > 0:
        null_cols = [c for c in df.columns if int(df[c].isna().sum()) > 0]
        anomalies.append(
            f"Detected {null_cells_total} NULL cell(s) across column(s): {', '.join(null_cols)}."
        )

    # Profile numeric metric columns (skipping raw IDs)
    id_cols = {"id", "product_id", "customer_id", "brand_id", "category_id", "outlet_id", "campaign_id", "supplier_id"}
    for col in df.columns:
        if col.lower() in id_cols:
            continue
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            series = pd.to_numeric(df[col], errors="coerce").dropna()
            if series.empty:
                continue

            min_v = _clean_float(series.min())
            max_v = _clean_float(series.max())
            mean_v = _clean_float(series.mean())
            med_v = _clean_float(series.median())
            sum_v = _clean_float(series.sum())
            std_v = _clean_float(series.std(ddof=0)) if len(series) > 1 else 0.0

            # Concentration shares for strictly positive additive metrics
            top1_share: float | None = None
            top3_share: float | None = None
            is_rate_or_avg = any(
                k in col.lower() for k in ("pct", "rate", "aov", "average", "avg", "roas", "growth", "margin", "score")
            )
            if not is_rate_or_avg and sum_v > 0 and min_v >= 0 and len(series) >= 3:
                sorted_desc = series.sort_values(ascending=False)
                top1_share = round(float(sorted_desc.iloc[0] / sum_v) * 100.0, 2)
                top3_share = round(float(sorted_desc.iloc[:3].sum() / sum_v) * 100.0, 2)

            # IQR outlier detection
            outlier_count = 0
            if len(series) >= 5:
                q1 = float(series.quantile(0.25))
                q3 = float(series.quantile(0.75))
                iqr = q3 - q1
                if iqr > 0:
                    outliers = series[(series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)]
                    outlier_count = int(len(outliers))

            numeric_profiles.append(
                NumericColumnProfile(
                    column=col,
                    non_null_count=int(len(series)),
                    null_count=int(df[col].isna().sum()),
                    min_val=min_v,
                    max_val=max_v,
                    mean_val=mean_v,
                    median_val=med_v,
                    sum_val=sum_v,
                    std_val=std_v,
                    top1_share_pct=top1_share,
                    top3_share_pct=top3_share,
                    outlier_count=outlier_count,
                )
            )

    if numeric_profiles:
        primary = numeric_profiles[0]
        if primary.top3_share_pct is not None:
            highlights.append(
                f"Pandas concentration profile ({primary.column}): top segment accounts for {primary.top1_share_pct:.1f}% "
                f"and top 3 segments account for {primary.top3_share_pct:.1f}% of the returned total."
            )
        if primary.outlier_count > 0:
            highlights.append(
                f"Statistical distribution ({primary.column}): detected {primary.outlier_count} IQR outlier(s) "
                f"(median {primary.median_val:,.2f} vs mean {primary.mean_val:,.2f})."
            )

    # Convert sanitized DataFrame back to clean JSON-compatible Python dicts
    clean_rows: list[dict[str, Any]] = []
    for rec in df.to_dict(orient="records"):
        clean_rec: dict[str, Any] = {}
        for k, v in rec.items():
            if pd.isna(v):
                clean_rec[k] = None
            elif isinstance(v, (np.integer,)):
                clean_rec[k] = int(v)
            elif isinstance(v, (np.floating,)):
                clean_rec[k] = float(v)
            elif isinstance(v, (np.bool_,)):
                clean_rec[k] = bool(v)
            else:
                clean_rec[k] = v
        clean_rows.append(clean_rec)

    report = DataProfileReport(
        valid=True,
        row_count=len(clean_rows),
        column_count=len(columns),
        null_cells_total=null_cells_total,
        anomalies_detected=anomalies,
        numeric_profiles=numeric_profiles,
        statistical_highlights=highlights,
    )
    return clean_rows, report
