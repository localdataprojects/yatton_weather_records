#!/usr/bin/env python3
# Standalone offline homogenisation script for the 2004-2005 local Tmin relocation shift.
"""Apply (or refit and verify) the locked M3b_harm1_cov_ridge homogenisation model
for the local garden weather station's 2005-01-01 thermometer relocation shift.

Strictly preserves data/local/local_daily.csv and all other existing deliverables
untouched, writing only the standalone companion files:
  - <output_dir>/<station_id>_daily_homogenised.csv
  - <output_dir>/<station_id>_homog_metadata.json
and appending/updating only those two entries in <output_dir>/<station_id>_checksums.sha256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_CONFIG_PATH = Path("scripts/pipeline_config.json")
HOMOG_COLUMNS = [
    "date",
    "temp_min_c",
    "temp_max_c",
    "temp_midrange_c",
    "temp_min_homog_c",
    "temp_max_homog_c",
    "temp_midrange_homog_c",
    "homog_adj_tmin_c",
    "homog_adj_tmax_c",
    "homog_model",
    "homog_anchor",
    "homog_era",
    "homog_weight",
    "homog_applied",
    "homog_note",
]

REQUIRED_OM_COLS = [
    "date",
    "temp_max_c",
    "temp_min_c",
    "temp_mean_c",
    "precip_mm",
    "cloud_cover_mean_pct",
    "rel_humidity_mean_pct",
    "wind_mean_kmh",
    "wind_dir_dominant_deg",
    "surface_pressure_mean_hpa",
]

COV_COLS = [
    "cloud_cover_mean_pct",
    "wind_mean_kmh",
    "wind_sin",
    "wind_cos",
    "rel_humidity_mean_pct",
    "dtr_om",
]

TEMP_NOTE_EXCLUSIONS = (
    "unflagged_forward_fill_temp_pair",
    "temp_jump_c",
    "temp_swapped",
    "temp_invalid",
)

SEASONS = {
    12: "DJF",
    1: "DJF",
    2: "DJF",
    3: "MAM",
    4: "MAM",
    5: "MAM",
    6: "JJA",
    7: "JJA",
    8: "JJA",
    9: "SON",
    10: "SON",
    11: "SON",
}


# ---------------------------------------------------------------------------
# IO and checksum helpers (atomic UTF-8 LF writes)
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    clean = text.replace("\r\n", "\n").replace("\r", "\n")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(clean)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def atomic_write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        df.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def update_checksums_append_only(checksum_path: Path, new_targets: list[Path]) -> None:
    """Append or refresh only the named companion entries without altering existing lines."""
    target_names = {p.name for p in new_targets}
    existing_lines: list[str] = []
    if checksum_path.is_file():
        for line in checksum_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split("  ", 1)
            if len(parts) == 2 and parts[1] in target_names:
                continue
            existing_lines.append(stripped)
    for p in new_targets:
        existing_lines.append(f"{sha256_file(p)}  {p.name}")
    atomic_write_text(checksum_path, "\n".join(existing_lines) + "\n")


# ---------------------------------------------------------------------------
# Pure NumPy ridge / WLS / Newey-West HAC estimator
# ---------------------------------------------------------------------------


def fit_wls_ridge(
    X: np.ndarray,
    y: np.ndarray,
    weights: np.ndarray | None = None,
    ridge_alpha: float = 0.0,
    unpenalised_cols: tuple[int, ...] = (0, 1),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    n, k = X.shape
    w = np.ones(n, dtype=float) if weights is None else np.asarray(weights, dtype=float)
    sw = np.sqrt(w)
    Xw = X * sw[:, None]
    yw = y * sw

    xtx = Xw.T @ Xw
    if ridge_alpha > 0.0:
        pen = np.eye(k, dtype=float) * ridge_alpha
        for idx in unpenalised_cols:
            if 0 <= idx < k:
                pen[idx, idx] = 0.0
        xtx = xtx + pen
    xty = Xw.T @ yw
    try:
        beta = np.linalg.solve(xtx, xty)
    except np.linalg.LinAlgError:
        beta = np.linalg.lstsq(xtx, xty, rcond=None)[0]
    fitted = X @ beta
    resid = y - fitted
    return beta, fitted, resid


def newey_west_cov(
    X: np.ndarray,
    resid: np.ndarray,
    weights: np.ndarray | None = None,
    max_lag: int | None = None,
    ridge_alpha: float = 0.0,
    unpenalised_cols: tuple[int, ...] = (0, 1),
) -> tuple[np.ndarray, int]:
    X = np.asarray(X, dtype=float)
    resid = np.asarray(resid, dtype=float)
    n, k = X.shape
    w = np.ones(n, dtype=float) if weights is None else np.asarray(weights, dtype=float)

    if max_lag is None:
        max_lag = int(math.floor(4.0 * ((n / 100.0) ** (2.0 / 9.0))))
    max_lag = max(0, min(max_lag, n - 1))

    scores = X * (w * resid)[:, None]
    meat = scores.T @ scores
    for lag in range(1, max_lag + 1):
        bartlett = 1.0 - lag / (max_lag + 1.0)
        gamma = scores[lag:].T @ scores[:-lag]
        meat = meat + bartlett * (gamma + gamma.T)

    Xw = X * np.sqrt(w)[:, None]
    bread_inv = Xw.T @ Xw
    if ridge_alpha > 0.0:
        pen = np.eye(k, dtype=float) * ridge_alpha
        for idx in unpenalised_cols:
            if 0 <= idx < k:
                pen[idx, idx] = 0.0
        bread_inv = bread_inv + pen
    try:
        bread = np.linalg.inv(bread_inv)
    except np.linalg.LinAlgError:
        bread = np.linalg.pinv(bread_inv)
    return bread @ meat @ bread, max_lag


def lag1_autocorr_and_neff(
    resid: np.ndarray, weights: np.ndarray | None = None
) -> tuple[float, float]:
    e = np.asarray(resid, dtype=float)
    e = e - np.mean(e)
    denom = float(np.dot(e, e))
    if denom <= 0.0 or len(e) < 3:
        return 0.0, float(len(e))
    rho = float(np.dot(e[1:], e[:-1]) / denom)
    rho_c = max(-0.99, min(0.99, rho))
    if weights is None:
        n_kish = float(len(e))
    else:
        w = np.asarray(weights, dtype=float)
        sw = float(np.sum(w))
        sw2 = float(np.sum(w * w))
        n_kish = (sw * sw / sw2) if sw2 > 0.0 else 0.0
    return rho, max(1.0, n_kish * (1.0 - rho_c) / (1.0 + rho_c))


def rmse_mae_bias(diff: np.ndarray) -> dict[str, float]:
    d = np.asarray(diff, dtype=float)
    d = d[np.isfinite(d)]
    if len(d) == 0:
        return {"n": 0, "rmse": float("nan"), "mae": float("nan"), "bias": float("nan")}
    return {
        "n": int(len(d)),
        "rmse": float(np.sqrt(np.mean(d * d))),
        "mae": float(np.mean(np.abs(d))),
        "bias": float(np.mean(d)),
    }


# ---------------------------------------------------------------------------
# Data loading, features, model fitting and prediction
# ---------------------------------------------------------------------------


def load_and_merge(local_daily_path: Path, om_csv_path: Path) -> pd.DataFrame:
    local = pd.read_csv(local_daily_path, low_memory=False)
    om = pd.read_csv(om_csv_path, low_memory=False)
    missing = [c for c in REQUIRED_OM_COLS if c not in om.columns]
    if missing:
        raise ValueError(f"Open-Meteo CSV missing required columns: {missing}")
    merged = local.merge(om[REQUIRED_OM_COLS], on="date", how="left", suffixes=("_local", "_om"))
    if len(merged) != len(local):
        raise ValueError("Merge changed row count relative to local_daily.csv.")
    for c in (
        "cloud_cover_mean_pct",
        "rel_humidity_mean_pct",
        "wind_mean_kmh",
        "wind_dir_dominant_deg",
        "surface_pressure_mean_hpa",
    ):
        if c + "_om" in merged.columns:
            merged[c] = merged[c + "_om"]
    om_cols_check = [
        c + "_om" if c + "_om" in merged.columns else c for c in REQUIRED_OM_COLS if c != "date"
    ]
    if int(merged[om_cols_check].isna().sum().sum()) > 0:
        raise ValueError("Unexpected nulls found in Open-Meteo overlap window.")
    merged["temp_midrange_c_om"] = (merged["temp_max_c_om"] + merged["temp_min_c_om"]) / 2.0
    merged["D_tmin"] = merged["temp_min_c_local"] - merged["temp_min_c_om"]
    merged["D_tmax"] = merged["temp_max_c_local"] - merged["temp_max_c_om"]
    return merged


def add_features(df: pd.DataFrame, t0: pd.Timestamp) -> pd.DataFrame:
    out = df.copy()
    dt = pd.to_datetime(out["date"])
    doy = dt.dt.dayofyear.to_numpy(dtype=float)
    omega = 2.0 * math.pi * doy / 365.25
    out["date_dt"] = dt
    out["post"] = (dt >= t0).astype(float)
    out["sin1"] = np.sin(omega)
    out["cos1"] = np.cos(omega)
    wrad = np.deg2rad(out["wind_dir_dominant_deg"].to_numpy(dtype=float))
    out["wind_sin"] = np.sin(wrad)
    out["wind_cos"] = np.cos(wrad)
    out["dtr_om"] = out["temp_max_c_om"] - out["temp_min_c_om"]
    out["month"] = dt.dt.month
    out["year"] = dt.dt.year
    out["season"] = out["month"].map(SEASONS)
    return out


def _as_bool_series(series: pd.Series) -> pd.Series:
    """Convert bool or stringified boolean columns safely without treating 'False' as True."""
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    return series.map(
        lambda v: v if isinstance(v, bool) else str(v).strip().lower() in {"true", "1"}
    ).astype(bool)


def clean_single_day_mask(df: pd.DataFrame) -> pd.Series:
    flags = df["qc_flag"].fillna("")
    notes = df["qc_note"].fillna("")
    is_sentinel = flags.str.contains("sentinel_missing_temp")
    is_rep = _as_bool_series(df["is_repeat"]) | flags.str.contains("repeat_entry")
    is_miss = df["temp_min_c_local"].isna() | df["temp_max_c_local"].isna()
    bad_note = pd.Series(False, index=df.index)
    for token in TEMP_NOTE_EXCLUSIONS:
        bad_note = bad_note | notes.str.contains(token)
    return (~is_miss) & (~is_sentinel) & (~is_rep) & (~bad_note)


def build_design_matrix(
    df: pd.DataFrame,
    cov_stats: dict[str, dict[str, float]] | None = None,
) -> tuple[np.ndarray, list[str], dict[str, dict[str, float]]]:
    """Design matrix for M3b_harm1_cov_ridge (intercept, beta_post, harm1, 6 OM covariates)."""
    n = len(df)
    post = df["post"].to_numpy(dtype=float)
    cols: list[np.ndarray] = [np.ones(n), post]
    names: list[str] = ["intercept", "beta_post"]

    for c in ("sin1", "cos1"):
        v = df[c].to_numpy(dtype=float)
        cols.extend([v, post * v])
        names.extend([c, f"post_{c}"])

    if cov_stats is None:
        cov_stats = {}
        for c in COV_COLS:
            arr = df[c].to_numpy(dtype=float)
            sd = float(np.std(arr, ddof=1))
            cov_stats[c] = {"mean": float(np.mean(arr)), "std": sd if sd > 0.0 else 1.0}

    for c in COV_COLS:
        mu = float(cov_stats[c]["mean"])
        sd = float(cov_stats[c]["std"])
        z = (df[c].to_numpy(dtype=float) - mu) / sd
        cols.extend([z, post * z])
        names.extend([c, f"post_{c}"])

    return np.column_stack(cols), names, cov_stats


def fit_m3b_ridge(
    merged: pd.DataFrame,
    *,
    t0_str: str,
    fit_start: str,
    fit_end: str,
    val_start: str,
    val_end: str,
    ridge_alpha: float,
) -> dict[str, Any]:
    """Fit M3b_harm1_cov_ridge strictly on [fit_start, fit_end] and evaluate held-out blocks."""
    t0 = pd.Timestamp(t0_str)
    clean_mask = clean_single_day_mask(merged)
    clean = add_features(merged.loc[clean_mask].sort_values("date").reset_index(drop=True), t0)

    fit_df = clean[(clean["date"] >= fit_start) & (clean["date"] <= fit_end)].copy()
    fit_df = fit_df.reset_index(drop=True)
    X, names, cov_stats = build_design_matrix(fit_df)
    y = fit_df["D_tmin"].to_numpy(dtype=float)

    beta, _, resid = fit_wls_ridge(X, y, ridge_alpha=ridge_alpha, unpenalised_cols=(0, 1))
    cov, nw_lag = newey_west_cov(X, resid, ridge_alpha=ridge_alpha, unpenalised_cols=(0, 1))
    se = np.sqrt(np.maximum(np.diag(cov), 0.0))
    rho1, n_eff = lag1_autocorr_and_neff(resid)

    # Pre- vs post-move residual variance check
    r_pre = resid[fit_df["post"].to_numpy() == 0.0]
    r_post = resid[fit_df["post"].to_numpy() == 1.0]
    v_pre = float(np.var(r_pre, ddof=1))
    v_post = float(np.var(r_post, ddof=1))

    # Blocked year validation: train on [fit_start, val_start) -> evaluate [val_start, val_end]
    tr_df = fit_df[fit_df["date"] < val_start].copy().reset_index(drop=True)
    va_df = fit_df[(fit_df["date"] >= val_start) & (fit_df["date"] <= val_end)].copy()
    va_df = va_df.reset_index(drop=True)
    X_tr, _, cs_tr = build_design_matrix(tr_df)
    y_tr = tr_df["D_tmin"].to_numpy(dtype=float)
    beta_tr, _, _ = fit_wls_ridge(X_tr, y_tr, ridge_alpha=ridge_alpha, unpenalised_cols=(0, 1))
    X_va, _, _ = build_design_matrix(va_df, cov_stats=cs_tr)
    val_metrics = rmse_mae_bias(va_df["D_tmin"].to_numpy(dtype=float) - X_va @ beta_tr)

    # Secondary IFS-era check (>= 2017-01-01)
    ifs_df = clean[clean["date"] >= "2017-01-01"].copy().reset_index(drop=True)
    X_ifs, _, _ = build_design_matrix(ifs_df, cov_stats=cov_stats)
    ifs_metrics = rmse_mae_bias(ifs_df["D_tmin"].to_numpy(dtype=float) - X_ifs @ beta)

    b_post_idx = names.index("beta_post")
    b_post = float(beta[b_post_idx])
    se_post = float(se[b_post_idx])

    return {
        "model": "M3b_harm1_cov_ridge",
        "t0": t0_str,
        "ridge_alpha": float(ridge_alpha),
        "fit_window": f"{fit_start} to {fit_end}",
        "n_fit": int(len(fit_df)),
        "n_fit_pre": int(len(r_pre)),
        "n_fit_post": int(len(r_post)),
        "coefficients": {k: round(float(v), 6) for k, v in zip(names, beta)},
        "se_hac": {k: round(float(v), 6) for k, v in zip(names, se)},
        "covariate_standardisation": {
            k: {"mean": round(float(v["mean"]), 6), "std": round(float(v["std"]), 6)}
            for k, v in cov_stats.items()
        },
        "beta_post_c": round(b_post, 6),
        "beta_post_se_hac": round(se_post, 6),
        "beta_post_ci95": [round(b_post - 1.96 * se_post, 6), round(b_post + 1.96 * se_post, 6)],
        "lag1_rho": round(rho1, 4),
        "n_eff": round(n_eff, 1),
        "nw_lag": int(nw_lag),
        "residual_sd_pre_c": round(math.sqrt(v_pre), 4),
        "residual_sd_post_c": round(math.sqrt(v_post), 4),
        "variance_ratio_post_over_pre": round(v_post / v_pre, 4),
        "val_2012_2016": {
            k: round(v, 4) if isinstance(v, float) else v for k, v in val_metrics.items()
        },
        "ifs_2017_2026": {
            k: round(v, 4) if isinstance(v, float) else v for k, v in ifs_metrics.items()
        },
    }


def predict_delta_from_params(params: dict[str, Any], df: pd.DataFrame) -> np.ndarray:
    """Predict Delta_t = E[D_post - D_pre | x_t] from locked parameter dictionary."""
    t0 = pd.Timestamp(params["breakpoint_date"])
    feat = add_features(df, t0)
    X, names, _ = build_design_matrix(feat, cov_stats=params["covariate_standardisation"])
    coefs = params["coefficients"]
    delta = np.zeros(len(feat), dtype=float)
    for name in names:
        if name == "beta_post":
            delta = delta + float(coefs[name])
        elif name.startswith("post_"):
            base_name = name[len("post_") :]
            base_idx = names.index(base_name)
            delta = delta + float(coefs[name]) * X[:, base_idx]
    return delta


def apply_homogenisation(
    merged: pd.DataFrame,
    params: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Produce standalone companion dataframe preserving raw columns and NaNs."""
    ordered = merged.sort_values("date").reset_index(drop=True)
    t0_str = str(params["breakpoint_date"])
    early_end_str = str(params["early_era_end_date"])
    apply_start_str = str(params["apply_start_date"])
    anchor = str(params["anchor_direction"])
    model_name = str(params["model"])

    if anchor not in ("post_break", "pre_break"):
        raise ValueError(f"Unsupported anchor_direction: {anchor}")

    delta = predict_delta_from_params(params, ordered)

    dates = ordered["date"].astype(str)
    flags = ordered["qc_flag"].fillna("")
    is_sentinel = flags.str.contains("sentinel_missing_temp").to_numpy()
    is_rep = (_as_bool_series(ordered["is_repeat"]) | flags.str.contains("repeat_entry")).to_numpy()
    is_valid_obs = (
        ordered["temp_min_c_local"].notna().to_numpy()
        & ordered["temp_max_c_local"].notna().to_numpy()
        & (~is_sentinel)
    )
    can_homog = is_valid_obs & (~is_rep)

    is_early = (dates <= early_end_str).to_numpy()
    is_mid = ((dates >= apply_start_str) & (dates < t0_str)).to_numpy()
    is_post = (dates >= t0_str).to_numpy()

    if anchor == "post_break":
        homog_applied = can_homog & is_mid
        adj_tmin = np.where(homog_applied, delta, np.where(can_homog, 0.0, np.nan))
    else:
        homog_applied = can_homog & is_post
        adj_tmin = np.where(homog_applied, -delta, np.where(can_homog, 0.0, np.nan))

    adj_tmax = np.where(can_homog, 0.0, np.nan)
    raw_tmin = ordered["temp_min_c_local"].to_numpy(dtype=float)
    raw_tmax = ordered["temp_max_c_local"].to_numpy(dtype=float)
    raw_mid = ordered["temp_midrange_c"].to_numpy(dtype=float)

    # Round adjusted outputs cleanly to 2 dp (matching pipeline metric_decimals)
    tmin_homog = np.where(can_homog, np.round(raw_tmin + adj_tmin, 2), np.nan)
    tmax_homog = np.where(can_homog, np.round(raw_tmax + adj_tmax, 2), np.nan)
    mid_homog = np.where(can_homog, np.round((tmin_homog + tmax_homog) / 2.0, 2), np.nan)

    homog_era = np.where(
        is_early,
        "pre_1983_12_early",
        np.where(is_mid, "pre_2005_move", "post_2005_move"),
    )
    homog_note = np.where(
        ~is_valid_obs,
        "missing_or_sentinel_not_adjusted",
        np.where(
            is_rep,
            "multi_day_repeat_anchor_not_adjusted",
            np.where(
                is_early,
                "pre_1983_12_cool_era_not_adjusted",
                np.where(
                    homog_applied,
                    f"adjusted_to_{anchor}_using_{model_name}",
                    "anchor_era_unadjusted",
                ),
            ),
        ),
    )

    out = pd.DataFrame(
        {
            "date": dates,
            "temp_min_c": raw_tmin,
            "temp_max_c": raw_tmax,
            "temp_midrange_c": raw_mid,
            "temp_min_homog_c": tmin_homog,
            "temp_max_homog_c": tmax_homog,
            "temp_midrange_homog_c": mid_homog,
            "homog_adj_tmin_c": np.round(adj_tmin, 3),
            "homog_adj_tmax_c": np.round(adj_tmax, 3),
            "homog_model": model_name,
            "homog_anchor": anchor,
            "homog_era": homog_era,
            "homog_weight": 1.0,
            "homog_applied": homog_applied.astype(bool),
            "homog_note": homog_note,
        }
    )[HOMOG_COLUMNS]

    anchor_mask = is_post if anchor == "post_break" else is_mid
    counts = {
        "total_rows": int(len(out)),
        "adjusted_rows": int(homog_applied.sum()),
        "early_era_unadjusted_obs_rows": int((can_homog & is_early).sum()),
        "anchor_era_unadjusted_obs_rows": int((can_homog & anchor_mask).sum()),
        "repeat_unadjusted_rows": int((is_valid_obs & is_rep).sum()),
        "missing_or_sentinel_nan_rows": int((~is_valid_obs).sum()),
    }
    return out, counts


