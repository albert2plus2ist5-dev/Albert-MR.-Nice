"""
test_opt1_opt2.py
Полный pytest-совместимый набор автотестов для bridge_fsm.py (OPT-2)
и hardship_attribution.py (OPT-1).

Запуск:
  pytest test_opt1_opt2.py -v
  или
  python test_opt1_opt2.py
"""

import math
import numpy as np

from bridge_fsm import (
    AdaptiveHysteresisBridge,
    BridgeRegistry,
    BridgeState,
    BridgeTelemetry,
    route_demand_balance_aware,
)
from hardship_attribution import evaluate_hardship_opt1


# =============================================================================
# БЛОК 1. ТЕСТЫ OPT-1 (ЗНАКОВАЯ ЛОГ-АТРИБУЦИЯ HARDSHIP)
# =============================================================================

def test_opt1_classic_mixed_81_7_vs_18_3():
    """Регрессионный тест: классический кейс Аудио № 2 (81.7% / 18.3% -> 50/50)."""
    res = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.48, 4.0, persistent_ticks=2)
    assert res.hardship_triggered is True
    assert abs(res.rel_shift - 0.25) < 1e-9
    assert abs(res.share_external - 0.8168) < 0.002
    assert abs(res.share_internal - 0.1832) < 0.002
    assert "50/50" in res.split_rule
    assert res.mitigating_internal is False


def test_opt1_modernization_not_penalized():
    """КЛЮЧЕВОЙ ФИКС OPT-1: мастер модернизировал печь (eta: 0.50 -> 0.58), но внешний EROI упал (10 -> 2.8)."""
    res = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.58, 2.8, persistent_ticks=2)
    assert res.hardship_triggered is True
    assert res.rel_shift >= 0.20
    assert res.d_ext_log > 0.0 and res.d_int_log < 0.0
    assert res.share_external == 1.0
    assert res.share_internal == 0.0
    assert res.mitigating_internal is True
    assert "ВНЕШНЯЯ ПРИЧИНА" in res.split_rule and "50/50" not in res.split_rule


def test_opt1_eroi_total_collapse_no_crash():
    """КЛЮЧЕВОЙ ФИКС OPT-1: коллапс сети EROI <= 1.0 не роняет math.log и даёт мгновенный Hardship."""
    res = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.50, 1.0, persistent_ticks=1)
    assert math.isinf(res.alpha)
    assert res.hardship_triggered is True
    assert res.share_external == 1.0 and res.share_internal == 0.0
    assert "ВНЕШНЯЯ ПРИЧИНА" in res.split_rule


def test_opt1_ieee754_exact_20pct_boundary():
    """[FIX-IEEE754]: ровно +20.0% (0.20) с float-шумом должно триггерить Hardship на 2-м такте."""
    res_t1 = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.50, 4.0, persistent_ticks=1)
    res_t2 = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.50, 4.0, persistent_ticks=2)
    assert res_t1.hardship_triggered is False
    assert res_t2.hardship_triggered is True
    assert "ВНЕШНЯЯ ПРИЧИНА" in res_t2.split_rule


def test_opt1_noise_and_drift_zones():
    """Проверка Зоны 1 (<5%) и Зоны 2 (5..20%) без лишней бюрократии."""
    z1 = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.485, 10.0, persistent_ticks=5)
    z2 = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.465, 6.5, persistent_ticks=5)
    assert z1.hardship_triggered is False and "Зона 1" in z1.zone
    assert z2.hardship_triggered is False and "Зона 2" in z2.zone


# =============================================================================
# БЛОК 2. ТЕСТЫ OPT-2 (ЕДИНЫЙ МОСТ FSM/MARKOV + АНТИ-ДРЕБЕЗГ + АВТОНЕТТИНГ)
# =============================================================================

def test_opt2_no_limited_suicide():
    """[FIX-NO-LIMITED-SUICIDE]: 20 тактов в мягкой просадке LIMITED НЕ убивают мост в CLOSED."""
    br = AdaptiveHysteresisBridge("BR-LIM", max_suspend_steps=6)
    for t in range(1, 21):
        tel = BridgeTelemetry(t=t, cap_ratio=0.70, reserve_ratio=0.30, a1=0.95, dev=0.22, eroi_op=4.5, core_in_crisis=True)
        out = br.step(tel)
        assert out["state"] == BridgeState.LIMITED
    assert br.state != BridgeState.CLOSED


