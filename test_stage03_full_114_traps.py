"""
test_stage03_full_114_traps.py
Боевой трёхпроходный набор Этапа 03 (v3.4 Hardened — 114/114 адверсариальных ловушек):
  - 40 базовых ловушек v3.2 + v3.3 (регрессия);
  - 16 ловушек v3.4 (#41–#56);
  - 14 hardening-ловушек (#57–#70);
  - 10 ловушек цепей и мостов (#71–#80 из test_bridges_and_chains_audit.py);
  - проверка гигиены pure ASCII тегов слоёв ("S-1", "S-2", "S-3", 0 смайликов в v3.4-стеке);
  - реальный 30-дневный сквозной прогон через CoreToS123AdapterV34!
"""

from datetime import datetime, timedelta
import os
import re
import sys
import numpy as np

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import contour2_pls_gate_v3_4 as pls
import core_to_s123_adapter_v34 as adapter_mod
import fisher_basket_adapter_v1 as fb
import hardship_window_v34 as hwin
import kirchhoff_crypto_v34 as kc
import qbit_s123_pilot_validator_v3_2 as v32
import qbit_s12_layer_v3_4 as s12
import qbit_s3_and_contour_v34 as s3c
import qbit_s3_meters_v3_4 as s3m
import robust_telemetry_v34 as rt
import statements_core_v1 as st_core
import statements_s3_v34 as st_3
import test_bridges_and_chains_audit as bridges_audit
import test_validator_v3_3_traps as traps_v33

CORE_PATH = os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py")
EXPECTED_SHA = st_core.EXPECTED_CORE_SHA256

SAMPLE_PASSPORT = {
    "Электростанция_1": ("electricity",),
    "Котельная_Теплосеть": ("heat",),
    "Тепловой_Насос_Сброс": ("heat",),
    "Холодильник_Больница": ("cooling",),
}

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")


def _sample_ok_layers():
    ok_lock, _ = v32.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    _, em_rows = s3m.validate_energy_meters_csv_v34(s3m.make_clean_v34_energy_meters_csv())
    m_ok = s3m.evaluate_energy_meters_v34(
        em_rows, expected_periods=("2026-12-18",),
        node_carrier_passport=SAMPLE_PASSPORT,
        expected_ambient_c_by_period={"2026-12-18": 25.0},
        require_all_passport_nodes=True,
    )
    assert m_ok["status"] == "PASS" and m_ok["layer"] == "S-3 (meters)"
    og_ok = v32.evaluate_ogas_flows_v32([{
        "source_record_id": "OG-1", "timestamp_utc": "2026-12-18T10:00:00Z",
        "sender_id": "Электростанция_1", "receiver_id": "Пекарня_Центр",
        "sender_meter_id": "MTR-E01", "receiver_meter_id": "MTR-P04",
        "sent_value": 900.0, "received_value": 873.0, "nominal_loss_rate": 0.03,
    }])
    k_bus_ok = kc.audit_bus_kirchhoff_v34("BUS-1", [900.0], [670.0, 200.0], reported_loss_kwh=30.0)
    crypto_ok = {"status": "PASS", "passed": True, "crypto_ok": True}
    e_ok = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1178.99, e_self_needs=108.95, e_losses=30.0,
        e_c1_required=600.0, e_useful_delivered=740.04, e_reinv_actual=200.0,
        e_maint_required_endog=150.0, e_ext_leak=0.0, buffer_draw_used=0.0, e_storage_charge=100.0,
    )
    k_ok = v32.audit_capital_reproduction_v32(1000.0, 1050.0, 100.0, 20.0, 50.0, 0.0)
    s3_ok = s3c.evaluate_s3_physical_layer_v34(
        core_lock_ok=ok_lock, meters_res=m_ok, ogas_res=og_ok,
        kirchhoff_res=k_bus_ok, crypto_res=crypto_ok, energy_res=e_ok, capital_res=k_ok,
    )
    assert s3_ok["status"] == "PASS" and s3_ok["layer"] == "S-3"
    s2_ok = {"layer": "S-2", "status": "PASS", "passed": True}
    s1_ok = {"layer": "S-1", "status": "PASS", "passed": True}
    return s3_ok, s2_ok, s1_ok


def test_00_emoji_free_v34_technical_stack():
    """Проверка гигиены: 0 смайликов во всех боевых v3.4-модулях, схемах и Lean-спецификации."""
    v34_files = [
        "bridge_fsm.py",
        "statements_core_v1.py",
        "fisher_basket_adapter_v1.py",
        "statements_s1_s2_v1.py",
        "qbit_s12_layer_v3_4.py",
        "contour2_pls_gate_v3_4.py",
        "statements_s3_v34.py",
        "qbit_s3_meters_v3_4.py",
        "kirchhoff_crypto_v34.py",
        "robust_telemetry_v34.py",
        "hardship_window_v34.py",
        "qbit_s3_and_contour_v34.py",
        "core_to_s123_adapter_v34.py",
        "test_stage02_s1_s2_live.py",
        "test_bridges_and_chains_audit.py",
        "sfc_trivium_quadrivium_v34.py",
        "triune_measure_50_v34.py",
        "test_binary_fixes_v34.py",
        "test_binary_fixes_3x50.py",
        "test_stage03_full_114_traps.py",
        "formal/QBit_Core_Statements.lean",
    ]
    for rel in v34_files:
        p = os.path.join(THIS_DIR, rel)
        txt = open(p, "r", encoding="utf-8").read()
        m = _EMOJI_RE.search(txt)
        assert m is None, f"Найден смайлик {m.group(0)!r} в техническом файле {rel}!"