def run_homogenisation(
    *,
    config_path: Path,
    local_daily_path: Path,
    om_csv_path: Path,
    output_dir: Path,
    update_checksums: bool = True,
    refit: bool = False,
    allow_updated_reference: bool = False,
) -> tuple[Path, Path, dict[str, Any]]:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    hcfg = cfg["homogenisation_2004_shift"]
    station_id = cfg["station"]["station_id"]

    om_sha = sha256_file(om_csv_path)
    expected_sha = str(hcfg["reference_sha256"])
    sha_matches_locked = om_sha == expected_sha
    if not sha_matches_locked:
        if not allow_updated_reference:
            raise ValueError(
                f"Open-Meteo reference SHA-256 mismatch for {om_csv_path.name}: "
                f"got {om_sha}, expected {expected_sha}"
            )
        print(
            f"Warning: {om_csv_path.name} SHA-256 changed ({om_sha[:12]}... vs locked "
            f"{expected_sha[:12]}...); continuing because --allow-updated-reference was set."
        )

    merged = load_and_merge(local_daily_path, om_csv_path)
    fit_summary: dict[str, Any] | None = None
    if refit:
        fit_summary = fit_m3b_ridge(
            merged,
            t0_str=hcfg["breakpoint_date"],
            fit_start=hcfg["fit_window_start"],
            fit_end=hcfg["fit_window_end"],
            val_start=hcfg["primary_validation_start"],
            val_end=hcfg["primary_validation_end"],
            ridge_alpha=float(hcfg["ridge_alpha"]),
        )
        active_params = {
            **hcfg,
            "beta_post_c": fit_summary["beta_post_c"],
            "beta_post_se_hac": fit_summary["beta_post_se_hac"],
            "beta_post_ci95": fit_summary["beta_post_ci95"],
            "coefficients": fit_summary["coefficients"],
            "se_hac": fit_summary["se_hac"],
            "covariate_standardisation": fit_summary["covariate_standardisation"],
        }
    else:
        active_params = hcfg

    if not refit and sha_matches_locked:
        run_status = "approved_gate_c_locked"
    elif refit and sha_matches_locked:
        run_status = "refit_locked_reference"
    elif refit:
        run_status = "refit_updated_reference"
    else:
        run_status = "applied_locked_params_updated_reference"

    homog_df, counts = apply_homogenisation(merged, active_params)

    csv_path = output_dir / f"{station_id}_daily_homogenised.csv"
    meta_path = output_dir / f"{station_id}_homog_metadata.json"
    atomic_write_csv(csv_path, homog_df)

    metadata = {
        "schema_version": cfg["schema_version"],
        "station_id": station_id,
        "status": run_status,
        "reference_mode": hcfg["reference_mode"],
        "reference_dataset": {
            "path": hcfg["reference_path"],
            "sha256": om_sha,
            "locked_fit_sha256": expected_sha,
            "sha256_matches_locked_fit": sha_matches_locked,
            "station_latitude": cfg["station"]["latitude"],
            "station_longitude": cfg["station"]["longitude"],
            "station_elevation_m": cfg["station"]["elevation_m"],
            "obs_time_note": cfg["station"]["obs_time_note_default"],
            "om_daily_window": "UTC 00:00-23:00",
            "era5_to_ifs_transition_date": "2017-01-01",
            "ifs_caveat": (
                "Open-Meteo blends higher-resolution IFS (~9 km) from 2017-01-01 onwards; "
                "all homogenisation parameters are fitted strictly on pure ERA5 (<= 2016-12-31)."
            ),
            "attribution": cfg["open_meteo_deliverable"]["attribution"],
        },
        "model": hcfg["model"],
        "ridge_alpha": hcfg["ridge_alpha"],
        "breakpoint_date": hcfg["breakpoint_date"],
        "early_era_end_date": hcfg["early_era_end_date"],
        "apply_start_date": hcfg["apply_start_date"],
        "fit_window": f"{hcfg['fit_window_start']} to {hcfg['fit_window_end']}",
        "primary_validation_block": (
            f"{hcfg['primary_validation_start']} to {hcfg['primary_validation_end']}"
        ),
        "anchor_direction": hcfg["anchor_direction"],
        "kernel_weighting": hcfg["kernel_weighting"],
        "variance_weighting": hcfg["variance_weighting"],
        "tmax_adjustment": hcfg["tmax_adjustment"],
        "beta_post_c": active_params.get("beta_post_c", hcfg["beta_post_c"]),
        "beta_post_se_hac": active_params.get("beta_post_se_hac", hcfg["beta_post_se_hac"]),
        "beta_post_ci95": active_params.get("beta_post_ci95", hcfg["beta_post_ci95"]),
        "coefficients": active_params["coefficients"],
        "se_hac": active_params["se_hac"],
        "covariate_standardisation": active_params["covariate_standardisation"],
        "validation_summary": (
            {
                "n_fit": fit_summary["n_fit"],
                "n_fit_pre": fit_summary["n_fit_pre"],
                "n_fit_post": fit_summary["n_fit_post"],
                "val_2012_2016": fit_summary["val_2012_2016"],
                "ifs_2017_2026": fit_summary["ifs_2017_2026"],
                "lag1_rho": fit_summary["lag1_rho"],
                "n_eff": fit_summary["n_eff"],
                "nw_lag": fit_summary["nw_lag"],
                "residual_sd_pre_c": fit_summary["residual_sd_pre_c"],
                "residual_sd_post_c": fit_summary["residual_sd_post_c"],
                "variance_ratio_post_over_pre": fit_summary["variance_ratio_post_over_pre"],
            }
            if fit_summary is not None
            else hcfg.get("validation_summary", {})
        ),
        "output_file": csv_path.name,
        "output_sha256": sha256_file(csv_path),
        "row_counts": counts,
        "strict_separation_note": (
            "Standalone companion dataset. Kept strictly separate from local_daily.csv, "
            "local_daily_simple.csv, local_daily_filled.csv, local_daily_modelled.csv, "
            "and local_monthly.csv."
        ),
    }
    atomic_write_json(meta_path, metadata)

    if update_checksums:
        cs_path = output_dir / f"{station_id}_checksums.sha256"
        update_checksums_append_only(cs_path, [csv_path, meta_path])

    return csv_path, meta_path, metadata


