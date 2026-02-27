# qc_engine.py
from __future__ import annotations

from typing import List, Dict


def sdi(value: float, mean: float, sd: float) -> float:
    """Standard Deviation Index (z-score)."""
    if sd == 0:
        return 0.0
    return (value - mean) / sd


def cv_percent(sd: float, mean: float) -> float:
    """Coefficient of Variation %."""
    return (sd / mean) * 100 if mean != 0 else float("nan")


def _sign(x: float) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def westgard_flags(values: List[float], mean: float, sd: float) -> Dict[str, bool]:
    """
    Compute Westgard rules over a time-ordered series of QC values.
    Returns flags for the whole series (not per-point).
    """
    if sd == 0 or not values:
        return {
            "12s_warning": False,
            "13s": False,
            "22s": False,
            "R4s": False,
            "41s": False,
            "10x": False,
        }

    z_scores = [sdi(v, mean, sd) for v in values]

    flags = {
        "12s_warning": any(2 <= abs(z) < 3 for z in z_scores),
        "13s": any(abs(z) >= 3 for z in z_scores),
        "22s": False,
        "R4s": False,
        "41s": False,
        "10x": False,
    }

    n = len(z_scores)

    # 2-2s and R-4s (need consecutive points)
    for i in range(1, n):
        z1, z2 = z_scores[i - 1], z_scores[i]
        if abs(z1) >= 2 and abs(z2) >= 2 and _sign(z1) == _sign(z2) and _sign(z1) != 0:
            flags["22s"] = True
        if _sign(z1) != 0 and _sign(z2) != 0 and _sign(z1) != _sign(z2) and abs(z1 - z2) >= 4:
            flags["R4s"] = True

    # 4-1s (window of 4)
    for i in range(3, n):
        w = z_scores[i - 3 : i + 1]
        if all(abs(z) >= 1 for z in w) and len({_sign(z) for z in w}) == 1 and _sign(w[0]) != 0:
            flags["41s"] = True

    # 10x (window of 10 on same side of mean; ignore zeros)
    for i in range(9, n):
        w = z_scores[i - 9 : i + 1]
        signs = [_sign(z) for z in w]
        if 0 not in signs and len(set(signs)) == 1:
            flags["10x"] = True

    return flags


def qc_status(flags: dict) -> str:
    """
    GREEN: no rules
    YELLOW: only 1-2s warning
    RED: any reject rule triggered
    """
    red = any(flags.get(k) for k in ["13s", "22s", "R4s", "41s", "10x"])
    if red:
        return "RED"
    if flags.get("12s_warning"):
        return "YELLOW"
    return "GREEN"


def rule_definitions():
    return {
        "12s_warning": ("1-2s", "Warning", "A single control result exceeds ±2 SD (warning)."),
        "13s": ("1-3s", "Reject", "A single control result exceeds ±3 SD (out-of-control)."),
        "22s": ("2-2s", "Reject", "Two consecutive results exceed ±2 SD on the same side (systematic error)."),
        "R4s": ("R-4s", "Reject", "Two consecutive results differ by more than 4 SD (random error)."),
        "41s": ("4-1s", "Reject", "Four consecutive results exceed ±1 SD on the same side (shift)."),
        "10x": ("10x", "Reject", "Ten consecutive results fall on the same side of the mean (bias/shift)."),
    }


def recommendations(flags: dict) -> list[str]:
    recs: list[str] = []

    if flags.get("13s"):
        recs.append(
            "Reject run (1-3s). Re-run QC. Investigate random error: aspiration/pipetting, bubbles, probe/ISE instability, sample mixing."
        )
    if flags.get("22s"):
        recs.append(
            "Possible systematic error (2-2s). Review calibration, reagent lot, control lot/targets, temperature, and maintenance logs."
        )
    if flags.get("R4s"):
        recs.append(
            "Random error likely (R-4s). Inspect sampling, bubbles/clots, mixing, intermittent sensor issues. Re-run both levels if possible."
        )
    if flags.get("41s"):
        recs.append(
            "Shift detected (4-1s). Review recent calibration/maintenance/reagent change. Consider recalibration."
        )
    if flags.get("10x"):
        recs.append(
            "Bias/mean shift (10x). Verify assigned mean/SD, check calibration drift, review lot changes; consider recalibration."
        )

    if flags.get("12s_warning") and not any(flags.get(k) for k in ["13s", "22s", "R4s", "41s", "10x"]):
        recs.append("Warning (1-2s). Continue but monitor next runs; if repeated or other rules trigger, investigate.")

    if not recs:
        recs.append("In-control. Continue routine QC monitoring.")

    return recs