def test_traps_41_56_v34_baseline():
    s3_ok, s2_ok, s1_ok = _sample_ok_layers()
    assert st_3.verify_s3_statements(s3_ok)[0]
    assert not st_3.verify_s3_statements(dict(s3_ok, kirchhoff_ok=False))[0]
    assert s3c.evaluate_three_layer_verdict_v34(dict(s3_ok, crypto_ok=False), s2_ok, s1_ok)["overall_status"] == "INVALID"
    assert s3c.evaluate_three_layer_verdict_v34(dict(s3_ok, vector8_required=True), s2_ok, s1_ok)["overall_status"] == "INVALID"
    assert s3c.evaluate_three_layer_verdict_v34(s1_ok, s2_ok, s3_ok)["overall_status"] == "INVALID"

    ok_4, lam_4, _ = s3m.compute_carnot_exergy_v34("cooling", temp_c=4.0, t_ambient_c=25.0)
    ok_m18, lam_m18, _ = s3m.compute_carnot_exergy_v34("cooling", temp_c=-18.0, t_ambient_c=25.0)
    assert ok_4 and abs(lam_4 - 0.0758) < 1e-3 and ok_m18 and abs(lam_m18 - 0.1685) < 1e-3
    rep, rows = s3m.validate_energy_meters_csv_v34(s3m.make_clean_v34_energy_meters_csv())
    assert rep.ok and len(rows) == 4
    july_row = [dict(rows[1], period_id="2026-07-15", timestamp_utc="2026-07-15T12:00:00Z", t_ambient_c=-55.0)]
    assert s3m.evaluate_energy_meters_v34(july_row, expected_periods=("2026-07-15",), node_carrier_passport={"Котельная_Теплосеть": ("heat",)}, expected_ambient_c_by_period=None)["status"] == "INCOMPLETE"
    assert s3m.evaluate_energy_meters_v34(july_row, expected_periods=("2026-07-15",), node_carrier_passport={"Котельная_Теплосеть": ("heat",)}, expected_ambient_c_by_period={"2026-07-15": 25.0})["status"] == "INVALID"
    disguise = [dict(rows[2], carrier_type="electricity", temp_c="NA", t_ambient_c="NA")]
    assert s3m.evaluate_energy_meters_v34(disguise, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})["status"] == "INVALID"
    assert s3m.evaluate_energy_meters_v34(rows, expected_periods=None, node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})["status"] == "INVALID"

    k_col = kc.audit_bus_kirchhoff_v34("BUS-M", [1000.0], [1073.5, 200.0], reported_loss_kwh=50.0)
    assert k_col["status"] == "INVALID" and k_col["ogas_audit_required"]
    assert kc.audit_bus_kirchhoff_v34("BUS-B", [0.0], [100.0], reported_loss_kwh=0.0)["status"] == "INVALID"
    assert kc.audit_bus_kirchhoff_v34("BUS-B", [0.0], [0.0], reported_loss_kwh=0.0)["status"] == "PASS"
    assert kc.audit_bus_kirchhoff_v34("BUS-L", [1000.0], [500.0], reported_loss_kwh=500.0)["status"] == "INVALID"

    sec = b"secret-v34-key"
    p_mac = {"meter_id": "MTR-E01", "period_id": "2026-12-18", "nonce": "N1", "v": 1000.0}
    mac = kc.sign_meter_hmac_v34(p_mac, sec)
    rg = kc.MeterReplayGuard()
    assert kc.verify_meter_record_physics_and_mac_v34(p_mac, mac, sec, k_col, replay_guard=rg)["status"] == "INVALID"
    assert not kc.verify_meter_hmac_v34(p_mac, mac, sec, replay_guard=rg)[0]

    tb = kc.TestOnlyHashBackend()
    kh = b"pq-bridge-test-key-0123456789abc".hex()
    assert kc.verify_bridge_seal_v34("Ed25519", b"m", "aa", kh, backend=tb, allow_test_backend=True)["status"] == "INVALID"
    slh_sig = tb.sign("SLH-DSA-SHA2-128s", b"m", bytes.fromhex(kh))
    assert kc.verify_bridge_seal_v34("SLH-DSA-SHA2-128s", b"m", slh_sig, kh, backend=tb, allow_test_backend=False)["status"] == "INVALID"
    assert kc.verify_bridge_seal_v34("SLH-DSA-SHA2-128s", b"m", slh_sig, kh, backend=tb, allow_test_backend=True)["status"] == "PASS"
    xs = kc.XmssState("K1", tree_height=2)
    for i in range(4):
        sg = tb.sign("XMSS-SHA2_10_256", f"m{i}".encode(), bytes.fromhex(kh))
        assert kc.verify_bridge_seal_v34("XMSS-SHA2_10_256", f"m{i}".encode(), sg, kh, backend=tb, xmss_state=xs, xmss_index=i, period_id=f"2026-12-{10+i}", allow_test_backend=True)["status"] == "PASS"
    assert not kc.xmss_refuse_restore_v34(xs, kc.XmssState("K1", 2, last_used_index=1))[0]

    ml = kc.MerkleLogV34("sha256")
    l0 = ml.append_record({"a": 1}); l1 = ml.append_record({"a": 2})
    assert kc.verify_merkle_proof(l1, ml.proof(1), ml.root()) and (not kc.verify_merkle_proof(l0, ml.proof(1), ml.root()))

    assert rt.bernstein_drift_detector_v34([-0.015] * 10, sigma_meter=0.01)["systematic_drift"]
    assert rt.bernstein_drift_detector_v34([0.0] * 10, domain_tag="water")["status"] == "INVALID"

    tr_z2 = hwin.NodeHardshipTrackerV34("Пекарня_Район", "OP-2")
    for _ in range(5):
        o = tr_z2.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.4237, 10.0)
    assert o["mode"] == "MAINTENANCE_MANDATE" and o["vector8_required"]
    assert tr_z2.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.495, 10.0, witness=st_core.Vector8Witness("OP-2", True, True))["maintenance_mandate"]
    assert tr_z2.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.495, 10.0, witness=st_core.Vector8Witness("W-IND", True, True))["cleared_by_witness"]


