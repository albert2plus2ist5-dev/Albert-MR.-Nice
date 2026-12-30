"""
test_bridges_and_chains_audit.py
Red-Team верификация цепей A_ij и усиленного модуля мостов bridge_fsm.py
(10 новых адверсариальных ловушек #71–#80 + замок SHA-256 эталонного ядра v1.5).
"""
import hashlib
import importlib.util
import math
import os
import sys
import numpy as np

sys.dont_write_bytecode = True
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import bridge_fsm as bfh

EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
CORE_CANDIDATES = (
    os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py"),
    os.path.join(THIS_DIR, "new_stack", "QBit_v1_5_verified_RU.py"),
)
CORE_PATH = next((p for p in CORE_CANDIDATES if os.path.isfile(p)), CORE_CANDIDATES[0])


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_core(path: str):
    spec = importlib.util.spec_from_file_location("qbit_v15_core_audit", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_71_closed_immutable_and_no_double_close():
    """#71 [BRIDGE-BUG-1 + 5a]: CLOSED ID нельзя открыть повторно и нельзя закрыть дважды."""
    reg = bfh.BridgeRegistry()
    reg.bridges["BRIDGE-001"] = bfh.BridgeState.SUSPENDED
    ob = reg.close_bridge("BRIDGE-001", 150.0, 30, True)
    # Попытка повторного close_bridge -> ValueError (нет дублей долга)
    try:
        reg.close_bridge("BRIDGE-001", 50.0, 35, True)
        raise AssertionError("Повторный close_bridge не был заблокирован!")
    except ValueError:
        pass
    assert len(reg.legacy_ledger) == 1
    # Без обеспечения новый мост закрыт
    assert not reg.open_bridge("BRIDGE-002", True, True)[0]
    ob.collateral_or_arbitration_ok = True
    # Попытка переоткрыть закрытый BRIDGE-001 -> строго False!
    ok_reopen, msg = reg.open_bridge("BRIDGE-001", True, True)
    assert (not ok_reopen) and reg.bridges["BRIDGE-001"] == bfh.BridgeState.CLOSED
    # Открытие чистого нового ID BRIDGE-002 -> True!
    ok_new, _ = reg.open_bridge("BRIDGE-002", True, True)
    assert ok_new and reg.bridges["BRIDGE-002"] == bfh.BridgeState.RECOVERING


def test_72_first_law_line_loss_accounting():
    """#72 [BRIDGE-BUG-2]: 1-й закон на линии: sent_q == delivered_q + line_loss_q."""
    br = bfh.AdaptiveHysteresisBridge("BR-10PCT", capacity_q=100.0, corridor_limit_q=150.0, line_loss_rate=0.10)
    # Чтобы доставить 81.0 Q при потерях 10%, отправитель отдаёт ровно 90.0 Q (9.0 Q потерь линии)
    r = bfh.route_demand_balance_aware(81.0, [(br, 0.05)], direction=+1, commit_balance=True)
    assert abs(r["delivered_q"] - 81.0) < 1e-6
    assert abs(r["sent_q"] - 90.0) < 1e-6
    assert abs(r["line_loss_q"] - 9.0) < 1e-6
    assert abs(br.b1_balance_q - 90.0) < 1e-6
    assert abs(r["sent_q"] - (r["delivered_q"] + r["line_loss_q"])) < 1e-9

    # Проверка потолка коридора с учётом потерь: осталось 60 Q отпуска -> макс доставка 54.0 Q
    r2 = bfh.route_demand_balance_aware(80.0, [(br, 0.05)], direction=+1, commit_balance=True)
    assert abs(r2["sent_q"] - 60.0) < 1e-6
    assert abs(r2["delivered_q"] - 54.0) < 1e-6
    assert abs(r2["line_loss_q"] - 6.0) < 1e-6
    assert abs(br.b1_balance_q - 150.0) < 1e-6


def test_73_fail_closed_param_and_bool_guards():
    """#73 [BRIDGE-BUG-3 + 5b/5c]: fail-closed на отрицательную мощность, коридор<=0, loss>=1 и bool/NaN."""
    bad_kwargs = [
        {"capacity_q": -10.0},
        {"capacity_q": 0.0},
        {"corridor_limit_q": 0.0},
        {"corridor_limit_q": -50.0},
        {"line_loss_rate": 1.0},
        {"line_loss_rate": 1.5},
        {"line_loss_rate": -0.01},
        {"capacity_q": True},
        {"corridor_limit_q": float("nan")},
        {"line_loss_rate": float("inf")},
    ]
    for kw in bad_kwargs:
        try:
            bfh.AdaptiveHysteresisBridge("BR-BAD", **kw)
            raise AssertionError(f"Некорректный параметр принят: {kw}")
        except ValueError:
            pass
    reg = bfh.BridgeRegistry()
    reg.bridges["BR-X"] = bfh.BridgeState.OPEN
    for bad_out in (True, -1.0, float("nan")):
        try:
            reg.close_bridge("BR-X", bad_out, 10, False)
            raise AssertionError(f"Принят bad outstanding_q0={bad_out}")
        except ValueError:
            pass
    br_ok = bfh.AdaptiveHysteresisBridge("BR-OK")
    for bad_dem in (True, -10.0, float("nan")):
        try:
            bfh.route_demand_balance_aware(bad_dem, [(br_ok, 0.05)], direction=+1)
            raise AssertionError(f"Принят bad demand_q={bad_dem}")
        except ValueError:
            pass


def test_74_telemetry_nan_inf_bool_rejected():
    """#74 [NEW BRIDGE-BUG-4]: NaN/inf/bool в BridgeTelemetry не могут пройти как OPEN/stress=0."""
    br = bfh.AdaptiveHysteresisBridge("BR-TEL-GUARD")
    bad_tels = [
        bfh.BridgeTelemetry(1, float("nan"), 0.35, 1.0, 0.02, 10.0),
        bfh.BridgeTelemetry(1, 1.0, 0.35, 1.0, float("nan"), 10.0),
        bfh.BridgeTelemetry(1, 1.0, 0.35, float("nan"), 0.02, 10.0),
        bfh.BridgeTelemetry(1, 1.0, 0.35, 1.0, 0.02, float("inf")),
        bfh.BridgeTelemetry(True, 1.0, 0.35, 1.0, 0.02, 10.0),
        bfh.BridgeTelemetry(1, True, 0.35, 1.0, 0.02, 10.0),
        bfh.BridgeTelemetry(1, -0.1, 0.35, 1.0, 0.02, 10.0),
        bfh.BridgeTelemetry(1, 1.0, 0.35, 1.5, 0.02, 10.0),
    ]
    for tel in bad_tels:
        try:
            br.step(tel)
            raise AssertionError(f"Битая телеметрия прошла без отказа: {tel}")
        except ValueError:
            pass


def test_75_multilateral_cycle_netting_winter_relief():
    """#75 [BRIDGE-STRESS-4]: кольцевой неттинг A->B->C->A снимает 300 Q коридора при Delta net_i == 0."""
    b_ab = bfh.AdaptiveHysteresisBridge("BR-AB", 150.0, 150.0, 0.02)
    b_bc = bfh.AdaptiveHysteresisBridge("BR-BC", 150.0, 150.0, 0.02)
    b_ca = bfh.AdaptiveHysteresisBridge("BR-CA", 150.0, 150.0, 0.02)
    b_ab.b1_balance_q = 140.0
    b_bc.b1_balance_q = 100.0
    b_ca.b1_balance_q = 120.0
    # Чистые позиции до неттинга: A=+20, B=-40, C=+20 (сумма = 0)
    res = bfh.multilateral_cycle_netting([("CELL-A", "CELL-B", b_ab), ("CELL-B", "CELL-C", b_bc), ("CELL-C", "CELL-A", b_ca)])
    assert res["net_positions_preserved"]
    assert abs(res["offset_per_bridge_q"] - 100.0) < 1e-6
    assert abs(res["total_corridor_load_freed_q"] - 300.0) < 1e-6
    assert abs(b_ab.b1_balance_q - 40.0) < 1e-6
    assert abs(b_bc.b1_balance_q - 0.0) < 1e-6
    assert abs(b_ca.b1_balance_q - 20.0) < 1e-6

    # Симуляция 20-тактового зимнего потока по 60 Q/такт в кольце A->B->C->A с периодическим неттингом:
    # без неттинга упирается в потолок на 3-м такте (150 Q), с кольцевым неттингом — 100% пропускная способность!
    b1 = bfh.AdaptiveHysteresisBridge("W-AB", 150.0, 150.0, 0.02)
    b2 = bfh.AdaptiveHysteresisBridge("W-BC", 150.0, 150.0, 0.02)
    b3 = bfh.AdaptiveHysteresisBridge("W-CA", 150.0, 150.0, 0.02)
    tot_req = tot_del = tot_freed = 0.0
    for _ in range(20):
        for br in (b1, b2, b3):
            out = bfh.route_demand_balance_aware(60.0, [(br, 0.05)], direction=+1, commit_balance=True)
            tot_req += 60.0
            tot_del += out["delivered_q"]
        nres = bfh.multilateral_cycle_netting([("A", "B", b1), ("B", "C", b2), ("C", "A", b3)])
        tot_freed += nres["total_corridor_load_freed_q"]
    assert abs(tot_del - tot_req) < 1e-4 and tot_freed > 3500.0

    # Проверка dry-run (commit=False): проектируемое снятие 300 Q рассчитано точно, но b1_balance_q не изменён!
    d_ab = bfh.AdaptiveHysteresisBridge("DR-AB", 150.0, 150.0, 0.02); d_ab.b1_balance_q = 140.0
    d_bc = bfh.AdaptiveHysteresisBridge("DR-BC", 150.0, 150.0, 0.02); d_bc.b1_balance_q = 100.0
    d_ca = bfh.AdaptiveHysteresisBridge("DR-CA", 150.0, 150.0, 0.02); d_ca.b1_balance_q = 120.0
    dry = bfh.multilateral_cycle_netting([("A", "B", d_ab), ("B", "C", d_bc), ("C", "A", d_ca)], commit=False)
    assert (not dry["committed"]) and abs(dry["total_corridor_load_freed_q"] - 300.0) < 1e-6 and d_ab.b1_balance_q == 140.0
    # Проверка дубля bridge_id в route_demand_balance_aware -> ValueError!
    try:
        bfh.route_demand_balance_aware(20.0, [(d_ab, 0.05), (d_ab, 0.05)], direction=+1)
        raise AssertionError("Дубль bridge_id не был заблокирован!")
    except ValueError:
        pass
    # Проверка non-bool commit -> ValueError!
    try:
        bfh.multilateral_cycle_netting([("A", "B", d_ab), ("B", "C", d_bc), ("C", "A", d_ca)], commit=1)
        raise AssertionError("Небулев commit не был заблокирован!")
    except ValueError:
        pass


def test_76_chains_opt6_blackouts_on_immutable_core():
    """#76 [Цепи A_ij]: 100% блэкаут ЭС-1, 100% двойной блэкаут ЭС-1+ЭС-2 и блэкаут Пекарни_Центр."""
    core = load_core(CORE_PATH)
    # 1) Одиночный блэкаут ЭС-1
    s1 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    r1 = s1.шаг(1, режим="blackout_power1")
    assert abs(r1["Q_nom"] - 1.0) < 1e-12
    assert s1.аудит["блэкаут_собств_нужды_физ"] >= 200.0
    assert float(np.max(np.abs(np.diag(s1._last_Z_eff_shares)))) < 1e-12
    # 2) Двойной блэкаут ЭС-1 + ЭС-2 (без ZeroDivisionError, честный нулевой выпуск)
    s2 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    cap2 = s2.мощность.copy(); cap2[0] = 0.0; cap2[1] = 0.0
    q2, _, y2, zs2, _, _, _, _, a1_2, a15_2, a2_2 = s2.решить_каскад_леонтьева(cap2, s2.Y_base.copy())
    assert a1_2 == 0.0 and a15_2 == 0.0 and a2_2 == 0.0 and float(np.sum(q2)) == 0.0
    assert float(np.max(np.abs(np.diag(zs2)))) < 1e-12
    # 3) Блэкаут Пекарни_Центр (узел 4 -> 0, Пекарня_Район берёт нагрузку без диагонали)
    s3 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    cap3 = s3.мощность.copy(); cap3[4] = 0.0
    q3, _, _, zs3, _, _, _, _, a1_3, _, _ = s3.решить_каскад_леонтьева(cap3, s3.Y_base.copy())
    assert 0.5 < a1_3 < 1.0 and abs(q3[5] - cap3[5]) < 1e-6
    assert float(np.max(np.abs(np.diag(zs3)))) < 1e-12


def test_77_50seed_stochastic_and_fsm_recovery():
    """#77: 50-сидовый возврат Марков/FSM 50/50 + 0 ложных тревог в норме + защита от LIMITED suicide."""
    # No LIMITED suicide
    br_lim = bfh.AdaptiveHysteresisBridge("BR-LIM", max_suspend_steps=6)
    for t in range(1, 21):
        out = br_lim.step(bfh.BridgeTelemetry(t, 0.70, 0.30, 0.95, 0.22, 4.5, core_in_crisis=True))
        assert out["state"] == bfh.BridgeState.LIMITED
    # Calm zone 0 false alarms
    for sd in range(20):
        br_c = bfh.AdaptiveHysteresisBridge("BR-CALM", seed=sd)
        for t in range(1, 51):
            out = br_c.step(bfh.BridgeTelemetry(t, 1.05, 0.35, 1.0, 0.02, 10.0), mode="stochastic_markov")
            assert out["state"] == bfh.BridgeState.OPEN
    # 50-seed stochastic recovery after outage
    rec_ok = 0
    for sd in range(50):
        br = bfh.AdaptiveHysteresisBridge("BR-STOCH", seed=sd)
        rng = np.random.default_rng(sd + 9000)
        for t in range(1, 61):
            if 15 <= t <= 18:
                tel = bfh.BridgeTelemetry(t, 0.0, 0.25, 0.0, 1.0, 10.0, True, True)
            elif 19 <= t <= 30:
                cap_r = float(np.clip(0.88 + rng.normal(0, 0.10), 0.3, 1.2))
                dev = float(np.clip(0.18 + rng.normal(0, 0.05), 0.0, 0.4))
                a1 = float(np.clip(0.995 - 0.15 * dev, 0.5, 1.0))
                tel = bfh.BridgeTelemetry(t, cap_r, 0.24, a1, dev, 4.5, False, a1 < 0.99)
            else:
                tel = bfh.BridgeTelemetry(t, 1.10, 0.35, 1.0, 0.02, 10.0)
            br.step(tel, mode="stochastic_markov")
        rec_ok += int(br.state == bfh.BridgeState.OPEN)
    assert rec_ok == 50, f"Ожидалось 50/50, получено {rec_ok}/50"


def test_78_autonetting_rebalance_priority_with_loss():
    """#78: При равных потерях приоритет получает мост, разгружающий перекос |B1| к нулю (1-й закон соблюдён)."""
    b1 = bfh.AdaptiveHysteresisBridge("BR-1", 100.0, 150.0, 0.02)
    b2 = bfh.AdaptiveHysteresisBridge("BR-2", 100.0, 150.0, 0.02)
    b1.b1_balance_q = +120.0
    b2.b1_balance_q = -120.0
    res = bfh.route_demand_balance_aware(80.0, [(b1, 0.05), (b2, 0.05)], direction=+1, commit_balance=True)
    assert res["continuity"] == 1.0
    assert res["alloc"]["BR-2"] > res["alloc"]["BR-1"]
    assert abs(res["sent_q"] - (res["delivered_q"] + res["line_loss_q"])) < 1e-9
    assert abs(b1.b1_balance_q) <= 150.0 + 1e-6 and abs(b2.b1_balance_q) < 120.0


def test_79_core_bridge_eroi_asymmetry_boundary_documented():
    """#79 [CORE-BRIDGE-NOTE]: проверка границы I_r > 1 в замороженном ядре без его модификации."""
    raw = open(CORE_PATH, "r", encoding="utf-8").read()
    assert "лимит_моста_эфф = лимит_моста * ir_мост" in raw
    assert "if abs(отпр.B1_мост + пост) > лимит_моста + 1e-6:" in raw


def test_80_core_sha256_lock_zero_bytes_changed():
    """#80: Замок SHA-256 эталонного ядра v1.5 до и после всех проверок (0 байт изменений)."""
    assert sha256_file(CORE_PATH) == EXPECTED_CORE_SHA256


def run_all() -> None:
    sha_b = sha256_file(CORE_PATH)
    assert sha_b == EXPECTED_CORE_SHA256, f"Core SHA mismatch BEFORE: {sha_b}"
    tests = [
        test_71_closed_immutable_and_no_double_close,
        test_72_first_law_line_loss_accounting,
        test_73_fail_closed_param_and_bool_guards,
        test_74_telemetry_nan_inf_bool_rejected,
        test_75_multilateral_cycle_netting_winter_relief,
        test_76_chains_opt6_blackouts_on_immutable_core,
        test_77_50seed_stochastic_and_fsm_recovery,
        test_78_autonetting_rebalance_priority_with_loss,
        test_79_core_bridge_eroi_asymmetry_boundary_documented,
        test_80_core_sha256_lock_zero_bytes_changed,
    ]
    print("=" * 102)
    print(f"RED-TEAM АУДИТ ЦЕПЕЙ И МОСТОВ QBit v3.4 (#71–#80) | CORE SHA-256 = {sha_b}")
    print("=" * 102)
    for fn in tests:
        fn()
        print(f"  [PASS] {fn.__name__}")
    sha_a = sha256_file(CORE_PATH)
    assert sha_a == sha_b == EXPECTED_CORE_SHA256
    print("=" * 102)
    print(f"ИТОГ: {len(tests)}/{len(tests)} НОВЫХ ЛОВУШЕК (#71–#80) PASS | CORE SHA-256 = {sha_a} [0 БАЙТ ИЗМЕНЕНИЙ]")
    print("=" * 102)


if __name__ == "__main__":
    run_all()