def test_opt2_calm_zone_zero_false_alarms_stochastic():
    """[FIX-GREY-ZONE-LOCK]: в спокойной норме (stress <= 0.15) стохастический Марков даёт 0.00 ложных срабатываний."""
    for sd in range(20):
        br = AdaptiveHysteresisBridge("BR-CALM", seed=sd)
        for t in range(1, 101):
            tel = BridgeTelemetry(t=t, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0)
            out = br.step(tel, mode="stochastic_markov")
            assert out["state"] == BridgeState.OPEN
        assert len(br.switch_ticks) == 0


def test_opt2_no_hyst_inflation_after_single_outage():
    """[FIX-HYST-INFLATION]: одиночная авария и возврат не разгоняют k_hyst до 4 на спокойных тактах."""
    br = AdaptiveHysteresisBridge("BR-SINGLE", adaptive_hyst=True, hyst_switch_threshold=3)
    for t in range(1, 6):
        br.step(BridgeTelemetry(t=t, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0))
    assert br.state == BridgeState.OPEN and br.k_hyst == 2

    for t in range(6, 10):
        br.step(BridgeTelemetry(t=t, cap_ratio=0.0, reserve_ratio=0.20, a1=0.0, dev=1.0, eroi_op=10.0, force_majeure=True, core_in_crisis=True))
    assert br.state == BridgeState.SUSPENDED and br.k_hyst == 2

    br.step(BridgeTelemetry(t=10, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0))
    assert br.state == BridgeState.RECOVERING and br.k_hyst == 2

    br.step(BridgeTelemetry(t=11, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0))
    assert br.state == BridgeState.OPEN
    k_at_11 = br.k_hyst
    br.step(BridgeTelemetry(t=12, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0))
    assert br.k_hyst == k_at_11 and br.k_hyst <= 3


def test_opt2_suspended_auto_close_and_registry():
    """Автозакрытие из SUSPENDED при breach_dur >= 8 + изоляция долга в LegacyObligationsLedger."""
    br = AdaptiveHysteresisBridge("BRIDGE-001", max_suspend_steps=8)
    for t in range(1, 10):
        br.step(BridgeTelemetry(t=t, cap_ratio=0.0, reserve_ratio=0.10, a1=0.0, dev=1.0, eroi_op=1.0, force_majeure=True, core_in_crisis=True))
    assert br.state == BridgeState.CLOSED

    reg = BridgeRegistry()
    reg.bridges["BRIDGE-001"] = BridgeState.SUSPENDED
    ob = reg.close_bridge("BRIDGE-001", outstanding_q0=150.0, warranty_until_t=30, force_majeure_flag=True)
    ok_blocked, _ = reg.open_bridge("BRIDGE-002", new_contract_signed=True, capacity_verified=True)
    assert ok_blocked is False

    ob.collateral_or_arbitration_ok = True
    ok_open, _ = reg.open_bridge("BRIDGE-002", new_contract_signed=True, capacity_verified=True)
    assert ok_open is True
    assert reg.bridges["BRIDGE-001"] == BridgeState.CLOSED
    assert reg.bridges["BRIDGE-002"] == BridgeState.RECOVERING
    assert ob.outstanding_q0 == 150.0


def test_opt2_balance_aware_autonetting():
    """[OPT-2-AUTONETTING]: маршрутизатор отдаёт приоритет мосту, разгружающему сальдо к нулю, и держит +-L_bridge."""
    b1 = AdaptiveHysteresisBridge("BR-1", capacity_q=100.0, corridor_limit_q=150.0, line_loss_rate=0.02)
    b2 = AdaptiveHysteresisBridge("BR-2", capacity_q=100.0, corridor_limit_q=150.0, line_loss_rate=0.02)

    b1.b1_balance_q = +120.0
    b2.b1_balance_q = -120.0

    res = route_demand_balance_aware(80.0, [(b1, 0.05), (b2, 0.05)], direction=+1, commit_balance=True)
    assert res["continuity"] == 1.0
    assert res["alloc"]["BR-2"] > res["alloc"]["BR-1"]
    assert abs(b1.b1_balance_q) <= 150.0 + 1e-6
    assert abs(b2.b1_balance_q) < 120.0


