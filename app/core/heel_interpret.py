"""Enrich heel-raise summary with provisional type labels and exercise oids.

Angle sign: positive = eversion, negative = inversion. Thresholds mirror
``heel_raise_exp`` config; keep them in sync when tuning.
"""

from __future__ import annotations

from typing import Any

# Degrees — same provisional values as heel_raise_exp/src/config.py
INVERSION_MIN_DEG = 3.0
EVERSION_REST_DEG = 5.0
NEUTRAL_PEAK_DEG = 0.0
DELTA_NEAR_ZERO_DEG = 1.5
DELTA_LARGE_DEG = 12.0

NORMAL = "normal"
FLEXIBLE_CONTROLLED = "flexible_controlled"
TIB_POST_WEAK = "tib_post_weak"
RIGID_FLAT = "rigid_flat"
LATERAL_COMP = "lateral_comp"
UNKNOWN = "unknown"

# oid list matches foot helper exercise catalog (video_path already filled).
RECOMMEND_OIDS: dict[str, list[int]] = {
    NORMAL: [],
    FLEXIBLE_CONTROLLED: [26, 27, 34],  # 短足 + 彈力帶足內翻
    TIB_POST_WEAK: [34, 31, 33],  # 脛後肌／提踵
    RIGID_FLAT: [],
    LATERAL_COMP: [32, 27],  # 單腳提踵（大拇趾發力）+ 站姿短足
    UNKNOWN: [],
}

META: dict[str, dict[str, str]] = {
    NORMAL: {
        "label": "正常",
        "meaning": "足弓結構與控制大致正常",
        "advice": "暫不特別推薦矯正動作；維持活動即可。",
    },
    FLEXIBLE_CONTROLLED: {
        "label": "柔軟型扁平足（控制良好）",
        "meaning": "靜止時足弓易塌，但踮腳時能主動抬起",
        "advice": "建議足內在肌、脛後肌訓練。",
    },
    TIB_POST_WEAK: {
        "label": "脛後肌無力傾向",
        "meaning": "靜止外翻偏大，踮腳時抬不起足弓／到不了中立",
        "advice": "建議脛後肌訓練；若單腳踮不起來，請就醫評估。",
    },
    RIGID_FLAT: {
        "label": "僵硬型扁平足傾向",
        "meaning": "靜止外翻偏大，踮腳時角度幾乎不變（結構性可能較高）",
        "advice": "不建議自行加重訓練，請就醫評估。",
    },
    LATERAL_COMP: {
        "label": "外側代償傾向",
        "meaning": "靜止外翻，踮腳時大幅內翻，重心可能滾向外側趾",
        "advice": "練習大拇趾發力的踮腳，並搭配足弓控制。",
    },
    UNKNOWN: {
        "label": "資料不足",
        "meaning": "有效次數太少或角度無法可靠分類",
        "advice": "請確認標註後再測一次。",
    },
}


def classify(
    median_baseline: float | None,
    median_peak: float | None,
    median_delta: float | None,
) -> str:
    if median_baseline is None or median_delta is None:
        return UNKNOWN

    rest_everted = median_baseline > EVERSION_REST_DEG
    almost_flat_delta = abs(median_delta) < DELTA_NEAR_ZERO_DEG
    inverts = median_delta <= -INVERSION_MIN_DEG
    large_invert = median_delta <= -DELTA_LARGE_DEG
    peak_still_everted = median_peak is not None and median_peak > NEUTRAL_PEAK_DEG

    if not rest_everted:
        return NORMAL if inverts else UNKNOWN

    if almost_flat_delta:
        return RIGID_FLAT

    if inverts:
        return LATERAL_COMP if large_invert else FLEXIBLE_CONTROLLED

    if peak_still_everted or not inverts:
        return TIB_POST_WEAK

    return UNKNOWN


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return float(ordered[mid - 1] + ordered[mid]) / 2.0


def _fill_medians_from_rows(block: dict[str, Any], side: str, rows: list[dict] | None) -> None:
    if block.get("median_baseline") is not None and block.get("median_peak") is not None:
        return
    if not rows:
        return
    baselines: list[float] = []
    peaks: list[float] = []
    for row in rows:
        if row.get("side") != side:
            continue
        if not row.get("valid") or row.get("suspicious"):
            continue
        if row.get("baseline_angle") is None or row.get("peak_angle") is None:
            continue
        baselines.append(float(row["baseline_angle"]))
        peaks.append(float(row["peak_angle"]))
    if block.get("median_baseline") is None:
        block["median_baseline"] = _median(baselines)
    if block.get("median_peak") is None:
        block["median_peak"] = _median(peaks)


def enrich_side(block: dict[str, Any], side: str, rows: list[dict] | None = None) -> dict[str, Any]:
    """Add type / copy / recommend_oids on a side summary block (mutates and returns)."""
    _fill_medians_from_rows(block, side, rows)
    type_code = block.get("type")
    if type_code not in META:
        type_code = classify(
            block.get("median_baseline"),
            block.get("median_peak"),
            block.get("median_delta"),
        )
        block["type"] = type_code
    meta = META[type_code]
    block["label"] = meta["label"]
    block["meaning"] = meta["meaning"]
    block["advice"] = meta["advice"]
    block["recommend_oids"] = list(RECOMMEND_OIDS.get(type_code, []))
    return block


def enrich_summary(summary: dict[str, Any] | None, rows: list[dict] | None = None) -> dict[str, Any] | None:
    if not summary:
        return summary
    for side in ("L", "R"):
        block = summary.get(side)
        if isinstance(block, dict):
            enrich_side(block, side, rows)
    return summary
