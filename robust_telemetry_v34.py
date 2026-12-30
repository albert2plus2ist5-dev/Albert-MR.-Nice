"""
robust_telemetry_v34.py
Робастная телеметрия высоких размерностей (линия Романа Вершинина, v3.4 hardened, без смайликов).
СТРОГИЙ КАРАНТИН: все статистические оцениватели запрещены на жизненных категориях S-1!
"""

import math
from typing import Any, Dict, Sequence
import numpy as np

from statements_core_v1 import FORBIDDEN_STATISTICAL_DOMAIN
from qbit_s123_pilot_validator_v3_2 import EPS, LayerStatus, _strict_float


def median_of_means_v34(
    values: Sequence[float],
    n_blocks: int = 5,
    domain_tag: str = "s3_bus_residual",
) -> float:
    if domain_tag in FORBIDDEN_STATISTICAL_DOMAIN:
        raise ValueError(f"КАРАНТИН S-1: Median-of-Means запрещён для '{domain_tag}'")
    parsed = []
    for v in values:
        ok, fv = _strict_float(v)
        if not ok:
            raise ValueError("некорректное или булево значение в Median-of-Means")
        parsed.append(fv)
    if not parsed:
        raise ValueError("пустой ряд для Median-of-Means")
    arr = np.asarray(parsed, dtype=float)
    k = max(1, min(int(n_blocks), arr.size))
    blocks = np.array_split(arr, k)
    return float(np.median([float(np.mean(b)) for b in blocks if b.size > 0]))


def _exact_two_sided_sign_pvalue(pos_cnt: int, neg_cnt: int) -> float:
    n = pos_cnt + neg_cnt
    if n == 0:
        return 1.0
    k = min(pos_cnt, neg_cnt)
    cdf = sum(math.comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(1.0, 2.0 * cdf)


def _estimate_lag1_autocorr_pos(arr: np.ndarray, max_rho: float = 0.85) -> float:
    if arr.size < 4:
        return 0.0
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med))) + 1e-9
    clipped = np.clip(arr, med - 4.0 * mad, med + 4.0 * mad)
    xc = clipped - float(np.mean(clipped))
    denom = float(np.sum(xc ** 2))
    if denom <= 1e-12:
        return 0.0
    rho = float(np.sum(xc[:-1] * xc[1:]) / denom)
    return max(0.0, min(max_rho, rho))


def bernstein_drift_detector_v34(
    residuals_rel: Sequence[float],
    *,
    sigma_meter: float = 0.01,
    bound_m: float = 0.05,
    delta_prob: float = 0.005,
    min_effect: float = 0.008,
    domain_tag: str = "s3_bus_residual",
) -> Dict[str, Any]:
    if domain_tag in FORBIDDEN_STATISTICAL_DOMAIN:
        return {
            "status": LayerStatus.INVALID.value,
            "passed": False,
            "systematic_drift": False,
            "reason": f"КАРАНТИН S-1: детектор Бернштейна запрещён для '{domain_tag}'",
        }

    ok_s, sig = _strict_float(sigma_meter)
    ok_m, m_val = _strict_float(bound_m)
    ok_d, d_val = _strict_float(delta_prob)
    if (not ok_s) or (not ok_m) or (not ok_d) or sig <= 0.0 or m_val <= 0.0 or not (0.0 < d_val < 0.5):
        return {"status": LayerStatus.INVALID.value, "passed": False, "systematic_drift": False, "reason": "некорректные параметры"}

    vals = []
    for x in residuals_rel:
        ok_x, fx = _strict_float(x)
        if not ok_x:
            return {"status": LayerStatus.INVALID.value, "passed": False, "systematic_drift": False, "reason": "некорректные/булевы невязки"}
        vals.append(fx)
    if len(vals) < 5:
        return {"status": LayerStatus.INCOMPLETE.value, "passed": False, "systematic_drift": False, "reason": "мало наблюдений (нужно >= 5)"}

    arr = np.asarray(vals, dtype=float)
    n = int(arr.size)
    mean_r = float(np.mean(arr))
    mom_r = median_of_means_v34(vals, n_blocks=min(5, n), domain_tag=domain_tag)

    rho_pos = _estimate_lag1_autocorr_pos(arr)
    n_eff = max(2.0, float(n) * (1.0 - rho_pos) / (1.0 + rho_pos))

    log_term = math.log(2.0 / d_val)
    r_bernstein = math.sqrt(2.0 * (sig ** 2) * log_term / n_eff) + (2.0 * m_val * log_term) / (3.0 * n_eff)
    r_subgauss = sig * math.sqrt(2.0 * log_term / n_eff)
    r_mom = r_subgauss * 1.2533
    no_extreme_spikes = bool(np.max(np.abs(arr)) <= max(m_val, 3.0 * sig + abs(mean_r)))

    pos_c = int(np.sum(arr > 1e-9))
    neg_c = int(np.sum(arr < -1e-9))
    p_sign = _exact_two_sided_sign_pvalue(pos_c, neg_c)

    trig_bern = abs(mean_r) > r_bernstein + EPS
    trig_sg = no_extreme_spikes and (abs(mean_r) > r_subgauss + EPS)
    trig_mom = abs(mom_r) > max(r_mom, min_effect) + EPS
    trig_sign = (rho_pos <= 0.35) and (p_sign < d_val) and (abs(mom_r) >= min_effect - EPS)

    drift = bool(trig_bern or trig_sg or trig_mom or trig_sign)
    reasons = []
    if trig_bern:
        reasons.append(f"пробит радиус Бернштейна (|mean|={abs(mean_r):.4f} > {r_bernstein:.4f})")
    if trig_sg:
        reasons.append(f"пробит субгауссов радиус Хёфдинга (|mean|={abs(mean_r):.4f} > {r_subgauss:.4f})")
    if trig_mom:
        reasons.append(f"пробит робастный MoM-порог (|MoM|={abs(mom_r):.4f} > {r_mom:.4f})")
    if trig_sign:
        reasons.append(f"однонаправленный сдвиг знаков ({pos_c}+/{neg_c}-, p={p_sign:.5f})")

    return {
        "status": (LayerStatus.INVALID if drift else LayerStatus.PASS).value,
        "passed": not drift,
        "systematic_drift": drift,
        "ogas_audit_required": drift,
        "n": n,
        "rho_lag1": round(rho_pos, 4),
        "n_eff": round(n_eff, 2),
        "mean_residual": round(mean_r, 6),
        "mom_residual": round(mom_r, 6),
        "r_bernstein": round(r_bernstein, 6),
        "r_subgaussian": round(r_subgauss, 6),
        "r_mom": round(r_mom, 6),
        "p_sign": round(p_sign, 6),
        "triggers": reasons,
    }