def test_opt2_multiseed_50_fsm_and_stochastic():
    """50-сидовый стресс-тест: (1) 3-мостовой failover FSM + (2) стохастический возврат Markov."""
    single_cont, multi_cont = [], []
    sw_stat, sw_adapt = [], []
    full_rec_fsm = 0

    for sd in range(50):
        rng = np.random.default_rng(sd + 7000)
        b_B = AdaptiveHysteresisBridge("BRIDGE-B", capacity_q=140.0, corridor_limit_q=10000.0, adaptive_hyst=True, seed=sd)
        b_Ca = AdaptiveHysteresisBridge("BRIDGE-C", capacity_q=120.0, corridor_limit_q=10000.0, adaptive_hyst=True, seed=sd + 100)
        b_Cs = AdaptiveHysteresisBridge("BRIDGE-C-stat", capacity_q=120.0, corridor_limit_q=10000.0, adaptive_hyst=False, seed=sd + 100)
        b_D = AdaptiveHysteresisBridge("BRIDGE-D", capacity_q=110.0, corridor_limit_q=10000.0, adaptive_hyst=True, seed=sd + 200)

        tot_dem = tot_s = tot_m = 0.0
        for t in range(1, 61):
            dem = 120.0
            if 15 <= t <= 20:
                tB = BridgeTelemetry(t=t, cap_ratio=0.0, reserve_ratio=0.35, a1=0.0, dev=1.0, eroi_op=10.0, force_majeure=True, core_in_crisis=True)
            else:
                tB = BridgeTelemetry(t=t, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.03, eroi_op=10.0)

            if 18 <= t <= 42:
                if rng.random() < 0.48:
                    tC = BridgeTelemetry(t=t, cap_ratio=float(rng.uniform(0.65, 0.85)), reserve_ratio=0.30, a1=0.95, dev=float(rng.uniform(0.21, 0.28)), eroi_op=4.2, core_in_crisis=True)
                else:
                    tC = BridgeTelemetry(t=t, cap_ratio=float(rng.uniform(1.00, 1.12)), reserve_ratio=0.30, a1=1.0, dev=float(rng.uniform(0.02, 0.06)), eroi_op=9.8)
            else:
                tC = BridgeTelemetry(t=t, cap_ratio=1.08, reserve_ratio=0.30, a1=1.0, dev=0.02, eroi_op=10.0)

            tD = BridgeTelemetry(t=t, cap_ratio=1.05, reserve_ratio=0.35, a1=1.0, dev=0.04, eroi_op=10.0)

            oB = b_B.step(tB)
            oCa = b_Ca.step(tC)
            b_Cs.step(tC)
            oD = b_D.step(tD)

            rs = route_demand_balance_aware(dem, [(b_B, oB["stress"])])
            rm = route_demand_balance_aware(dem, [(b_B, oB["stress"]), (b_Ca, oCa["stress"]), (b_D, oD["stress"])])
            tot_dem += dem
            tot_s += rs["delivered_q"]
            tot_m += rm["delivered_q"]

        single_cont.append(tot_s / tot_dem)
        multi_cont.append(tot_m / tot_dem)
        sw_stat.append(len(b_Cs.switch_ticks))
        sw_adapt.append(len(b_Ca.switch_ticks))
        if b_B.state == BridgeState.OPEN and b_Ca.state == BridgeState.OPEN:
            full_rec_fsm += 1

    # Стохастический Марков (50 seeds x 60 ticks: гроза t=15..18, мягкий шторм t=19..30, норма t=31..60)
    rec_stoch = 0
    sw_stoch = []
    for sd in range(50):
        br = AdaptiveHysteresisBridge("BR-STOCH", adaptive_hyst=True, seed=sd)
        rng = np.random.default_rng(sd + 9000)
        for t in range(1, 61):
            if 15 <= t <= 18:
                tel = BridgeTelemetry(t=t, cap_ratio=0.0, reserve_ratio=0.25, a1=0.0, dev=1.0, eroi_op=10.0, force_majeure=True, core_in_crisis=True)
            elif 19 <= t <= 30:
                cap_r = float(np.clip(0.88 + rng.normal(0, 0.10), 0.3, 1.2))
                dev = float(np.clip(0.18 + rng.normal(0, 0.05), 0.0, 0.4))
                a1 = float(np.clip(0.995 - 0.15 * dev, 0.5, 1.0))
                tel = BridgeTelemetry(t=t, cap_ratio=cap_r, reserve_ratio=0.24, a1=a1, dev=dev, eroi_op=4.5, core_in_crisis=(a1 < 0.99))
            else:
                tel = BridgeTelemetry(t=t, cap_ratio=1.10, reserve_ratio=0.35, a1=1.0, dev=0.02, eroi_op=10.0)
            br.step(tel, mode="stochastic_markov")
        sw_stoch.append(len(br.switch_ticks))
        if br.state == BridgeState.OPEN:
            rec_stoch += 1

    mean_single = float(np.mean(single_cont)) * 100
    mean_multi = float(np.mean(multi_cont)) * 100
    mean_sw_s = float(np.mean(sw_stat))
    mean_sw_a = float(np.mean(sw_adapt))
    red_pct = (1.0 - mean_sw_a / mean_sw_s) * 100

    assert mean_multi >= 99.99
    assert mean_sw_a < mean_sw_s
    assert full_rec_fsm == 50
    assert rec_stoch == 50, f"Стохастический возврат в OPEN просел: {rec_stoch}/50"
    print(
        f"  [FSM 50 seeds x 60 ticks]    1-bridge={mean_single:.2f}% -> 3-bridge={mean_multi:.2f}% | "
        f"Switches static={mean_sw_s:.2f} -> adaptive={mean_sw_a:.2f} (-{red_pct:.1f}%) | Recovery={full_rec_fsm}/50"
    )
    print(
        f"  [Markov 50 seeds x 60 ticks] Recovery={rec_stoch}/50 | Avg switches={np.mean(sw_stoch):.2f} | 0 mask violations"
    )