def test_traps_57_62_physical_hardening_P1_P4():
    _, rows = s3m.validate_energy_meters_csv_v34(s3m.make_clean_v34_energy_meters_csv())
    ev = s3m.evaluate_energy_meters_v34(rows, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})
    assert ev["status"] == "PASS"
    assert abs(ev["total_primary_net_ex_kwh"] - 1070.04) < 0.05
    assert abs(ev["total_secondary_service_ex_kwh"] - (43.1104 + 34.0971)) < 0.10
    bad_cool_prim = [dict(r, meter_role="primary_generation", input_exergy_kwh="NA") if r["meter_id"] == "MTR-C01" else r for r in rows]
    assert s3m.evaluate_energy_meters_v34(bad_cool_prim, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})["status"] == "INVALID"
    bad_sec_2nd = [dict(r, input_exergy_kwh=10.0) if r["meter_id"] == "MTR-C01" else r for r in rows]
    assert s3m.evaluate_energy_meters_v34(bad_sec_2nd, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})["status"] == "INVALID"

    assert kc.audit_bus_kirchhoff_v34("BUS-EMPTY", [], [])["status"] == "INCOMPLETE"
    k_vac = kc.audit_bus_kirchhoff_v34("BUS-VAC", [1000.0], [1019.0], reported_loss_kwh=5.0)
    assert k_vac["status"] == "INVALID" and k_vac["first_law_violation"]
    assert kc.audit_bus_kirchhoff_v34("BUS-0LOSS", [1000.0], [1000.0], reported_loss_kwh=0.0)["status"] == "INVALID"

    assert s3m.evaluate_energy_meters_v34([rows[0]], expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0}, require_all_passport_nodes=True)["status"] == "INCOMPLETE"
    blk_rows = [dict(r, e_gross_kwh=0.0, e_self_kwh=0.0, temp_c=(25.0 if r["carrier_type"] in ("heat", "cooling") else "NA"), input_exergy_kwh=(0.0 if r["meter_role"] == "secondary_conversion" else "NA")) for r in rows]
    ev_blk = s3m.evaluate_energy_meters_v34(blk_rows, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0})
    assert ev_blk["status"] == "DEFICIT" and ev_blk["blackout_detected"] and (not ev_blk["passed"])

    assert s3c.audit_energy_reproduction_v34(1000.0, 100.0, 0.0, 600.0, 600.0, 150.0, 150.0, e_storage_charge=0.0)["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(1000.0, 100.0, 0.0, 600.0, 750.0, 150.0, 150.0, buffer_draw_used=50.0, e_storage_charge=50.0)["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(1000.0, 100.0, 0.0, 600.0, 600.0, 150.0, 150.0, e_storage_charge=150.0)["status"] == "PASS"


def test_traps_63_66_statistical_hardening_S1_S4():
    r_st1 = rt.bernstein_drift_detector_v34([-0.015] * 9 + [0.06], sigma_meter=0.01)
    assert r_st1["systematic_drift"] and r_st1["status"] == "INVALID"
    r_st2 = rt.bernstein_drift_detector_v34([-0.018] * 8 + [0.072, 0.072], sigma_meter=0.01)
    assert abs(r_st2["mean_residual"]) < 1e-6 and r_st2["systematic_drift"] and r_st2["status"] == "INVALID"
    rng = np.random.default_rng(77)
    fp_ar = 0
    for _ in range(300):
        x = np.zeros(15)
        for k in range(1, 15):
            x[k] = 0.7 * x[k - 1] + rng.normal(0.0, 0.01 * np.sqrt(1.0 - 0.7 ** 2))
        if rt.bernstein_drift_detector_v34(x.tolist(), sigma_meter=0.01)["systematic_drift"]:
            fp_ar += 1
    assert fp_ar <= 10
    entries, _ = fb.load_statistical_basket(os.path.join(THIS_DIR, "pilot_20nodes_m3_m4_presets.json"), "M3_MODERN_NORTH_DE_2026")
    br = fb.PluggableFisherBasketBridge(entries, filter_mode="temporal_3mad", cusum_confirm_ticks=3)
    for t in range(12):
        mult = 1.50 if t >= 5 else 1.00
        costs = {e.node_id: br._unit_exergy_cost(e) * (mult if e.node_id == "Электростанция_1" else 1.0) for e in entries}
        br.push_period(costs, {e.node_id: 100.0 for e in entries})
    assert br.regime_shifts_confirmed == 1 and br.total_rejected_outliers == 2


def test_traps_67_70_integration_hardening_I1_I3():
    s3_bad = s3c.evaluate_s3_physical_layer_v34(
        core_lock_ok=True,
        meters_res={"status": "PASS", "passed": True, "total_primary_net_kwh": 100.0, "total_primary_net_ex_kwh": 50.0},
        ogas_res={"status": "PASS", "passed": True, "ogas_audit_required": False},
        kirchhoff_res={"status": "PASS", "passed": True, "kirchhoff_ok": True, "sum_bus_out": 5000.0, "ogas_audit_required": False},
        crypto_res={"status": "PASS", "passed": True, "crypto_ok": True},
        energy_res=s3c.audit_energy_reproduction_v34(10000.0, 1000.0, 0.0, 600.0, 7000.0, 2000.0, 150.0),
        capital_res=v32.audit_capital_reproduction_v32(1000.0, 1050.0, 100.0, 20.0, 50.0, 0.0),
    )
    assert s3_bad["status"] == "INVALID" and (not s3_bad["cross_balance_ok"]) and len(s3_bad["cross_balance_errors"]) >= 2

    gov = pls.OstromPLSGovernor(require_s3_verdict=True)
    gov.register_master("M-1", initial_tranche=1, verified_exergy_track=10.0)
    assert gov.evaluate_application(1, "PLS-NO3", "M-1", 10.0, 60.0, s1_s2_combined={"overall_status": "PASS", "contour2_expansion_allowed": True})["status"] == "BLOCKED_MISSING_S3_VERDICT"
    verdict_s3_bad = {"overall_status": "INVALID", "development_unlocked": False, "layers": {"S-3": "INVALID", "S-2": "PASS", "S-1": "PASS"}}
    r_b3 = gov.evaluate_application(1, "PLS-B3", "M-1", 10.0, 60.0, three_layer_verdict=verdict_s3_bad)
    assert (not r_b3["approved"]) and r_b3["contour1_access"] and r_b3["hh_b1_debt"] == 0.0
    verdict_ok = {"overall_status": "PASS", "development_unlocked": True, "layers": {"S-3": "PASS", "S-2": "PASS", "S-1": "PASS"}}
    r_bm = gov.evaluate_application(1, "PLS-BM", "M-1", 10.0, 60.0, three_layer_verdict=verdict_ok, node_hardship_res={"maintenance_mandate": True, "contour2_expansion_allowed": False})
    assert r_bm["status"] == "BLOCKED_MAINTENANCE_MANDATE" and r_bm["contour1_access"]
    assert gov.evaluate_application(1, "PLS-OK", "M-1", 10.0, 60.0, three_layer_verdict=verdict_ok, node_hardship_res={"maintenance_mandate": False, "contour2_expansion_allowed": True})["approved"]

    tr_int = hwin.NodeHardshipTrackerV34("Пекарня_Центр", "OP-1")
    for _ in range(5):
        out_c = tr_int.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, 0.48, 4.0, persistent_ticks=1)
    assert out_c["internal_persistent_ticks"] == 5 and out_c["mode"] == "MAINTENANCE_MANDATE" and out_c["vector8_required"]

    s3_infl = s3c.evaluate_s3_physical_layer_v34(
        core_lock_ok=True,
        meters_res={"status": "PASS", "passed": True, "total_primary_gross_kwh": 1100.0, "total_primary_gross_ex_kwh": 1100.0, "total_primary_net_kwh": 1000.0, "total_primary_net_ex_kwh": 1000.0},
        ogas_res={"status": "PASS", "passed": True, "ogas_audit_required": False},
        kirchhoff_res={"status": "PASS", "passed": True, "kirchhoff_ok": True, "sum_bus_out": 1000.0, "ogas_audit_required": False},
        crypto_res={"status": "PASS", "passed": True, "crypto_ok": True},
        energy_res=s3c.audit_energy_reproduction_v34(1400.0, 400.0, 0.0, 600.0, 700.0, 200.0, 150.0, e_storage_charge=100.0),
        capital_res=v32.audit_capital_reproduction_v32(1000.0, 1050.0, 100.0, 20.0, 50.0, 0.0),
    )
    assert s3_infl["status"] == "INVALID" and (not s3_infl["cross_balance_ok"])


