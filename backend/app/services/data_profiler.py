"""Pandas / NumPy Result Validation, Statistical Profiling & Anomaly Detection Service.

Uses Pandas DataFrame locally/in Docker (`backend/requirements.txt`) and seamlessly falls back
to NumPy vector statistics in lightweight serverless runtimes where Pandas is excluded for bundle size.
"""

import math
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

try:
    import pandas as pd

    HAS_PANDAS = True
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]
    HAS_PANDAS = False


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
    """Validates and profiles returned query rows using Pandas (or NumPy fallback in serverless)."""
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

    if HAS_PANDAS and pd is not None:
        return _profile_with_pandas(columns, rows)
    return _profile_with_numpy(columns, rows)


def _profile_with_pandas(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], DataProfileReport]:
    df = pd.DataFrame(rows, columns=columns)
    anomalies: list[str] = []
    numeric_profiles: list[NumericColumnProfile] = []
    highlights: list[str] = []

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

            top1_share: float | None = None
            top3_share: float | None = None
            is_rate_or_avg = any(
                k in col.lower() for k in ("pct", "rate", "aov", "average", "avg", "roas", "growth", "margin", "score")
            )
            if not is_rate_or_avg and sum_v > 0 and min_v >= 0 and len(series) >= 3:
                sorted_desc = series.sort_values(ascending=False)
                top1_share = round(float(sorted_desc.iloc[0] / sum_v) * 100.0, 2)
                top3_share = round(float(sorted_desc.iloc[:3].sum() / sum_v) * 100.0, 2)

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

    _populate_highlights(numeric_profiles, highlights)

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

    return (
        clean_rows,
        DataProfileReport(
            valid=True,
            row_count=len(clean_rows),
            column_count=len(columns),
            null_cells_total=null_cells_total,
            anomalies_detected=anomalies,
            numeric_profiles=numeric_profiles,
            statistical_highlights=highlights,
        ),
    )


def _profile_with_numpy(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], DataProfileReport]:
    anomalies: list[str] = []
    numeric_profiles: list[NumericColumnProfile] = []
    highlights: list[str] = []
    clean_rows: list[dict[str, Any]] = []
    null_cells_total = 0

    for r in rows:
        cr: dict[str, Any] = {}
        for col in columns:
            v = r.get(col)
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                anomalies.append(f"Replaced non-finite value in '{col}' with NULL.")
                cr[col] = None
                null_cells_total += 1
            elif v is None:
                cr[col] = None
                null_cells_total += 1
            else:
                cr[col] = v
        clean_rows.append(cr)

    id_cols = {"id", "product_id", "customer_id", "brand_id", "category_id", "outlet_id", "campaign_id", "supplier_id"}
    for col in columns:
        if col.lower() in id_cols:
            continue
        vals = [
            float(r[col])
            for r in clean_rows
            if isinstance(r.get(col), (int, float)) and not isinstance(r.get(col), bool)
        ]
        if not vals:
            continue
        arr = np.array(vals, dtype=float)
        min_v = _clean_float(np.min(arr))
        max_v = _clean_float(np.max(arr))
        mean_v = _clean_float(np.mean(arr))
        med_v = _clean_float(np.median(arr))
        sum_v = _clean_float(np.sum(arr))
        std_v = _clean_float(np.std(arr)) if len(arr) > 1 else 0.0

        top1_share: float | None = None
        top3_share: float | None = None
        is_rate_or_avg = any(
            k in col.lower() for k in ("pct", "rate", "aov", "average", "avg", "roas", "growth", "margin", "score")
        )
        if not is_rate_or_avg and sum_v > 0 and min_v >= 0 and len(arr) >= 3:
            s_desc = np.sort(arr)[::-1]
            top1_share = round(float(s_desc[0] / sum_v) * 100.0, 2)
            top3_share = round(float(np.sum(s_desc[:3]) / sum_v) * 100.0, 2)

        numeric_profiles.append(
            NumericColumnProfile(
                column=col,
                non_null_count=len(vals),
                null_count=len(clean_rows) - len(vals),
                min_val=min_v,
                max_val=max_v,
                mean_val=mean_v,
                median_val=med_v,
                sum_val=sum_v,
                std_val=std_v,
                top1_share_pct=top1_share,
                top3_share_pct=top3_share,
                outlier_count=0,
            )
        )

    _populate_highlights(numeric_profiles, highlights)
    return (
        clean_rows,
        DataProfileReport(
            valid=True,
            row_count=len(clean_rows),
            column_count=len(columns),
            null_cells_total=null_cells_total,
            anomalies_detected=anomalies,
            numeric_profiles=numeric_profiles,
            statistical_highlights=highlights,
        ),
    )


def _populate_highlights(
    numeric_profiles: list[NumericColumnProfile],
    highlights: list[str],
) -> None:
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