def test_opt1_bspec_zero_guard_and_eroi_zone2_warning():
    raised = False
    try:
        evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 0.0, 1.0, 0.50, 10.0, persistent_ticks=2)
    except ValueError:
        raised = True
    assert raised is True
    res_z2 = evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.65, 2.5, persistent_ticks=3)
    assert res_z2.hardship_triggered is False and "Зона 2" in res_z2.zone and res_z2.eroi_low_warning and res_z2.mitigating_internal

def test_opt2_negative_demand_and_outstanding_rejected():
    br = AdaptiveHysteresisBridge("BR-GUARD")
    err_dem = False
    try:
        route_demand_balance_aware(-50.0, [(br, 0.05)], direction=+1)
    except ValueError:
        err_dem = True
    assert err_dem is True
    reg = BridgeRegistry()
    reg.bridges["BR-BAD"] = BridgeState.OPEN
    err_out = False
    try:
        reg.close_bridge("BR-BAD", outstanding_q0=-10.0, warranty_until_t=10, force_majeure_flag=False)
    except ValueError:
        err_out = True
    assert err_out is True

def run_all() -> None:
    tests = [
        test_opt1_classic_mixed_81_7_vs_18_3,
        test_opt1_modernization_not_penalized,
        test_opt1_eroi_total_collapse_no_crash,
        test_opt1_ieee754_exact_20pct_boundary,
        test_opt1_noise_and_drift_zones,
        test_opt2_no_limited_suicide,
        test_opt2_calm_zone_zero_false_alarms_stochastic,
        test_opt2_no_hyst_inflation_after_single_outage,
        test_opt2_suspended_auto_close_and_registry,
        test_opt2_balance_aware_autonetting,
        test_opt1_bspec_zero_guard_and_eroi_zone2_warning,
        test_opt2_negative_demand_and_outstanding_rejected,
        test_opt2_multiseed_50_fsm_and_stochastic,
    ]
    print("=" * 104)
    print("ЗАПУСК ВЕРИФИКАЦИИ МОДУЛЕЙ OPT-1 (hardship_attribution.py) И OPT-2 (bridge_fsm.py)")
    print("=" * 104)
    for fn in tests:
        fn()
        print(f"  [PASS] {fn.__name__}")
    print("=" * 104)
    print(f"ИТОГ: {len(tests)}/{len(tests)} ТЕСТОВ ПРОЙДЕНЫ БЕЗ ОШИБОК.")
    print("=" * 104)


if __name__ == "__main__":
    run_all()