def test_real_end_to_end_30day_core_to_s123_adapter():
    ok_l, sha_b = v32.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_l
    core = v32.load_core_module(CORE_PATH)
    sim = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42, hh_согласие_инвест=0.60, hh_доля_витрины=0.65)
    adapter = adapter_mod.CoreToS123AdapterV34(sim, hmac_secret=b"real-e2e-secret-2026")
    h_tr = hwin.NodeHardshipTrackerV34("Пекарня_Центр", "OP-BAK")
    gov = pls.OstromPLSGovernor(require_s3_verdict=True)
    gov.register_master("M-E2E", initial_tranche=1, verified_exergy_track=20.0)

    d0 = datetime(2026, 12, 1)
    pass_d = def_d = inv_d = pls_ok_cnt = pls_blk_cnt = 0
    min_hh = 99999.0
    max_diag = 0.0

    for t in range(1, 31):
        day = (d0 + timedelta(days=t - 1)).strftime("%Y-%m-%d")
        mode = "asymmetric_shock" if 10 <= t <= 14 else ("correlated_shock" if 20 <= t <= 25 else "normal")
        row = sim.шаг(t, режим=mode)
        snap = adapter.capture_step(t, day, row)
        min_hh = min(min_hh, snap.hh_b1)
        max_diag = max(max_diag, float(np.max(np.abs(np.diag(sim._last_Z_eff_shares)))))

        wit = st_core.Vector8Witness("W-IND-15", True, True, "приёмка ремонта") if t == 15 else None
        hs = h_tr.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, (0.48 if 10 <= t <= 14 else 0.50), (4.0 if 10 <= t <= 14 else 10.0), witness=wit)
        res = adapter.evaluate_tick(snap, core_lock_ok=ok_l, t_ambient_c=25.0, inject_bus_collusion=(t == 22), hardship_res=hs, witness=wit)
        assert st_3.verify_s3_statements(res["s3"])[0]
        v = res["verdict"]
        assert set(v["layers"].keys()) == {"S-3", "S-2", "S-1"}

        if v["overall_status"] == "PASS":
            pass_d += 1
            if t == 2:
                ap = gov.evaluate_application(t, "PLS-E2E-1", "M-E2E", 10.0, 60.0, three_layer_verdict=v, node_hardship_res=hs)
                assert ap["approved"]
                pls_ok_cnt += 1
        elif v["overall_status"] == "DEFICIT":
            def_d += 1
            if t == 11:
                bl = gov.evaluate_application(t, "PLS-E2E-BLK11", "M-E2E", 10.0, 60.0, three_layer_verdict=v, node_hardship_res=hs)
                assert (not bl["approved"]) and bl["contour1_access"]
                pls_blk_cnt += 1
        else:
            inv_d += 1
            if t == 22:
                bl2 = gov.evaluate_application(t, "PLS-E2E-BLK22", "M-E2E", 10.0, 60.0, three_layer_verdict=v, node_hardship_res=hs)
                assert (not bl2["approved"]) and bl2["contour1_access"]
                pls_blk_cnt += 1

    assert inv_d == 1 and def_d == 8 and pass_d == 21 and pls_ok_cnt == 1 and pls_blk_cnt == 2
    assert kc.verify_merkle_proof(adapter.merkle.leaves[21], adapter.merkle.proof(21), adapter.merkle.root())
    assert "CORE_LIVE" in res["provenance"] and "SYNTHETIC_FIXTURE" in res["provenance"]
    assert st_core.verify_core_statements({
        "sum_b1": float(sim.B1_семьи + sim.B1_общблаго + sim.B1_pls_касса + sim.B1_мост + float(sim.B1_узлы.sum())),
        "q_nom": 1.0, "min_hh_b1": min_hh, "r_to_t_crisis": float(sim.аудит["r_в_t_в_кризисе"]),
        "max_diag_zeff": max_diag, "core_sha256": sha_b,
    })[0]
    assert v32.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)[0]
    print(f"  [REAL E2E 30d ADAPTER] PASS={pass_d}d | DEFICIT={def_d}d | INVALID(Kirchhoff t=22)={inv_d}d | PLS ok={pls_ok_cnt}, blk={pls_blk_cnt} | Merkle(30)=OK | HH_min={min_hh:.1f} Q")




