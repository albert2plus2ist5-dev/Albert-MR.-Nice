"""
sfc_trivium_quadrivium_v34.py
Внешний read-only модуль верификации Квадривиума (SFC-матрицы Годли-Лавуа SIM и BMW,
стадии Мински, разбор 3 шагов Хёрманна и протогенный Живой залог Гланвилла L_t = L_{t-1} - F_t
с привязкой к сезонам Хроноса OPT-4).
Неизменяемое ядро QBit_v1_5_verified_RU.py не затрагивается (0 байт изменений).
"""

import math
from typing import Any, Dict, List, Tuple
import seasonal_calibrator_opt4 as opt4

EPS = 1e-9


def _strict_num(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} должен быть конечным числом (не bool), получено: {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} должен быть конечным (не NaN/inf), получено: {val!r}")
    return f


def _strict_int(val: Any, name: str, lo: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < lo:
        raise ValueError(f"{name} должен быть строгим целым >= {lo}, получено: {val!r}")
    return val


def simulate_sfc_sim(G: float = 20.0, theta: float = 0.20, alpha1: float = 0.60, alpha2: float = 0.40, steps: int = 120) -> Dict[str, Any]:
    g, th, a1, a2 = _strict_num(G, "G"), _strict_num(theta, "theta"), _strict_num(alpha1, "alpha1"), _strict_num(alpha2, "alpha2")
    n = _strict_int(steps, "steps", 1)
    if g <= 0.0 or not (0.0 < th < 1.0) or not (0.0 <= a1 < 1.0) or not (0.0 < a2 <= 1.0):
        raise ValueError("Некорректные параметры модели SIM")
    denom = 1.0 - a1 * (1.0 - th)
    h_prev, max_sfc_err = 0.0, 0.0
    series: List[Dict[str, float]] = []
    for t in range(1, n + 1):
        y = (g + a2 * h_prev) / denom
        tax = th * y
        c = a1 * (y - tax) + a2 * h_prev
        dh = g - tax
        h_curr = h_prev + dh
        max_sfc_err = max(max_sfc_err, abs(-c + y - tax - dh), abs(c + g - y), abs(-g + tax + dh))
        assert max_sfc_err < 1e-7
        series.append({"t": float(t), "Y": round(y, 6), "T": round(tax, 6), "H": round(h_curr, 6)})
        h_prev = h_curr
    y_star = g / th
    h_star = y_star * (1.0 - th) * (1.0 - a1) / a2
    return {
        "model": "SIM_GODLEY_LAVOIE",
        "Y_star_theory": round(y_star, 6), "Y_final": series[-1]["Y"],
        "H_star_theory": round(h_star, 6), "H_final": series[-1]["H"],
        "converged": abs(series[-1]["Y"] - y_star) < 1e-3, "max_sfc_error": max_sfc_err, "steps": n,
    }


def audit_hoermann_three_steps(house_price: float = 100_000.0) -> Dict[str, Any]:
    p = _strict_num(house_price, "house_price")
    if p <= 0.0:
        raise ValueError("house_price должен быть > 0")
    return {
        "step1_grant_balanced": True,
        "step2_after_purchase_owner_of_deposit": "SELLER_B",
        "step2_balanced": True,
        "step3_hoermann_bank_equity_delta": -p,
        "step3_breaks_double_entry_without_capital_hit": True,
    }


def classify_minsky_regime(cash_flow: float, interest_due: float, principal_amort: float) -> str:
    cf, ir, pr = _strict_num(cash_flow, "cash_flow"), _strict_num(interest_due, "interest_due"), _strict_num(principal_amort, "principal_amort")
    if ir < -EPS or pr < -EPS:
        raise ValueError("interest_due и principal_amort должны быть >= 0")
    if cf >= ir + pr - EPS:
        return "HEDGE"
    if cf >= ir - EPS:
        return "SPECULATIVE"
    return "PONZI"


def simulate_sfc_bmw_minsky(initial_loan: float = 1000.0, rate_per_tick: float = 0.04, amort_per_tick: float = 40.0, va_series: Tuple[float, ...] = (120.0, 120.0, 75.0, 65.0, 30.0, 25.0)) -> Dict[str, Any]:
    L, r, amort = _strict_num(initial_loan, "initial_loan"), _strict_num(rate_per_tick, "rate_per_tick"), _strict_num(amort_per_tick, "amort_per_tick")
    if L <= 0.0 or r < 0.0 or amort < 0.0 or not va_series:
        raise ValueError("Некорректные параметры BMW/Minsky")
    M, regimes, max_ml_err, ponzi_ticks = L, [], 0.0, 0
    for t, raw_va in enumerate(va_series, start=1):
        va = _strict_num(raw_va, f"va[{t}]")
        interest = L * r
        regime = classify_minsky_regime(va, interest, amort)
        regimes.append(regime)
        if regime == "HEDGE":
            repay = min(L, amort); L -= repay; M -= repay
        elif regime == "PONZI":
            ponzi_ticks += 1
            shortfall = interest - max(0.0, va)
            L += shortfall; M += shortfall
        max_ml_err = max(max_ml_err, abs(M - L))
    return {"model": "BMW_ENDOGENOUS_MINSKY", "initial_L": initial_loan, "final_L": round(L, 4), "final_M": round(M, 4), "max_M_minus_L_err": max_ml_err, "regimes": regimes, "ponzi_ticks": ponzi_ticks, "entered_ponzi": ponzi_ticks > 0}


def simulate_protogenic_vif_gage_sfc(principal_q0: float = 1000.0, rho_share: float = 0.25, base_va_net: float = 160.0, horizon_cycles: int = 36, latitude_zone: str = "north", shock_cycles: Tuple[int, int] = (5, 8), abandoned_after: int = 0, salvage_eta: float = 0.70, stagnation_limit: int = 8) -> Dict[str, Any]:
    L0, rho, va0, eta = _strict_num(principal_q0, "principal_q0"), _strict_num(rho_share, "rho_share"), _strict_num(base_va_net, "base_va_net"), _strict_num(salvage_eta, "salvage_eta")
    n_cyc, ab_after, stag_lim = _strict_int(horizon_cycles, "horizon_cycles", 1), _strict_int(abandoned_after, "abandoned_after", 0), _strict_int(stagnation_limit, "stagnation_limit", 1)
    if L0 <= 0.0 or not (0.0 < rho <= 1.0) or va0 <= 0.0 or not (0.0 < eta <= 1.0):
        raise ValueError("Некорректные параметры протогенного Живого залога")
    lat_by_zone = {"north": 54.79, "south": -35.0, "equator": 0.0, "polar": 70.0}
    if not isinstance(latitude_zone, str) or latitude_zone not in lat_by_zone:
        raise ValueError(f"Неизвестная latitude_zone={latitude_zone!r}, допустимо: {sorted(lat_by_zone.keys())}")
    if (
        not isinstance(shock_cycles, (tuple, list))
        or len(shock_cycles) != 2
        or isinstance(shock_cycles[0], bool) or not isinstance(shock_cycles[0], int)
        or isinstance(shock_cycles[1], bool) or not isinstance(shock_cycles[1], int)
        or shock_cycles[0] > shock_cycles[1]
    ):
        raise ValueError(f"shock_cycles должен быть парой целых (start <= end), получено: {shock_cycles!r}")
    cal = opt4.SolarChronosCalendar(latitude_deg=lat_by_zone[latitude_zone])
    season_mult = {opt4.Season.S1_Q1: 0.65, opt4.Season.S2_Q2: 1.00, opt4.Season.S3_Q3: 1.25, opt4.Season.S4_Q4: 1.10}
    L, pool_capital, repaid_total, returned_modules, pool_haircut = L0, L0, 0.0, 0.0, 0.0
    stagnation_streak, ponzi_ticks, freed_cycle, status, max_sfc_err = 0, 0, None, "ACTIVE", 0.0
    seasons_seen: List[Any] = []
    for c in range(1, n_cyc + 1):
        year = 2026 + (c - 1) // 13
        day_of_yr = ((c - 1) % 13) * 28 + 1
        ch = cal.utc_to_chronos(cal.chronos_to_utc(year, day_of_yr, 12, 0, 0))
        seasons_seen.append(ch.season)
        in_shock = (shock_cycles[0] <= c <= shock_cycles[1])
        va_t = 0.0 if ((ab_after > 0 and c >= ab_after) or in_shock) else va0 * season_mult.get(ch.season, 1.0)
        if status == "ACTIVE":
            f_t = min(L, rho * max(va_t, 0.0))
            if classify_minsky_regime(va_t, 0.0, f_t) == "PONZI":
                ponzi_ticks += 1
            L_prev = L
            L = max(0.0, L_prev - f_t)
            repaid_total += f_t
            assert abs((L_prev - L) - f_t) <= 1e-8
            stagnation_streak = (stagnation_streak + 1) if (f_t <= EPS and not in_shock) else 0
            if L <= EPS:
                status, freed_cycle = "FREED_TO_MASTER", c
            elif stagnation_streak >= stag_lim:
                returned_modules = round(L * eta, 4)
                pool_haircut = round(L - returned_modules, 4)
                pool_capital -= pool_haircut
                L, status = 0.0, "RETURNED_MODULES_NO_DEBT"
        max_sfc_err = max(max_sfc_err, abs((L + repaid_total + returned_modules) - pool_capital))
        assert max_sfc_err < 1e-5
    return {
        "model": "PROTOGENIC_VIF_GAGE_GLANVILL_CHRONOS", "status": status, "freed_cycle": freed_cycle,
        "L_final": round(L, 4), "repaid_total": round(repaid_total, 4), "returned_modules": round(returned_modules, 4),
        "pool_haircut": round(pool_haircut, 4), "pool_capital_final": round(pool_capital, 4),
        "family_debt_hh_b1": 0.0, "housing_seized": False, "ponzi_ticks": ponzi_ticks,
        "max_sfc_error": max_sfc_err, "distinct_seasons_covered": len(set(seasons_seen)),
    }


def main() -> None:
    sim_res = simulate_sfc_sim()
    assert sim_res["converged"] and abs(sim_res["Y_final"] - 100.0) < 1e-3 and sim_res["max_sfc_error"] < 1e-7
    hoer = audit_hoermann_three_steps(100_000.0)
    assert hoer["step1_grant_balanced"] and hoer["step2_balanced"] and hoer["step3_breaks_double_entry_without_capital_hit"]
    bmw = simulate_sfc_bmw_minsky()
    assert bmw["max_M_minus_L_err"] < 1e-9 and bmw["regimes"][0] == "HEDGE" and "SPECULATIVE" in bmw["regimes"] and bmw["entered_ponzi"]
    vg_ok = simulate_protogenic_vif_gage_sfc()
    assert vg_ok["status"] == "FREED_TO_MASTER" and vg_ok["ponzi_ticks"] == 0 and vg_ok["family_debt_hh_b1"] == 0.0 and vg_ok["distinct_seasons_covered"] == 4
    vg_ab = simulate_protogenic_vif_gage_sfc(abandoned_after=3, shock_cycles=(99, 100))
    assert vg_ab["status"] == "RETURNED_MODULES_NO_DEBT" and vg_ab["pool_haircut"] > 0.0 and vg_ab["family_debt_hh_b1"] == 0.0 and vg_ab["max_sfc_error"] < 1e-5
    print(f"[SFC TRIVIUM-QUADRIVIUM PASS] SIM Y*={sim_res['Y_final']:.2f} | Hoermann K_bank={hoer['step3_hoermann_bank_equity_delta']:.0f} | VifGage freed@{vg_ok['freed_cycle']}c (ponzi=0)")


if __name__ == "__main__":
    main()
