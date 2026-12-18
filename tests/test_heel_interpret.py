"""Heel-raise interpret table → type + recommend oids."""

from app.core.heel_interpret import (
    FLEXIBLE_CONTROLLED,
    LATERAL_COMP,
    NORMAL,
    RIGID_FLAT,
    TIB_POST_WEAK,
    classify,
    enrich_summary,
)


def test_classify_matches_table():
    assert classify(2.0, -4.0, -6.0) == NORMAL
    assert classify(8.0, -2.0, -10.0) == FLEXIBLE_CONTROLLED
    assert classify(9.0, 4.0, -2.0) == TIB_POST_WEAK
    assert classify(10.0, 9.5, -0.5) == RIGID_FLAT
    assert classify(8.0, -8.0, -16.0) == LATERAL_COMP


def test_enrich_summary_adds_copy_and_oids():
    summary = {
        "L": {
            "median_baseline": 8.0,
            "median_peak": -2.0,
            "median_delta": -10.0,
            "result": "inverts",
        },
        "R": {
            "median_baseline": 10.0,
            "median_peak": 9.5,
            "median_delta": -0.4,
            "result": "insufficient_inversion",
        },
        "asym": 0.0,
        "asym_flag": False,
    }
    out = enrich_summary(summary)
    assert out["L"]["type"] == FLEXIBLE_CONTROLLED
    assert out["L"]["label"].startswith("柔軟")
    assert 26 in out["L"]["recommend_oids"]
    assert out["R"]["type"] == RIGID_FLAT
    assert out["R"]["recommend_oids"] == []


def test_enrich_fills_medians_from_rows_when_missing():
    summary = {
        "L": {"median_delta": -10.0, "result": "inverts"},
        "R": {"median_delta": None, "result": "insufficient_inversion"},
    }
    rows = [
        {
            "side": "L",
            "valid": True,
            "suspicious": False,
            "baseline_angle": 8.0,
            "peak_angle": -2.0,
            "delta_angle": -10.0,
        }
    ]
    out = enrich_summary(summary, rows)
    assert out["L"]["median_baseline"] == 8.0
    assert out["L"]["type"] == FLEXIBLE_CONTROLLED