def test_traps_81_88_deep_sync_audit():
    """Ловушки #81–#88: 8 новых бинарных фиксов глубокого синхронного аудита v3.4."""
    # #81: Запрет параллельного спама solo PLS в одном такте сверх потолка транша (20% = 12 Q)
    gov_sp = pls.OstromPLSGovernor(require_s3_verdict=True)
    gov_sp.register_master("M-SPAM", initial_tranche=1, verified_exergy_track=0.0)
    v_ok = {"overall_status": "PASS", "development_unlocked": True, "layers": {"S-3": "PASS", "S-2": "PASS", "S-1": "PASS"}}
    hs_ok = {"status": "PASS", "maintenance_mandate": False, "contour2_expansion_allowed": True}
    r1 = gov_sp.evaluate_application(1, "PLS-SP1", "M-SPAM", 12.0, 60.0, three_layer_verdict=v_ok, node_hardship_res=hs_ok)
    r2 = gov_sp.evaluate_application(1, "PLS-SP2", "M-SPAM", 12.0, 60.0, three_layer_verdict=v_ok, node_hardship_res=hs_ok)
    assert r1["approved"] and (not r2["approved"]) and r2["status"] == "TRANCHE_CAP_EXHAUSTED" and r2["contour1_access"]

    # #82: Fail-closed перекрёстная сверка S-3 при подсовывании словарей без числовых потоков!
    s3_empty_keys = s3c.evaluate_s3_physical_layer_v34(
        core_lock_ok=True,
        meters_res={"status": "PASS", "passed": True},
        ogas_res={"status": "PASS", "passed": True, "ogas_audit_required": False},
        kirchhoff_res={"status": "PASS", "passed": True, "kirchhoff_ok": True, "ogas_audit_required": False},
        crypto_res={"status": "PASS", "passed": True, "crypto_ok": True},
        energy_res={"status": "PASS", "passed": True, "buffer_draw": False},
        capital_res={"status": "PASS", "passed": True},
        enforce_cross_balance=True,
    )
    assert s3_empty_keys["status"] == "INVALID" and (not s3_empty_keys["cross_balance_ok"])

    # #83: NaN и bool в Hardship OPT-1 и NodeHardshipTrackerV34 -> строгий fail-closed INVALID (не PASS!)
    import hardship_attribution as opt1_m
    for bad_eta in (float("nan"), float("inf"), True):
        try:
            opt1_m.evaluate_hardship_opt1(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, bad_eta, 10.0, persistent_ticks=3)
            raise AssertionError(f"OPT-1 принял {bad_eta!r}")
        except ValueError:
            pass
    tr_bad = hwin.NodeHardshipTrackerV34("Пекарня_Центр", "OP-1")
    o_nan = tr_bad.step(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, float("nan"), 10.0)
    o_bl = tr_bad.step(4.5, 1.0, 0.50, 10.0, True, True, True, True)
    assert o_nan["status"] == "INVALID" and (not o_nan["contour2_expansion_allowed"]) and o_nan["vector8_required"]
    assert o_bl["status"] == "INVALID" and (not o_bl["contour2_expansion_allowed"])

    # #84: CoreToS123AdapterV34 при двойном блэкауте (0 фантомных кВт·ч -> blackout_detected=True) и зимой T0=2°C (пассивный холод -> PASS!)
    core = v32.load_core_module(CORE_PATH)
    sim_a = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    adp_a = adapter_mod.CoreToS123AdapterV34(sim_a, hmac_secret=b"audit-84")
    blk_snap = adapter_mod.CoreTickSnapshot(1, "2026-12-18", 10890.0, 10890.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, True)
    r_blk = adp_a.evaluate_tick(blk_snap, core_lock_ok=True, t_ambient_c=25.0)
    assert r_blk["s3"]["meters"]["total_primary_gross_kwh"] == 0.0 and r_blk["s3"]["meters"]["blackout_detected"] and r_blk["s3"]["meters"]["status"] == "DEFICIT"
    win_snap = adapter_mod.CoreTickSnapshot(2, "2026-12-19", 10890.0, 10910.0, 10.0, 0.0, 0.0, 0.0, 0.0, 3000.0, 2000.0, 300.0, 1.0, 1.0, 100.0, 1.0, False)
    r_win = adp_a.evaluate_tick(win_snap, core_lock_ok=True, t_ambient_c=2.0)
    assert r_win["s3"]["meters"]["status"] == "PASS" and r_win["verdict"]["overall_status"] == "PASS"

    # #85: Запрет bool, NaN и отрицательных цен в fisher_basket_adapter_v1.py
    for bad_fn in (
        lambda: fb.filter_3mad_median([True, False, True], "s3_sector_cost"),
        lambda: fb.median_of_means([True, False, True], 2, "s3_sector_cost"),
    ):
        try:
            bad_fn()
            raise AssertionError("Fisher filter принял bool!")
        except ValueError:
            pass
    entries, _ = fb.load_statistical_basket(os.path.join(THIS_DIR, "pilot_20nodes_m3_m4_presets.json"), "M3_MODERN_NORTH_DE_2026")
    br_f = fb.PluggableFisherBasketBridge(entries)
    for bad_call in (
        lambda: br_f.push_period({e.node_id: -5.0 for e in entries}, {e.node_id: 100.0 for e in entries}),
        lambda: br_f.push_period({e.node_id: float("nan") for e in entries}, {e.node_id: 100.0 for e in entries}),
        lambda: br_f.phys_to_q(True),
        lambda: br_f.q_to_phys(True),
    ):
        try:
            bad_call()
            raise AssertionError("Fisher bridge принял bool/NaN/отриц. стоимость!")
        except ValueError:
            pass

    # #86: ambient_tol_c=NaN в meters, pass_tol=True в Кирхгофе, битый hex в Merkle, tree_height=0 в XmssState
    _, em_r = s3m.validate_energy_meters_csv_v34(s3m.make_clean_v34_energy_meters_csv())
    assert s3m.evaluate_energy_meters_v34(em_r, expected_periods=("2026-12-18",), node_carrier_passport=SAMPLE_PASSPORT, expected_ambient_c_by_period={"2026-12-18": 25.0}, ambient_tol_c=float("nan"))["status"] == "INVALID"
    assert kc.audit_bus_kirchhoff_v34("BUS-T", [1000.0], [750.0, 200.0], reported_loss_kwh=50.0, pass_tol=True)["status"] == "INVALID"
    assert kc.verify_merkle_proof("NOT_HEX", [("R", "NOT_HEX")], "NOT_HEX") is False
    try:
        kc.XmssState("K-0", tree_height=0)
        raise AssertionError("XmssState принял tree_height=0!")
    except ValueError:
        pass

    # #87: Откат времени телеметрии моста (t=10 -> t=5) в bridge_fsm.py -> ValueError
    import bridge_fsm as bf_m
    br_clk = bf_m.AdaptiveHysteresisBridge("BR-CLK")
    br_clk.step(bf_m.BridgeTelemetry(10, 1.05, 0.35, 1.0, 0.02, 10.0))
    try:
        br_clk.step(bf_m.BridgeTelemetry(5, 1.05, 0.35, 1.0, 0.02, 10.0))
        raise AssertionError("Мост принял откат времени t=10 -> t=5!")
    except ValueError:
        pass

    # #88: Единый CSV-шлюз validate_s1_s2_csv_v34 принимает pls_applications_v34 и ловит самопоручительство!
    rep_ok, p_rows = s12.validate_s1_s2_csv_v34("pls_applications_v34", pls.make_clean_v34_pls_applications_csv(), pls.build_pls_applications_schema_v34())
    assert rep_ok.ok and len(p_rows) == 2
    self_g_csv = pls.make_clean_v34_pls_applications_csv().replace("M-004|M-005", "M-002|M-005")
    assert not s12.validate_s1_s2_csv_v34("pls_applications_v34", self_g_csv, pls.build_pls_applications_schema_v34())[0].ok