def verify_idempotence(
    config_path: Path,
    local_daily_path: Path,
    om_csv_path: Path,
    *,
    refit: bool = False,
    allow_updated_reference: bool = False,
) -> None:
    with tempfile.TemporaryDirectory(prefix="yattonweather_homog_idem_") as tmp_dir:
        base = Path(tmp_dir)
        csv_a, meta_a, _ = run_homogenisation(
            config_path=config_path,
            local_daily_path=local_daily_path,
            om_csv_path=om_csv_path,
            output_dir=base / "run_a",
            update_checksums=False,
            refit=refit,
            allow_updated_reference=allow_updated_reference,
        )
        csv_b, meta_b, _ = run_homogenisation(
            config_path=config_path,
            local_daily_path=local_daily_path,
            om_csv_path=om_csv_path,
            output_dir=base / "run_b",
            update_checksums=False,
            refit=refit,
            allow_updated_reference=allow_updated_reference,
        )
        if sha256_file(csv_a) != sha256_file(csv_b):
            raise AssertionError("Idempotence mismatch on local_daily_homogenised.csv")
        if sha256_file(meta_a) != sha256_file(meta_b):
            raise AssertionError("Idempotence mismatch on local_homog_metadata.json")
    print("HOMOGENISATION IDEMPOTENCE VERIFIED: CSV and metadata SHA-256 match identically.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate standalone homogenised companion CSV for the 2005-01-01 shift."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--local-daily", default="data/local/local_daily.csv")
    parser.add_argument("--open-meteo-csv", default="data/open_meteo/yatton.csv")
    parser.add_argument("--output-dir", default="data/local")
    parser.add_argument("--refit", action="store_true")
    parser.add_argument(
        "--allow-updated-reference",
        action="store_true",
        help="Warn rather than fail if Open-Meteo reference CSV SHA-256 differs from locked fit.",
    )
    parser.add_argument("--no-checksum-update", action="store_true")
    parser.add_argument("--verify-idempotence", action="store_true")
    args = parser.parse_args(argv)

    cfg_path = Path(args.config)
    local_path = Path(args.local_daily)
    om_path = Path(args.open_meteo_csv)
    out_dir = Path(args.output_dir)

    if args.verify_idempotence:
        verify_idempotence(
            cfg_path,
            local_path,
            om_path,
            refit=args.refit,
            allow_updated_reference=args.allow_updated_reference,
        )
        return 0

    csv_path, meta_path, meta = run_homogenisation(
        config_path=cfg_path,
        local_daily_path=local_path,
        om_csv_path=om_path,
        output_dir=out_dir,
        update_checksums=not args.no_checksum_update,
        refit=args.refit,
        allow_updated_reference=args.allow_updated_reference,
    )
    print(
        f"Wrote {csv_path} ({meta['row_counts']['total_rows']} rows, "
        f"{meta['row_counts']['adjusted_rows']} adjusted) and {meta_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