def test_traps_89_96_grok_and_sfc_audit():
    """Ловушки #89–#96: совместный аудит Gemini + Grok + CVE-2012-2459 + Контур I/II + SFC."""
    import test_binary_fixes_v34 as tbf
    tbf.run_all()


def test_traps_97_104_triune_3x50_and_websim_csv():
    """Ловушки #97–#104: Прибор 3x50 (Либих, роли, пояса моста, Данбар 3x50) + CSV экспорт веб-симулятора."""
    import bridge_fsm as bf_m
    import triune_measure_50_v34 as tri

    # #97: Обычный день (50|50|50) -> PASS, ALL_CALM
    d_ok = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.10, r_k=1.05, eroi_op=10.0, bridge_balance_q=25.0)
    assert d_ok["status"] == "PASS" and d_ok["health_min_50"] == 50.0 and d_ok["addressed_role"] == "ALL_CALM" and d_ok["compensatory_sum_forbidden"]

    # #98: Изоляция печи (50|39|47) -> DEFICIT, ENGINEER, Контур I защищён
    d_ins = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.39, eta_ex_0=0.50, second_law_ok=True, r_e_maint=0.94, r_k=1.00, eroi_op=10.0)
    assert d_ins["status"] == "DEFICIT" and d_ins["addressed_role"] == "ENGINEER" and abs(d_ins["I_50"] - 39.0) < 0.05 and d_ins["contour1_protected"]

    # #99: Долговая ловушка ACT/360 (M=50, I=45, R_E_maint=0.6884 -> R=34.42) -> некомпенсаторный DEFICIT, ARCHITECT
    d_act = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.45, eta_ex_0=0.50, second_law_ok=True, r_e_maint=0.6884, r_k=0.88, eroi_op=10.0)
    assert d_act["status"] == "DEFICIT" and d_act["addressed_role"] == "ARCHITECT" and abs(d_act["health_min_50"] - 34.42) < 0.05

    # #100: Сухой день воды (phi=0) и обнуление по Кирхгофу / 2-му закону / EROI<=1
    d_dr = tri.compute_triune_measure_50(phi_i_min=0.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.2, r_k=1.1, eroi_op=10.0)
    assert d_dr["status"] == "DEFICIT" and d_dr["health_min_50"] == 0.0 and d_dr["addressed_role"] == "MASTER"
    d_ki = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=False, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.2, r_k=1.1, eroi_op=10.0)
    assert d_ki["status"] == "INVALID" and d_ki["M_50"] == 0.0
    d_e1 = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.2, r_k=1.1, eroi_op=0.9)
    assert d_e1["status"] == "DEFICIT" and d_e1["R_50"] == 0.0

    # #101: Бан bool/NaN в 3x50
    for kw in ({"phi_i_min": True}, {"eta_ex_t": float("nan")}, {"kirchhoff_ok": 1}):
        base_kw = dict(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.0, r_k=1.0, eroi_op=10.0)
        base_kw.update(kw)
        try:
            tri.compute_triune_measure_50(**base_kw); raise AssertionError(f"3x50 принял {kw}")
        except ValueError:
            pass

    # #102: Три пояса моста 0..50 / 50..100 / 100..150 Q + пробой >150 Q
    assert tri.classify_bridge_belt_50(40.0)["belt"] == "MASTER_ZONE"
    assert tri.classify_bridge_belt_50(75.0)["belt"] == "ENGINEER_ZONE"
    assert tri.classify_bridge_belt_50(125.0)["belt"] == "ARCHITECT_ZONE"
    assert tri.classify_bridge_belt_50(155.0)["status"] == "INVALID"

    # #103: Кластер-трилистник Данбара (3 x 50 = 150) + dry-run неттинг
    b_ab = bf_m.AdaptiveHysteresisBridge("D-AB", 150.0, 150.0); b_ab.b1_balance_q = 80.0
    b_bc = bf_m.AdaptiveHysteresisBridge("D-BC", 150.0, 150.0); b_bc.b1_balance_q = 60.0
    b_ca = bf_m.AdaptiveHysteresisBridge("D-CA", 150.0, 150.0); b_ca.b1_balance_q = 70.0
    cl = tri.evaluate_dunbar_triad_cluster({"A": 50, "B": 50, "C": 50}, [("A", "B", b_ab), ("B", "C", b_bc), ("C", "A", b_ca)])
    assert cl["status"] == "PASS" and cl["dunbar_scale_ok"] and abs(cl["ring_netting"]["total_corridor_load_freed_q"] - 180.0) < 1e-6

    # #104: Проверка наличия веб-симулятора и валидации его CSV-экспорта (лето 25°C и зима 2°C)
    sim_path = os.path.join(THIS_DIR, "qbit_simulator_nominal_real_v34.html")
    html_txt = open(sim_path, "r", encoding="utf-8").read()
    assert "exportV34Csv" in html_txt and "runRingNetting" in html_txt
    for t0_s, fa in (("25.0", True), ("2.0", False)):
        csv_s = "\n".join([
            "source_record_id,period_id,timestamp_utc,cell_id,node_id,meter_id,calibration_id,meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured,unit,record_kind",
            f"EM-SIM-0001,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Электростанция_1,MTR-E01,CAL-2026-E01,primary_generation,electricity,NA,NA,1000.0,100.0,NA,0.50,kWh,measurement",
            f"EM-SIM-0002,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Котельная_Теплосеть,MTR-H01,CAL-2026-H01,primary_generation,heat,90.0,{t0_s},1000.0,50.0,NA,0.50,kWh,measurement",
            f"EM-SIM-0003,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Холодильник_Больница,MTR-C01,CAL-2026-C01,secondary_conversion,cooling,{'4.0' if fa else t0_s},{t0_s},{'200.0' if fa else '0.0'},{'20.0' if fa else '0.0'},{'60.0' if fa else '0.0'},0.78,kWh,measurement",
        ]) + "\n"
        rep_sim, rows_sim = s3m.validate_energy_meters_csv_v34(csv_s)
        assert rep_sim.ok and len(rows_sim) == 3
        ev_sim = s3m.evaluate_energy_meters_v34(
            rows_sim, expected_periods=("2026-12-25",),
            node_carrier_passport={"Электростанция_1": ("electricity",), "Котельная_Теплосеть": ("heat",), "Холодильник_Больница": ("cooling",)},
            expected_ambient_c_by_period={"2026-12-25": float(t0_s)},
        )
        assert ev_sim["status"] == "PASS"




def test_traps_105_114_grok_3x50_hardening():
    """Ловушки #105–#114: аудит Grok + Gemini (худший мост кольца, запрет ложного покоя 40/50,
    живые данные адаптера с единой базой eta_ex_0=0.50, мульти-роли, строгий SFC, RFC-4180 HTML и Lean 16 теорем)."""
    import test_binary_fixes_3x50 as t350
    t350.run_all()
    lean_txt = open(os.path.join(THIS_DIR, "formal", "QBit_Core_Statements.lean"), encoding="utf-8").read()
    assert "triune_3x50_deficit_not_hidden" in lean_txt and "vif_gage_glanvill_monotone" in lean_txt and "sorry" not in lean_txt.split("namespace QBit.Core")[1]


def run_all():
    ok_b, sha_b = v32.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_b
    print("=" * 108)
    print(f"ЭТАП 03 (v3.4 UNIFIED): 114/114 ЛОВУШЕК + РЕАЛЬНЫЙ 30-ДН. АДАПТЕР ЯДРА | CORE SHA-256 = {sha_b}")
    print("=" * 108)
    for fn in (
        test_00_emoji_free_v34_technical_stack,
        test_traps_41_56_v34_baseline,
        test_traps_57_62_physical_hardening_P1_P4,
        test_traps_63_66_statistical_hardening_S1_S4,
        test_traps_67_70_integration_hardening_I1_I3,
        test_traps_81_88_deep_sync_audit,
        test_traps_89_96_grok_and_sfc_audit,
        test_traps_97_104_triune_3x50_and_websim_csv,
        test_traps_105_114_grok_3x50_hardening,
        test_real_end_to_end_30day_core_to_s123_adapter,
    ):
        fn()
        print(f"  [PASS] {fn.__name__}")

    bridges_audit.run_all()  # 10 ловушек цепей и мостов #71-#80
    traps_v33.run_all()      # 40 базовых ловушек v3.2 + v3.3

    ok_a, sha_a = v32.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_a and sha_a == sha_b
    print("=" * 108)
    print(f"ИТОГ v3.4 UNIFIED: 114/114 ЛОВУШЕК (40 v3.2/3.3 + 16 v3.4 + 14 HARDENING + 10 BRIDGES/CHAINS + 8 DEEP-SYNC + 8 GROK/SFC + 8 TRIUNE-3x50/SIM + 10 GROK-3x50-HARDENING) PASS | SHA-256 = {sha_a}")
    print("=" * 108)


if __name__ == "__main__":
    run_all()
