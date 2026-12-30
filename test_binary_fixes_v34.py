"""
test_binary_fixes_v34.py
Регрессионные проверки совместного аудита (Gemini + Grok + SFC + Контур I/II)
поверх QBit v3.4 Unified. Ядро QBit_v1_5_verified_RU.py не изменяется.
"""
import hashlib, os
import numpy as np
import bridge_fsm as bf
import contour2_pls_gate_v3_4 as pls
import kirchhoff_crypto_v34 as kc
import qbit_s123_pilot_validator_v3 as v3
import sfc_trivium_quadrivium_v34 as sfc

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
CORE_FILE = os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py")
EXPECTED_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"


def test_core_lock_unchanged():
    assert hashlib.sha256(open(CORE_FILE, "rb").read()).hexdigest() == EXPECTED_SHA256


def test_open_bridge_rejects_non_enum_initial_state():
    for bad in ("OPEN", 0, 1, 99, True, False, None, 4.0):
        reg = bf.BridgeRegistry()
        ok, msg = reg.open_bridge("BR-X", True, True, initial_state=bad)
        assert ok is False and "initial_state" in msg and reg.bridges == {}
        ok2, _ = reg.open_bridge("BR-X", True, True)
        assert ok2 is True and reg.bridges["BR-X"] == bf.BridgeState.RECOVERING


def test_adaptive_bridge_rejects_non_enum_initial_state():
    for bad in (True, False, 0, 1, 4, "OPEN", None):
        try:
            bf.AdaptiveHysteresisBridge("BR-T", initial_state=bad)
            raise AssertionError(f"Принят {bad!r}")
        except ValueError as exc:
            assert "initial_state" in str(exc)
    assert bf.AdaptiveHysteresisBridge("BR-L", initial_state=bf.BridgeState.LIMITED).state == bf.BridgeState.LIMITED


def test_v3_fail_open_switch_removed():
    rows = [{"participant_pseudonym": "P-001", "category": "water", "delivered_qty": 20.0, "need_qty": 20.0}]
    assert v3.compute_non_compensatory_phi(rows)["phi_I_min"] == 0.0
    for fn in (
        lambda: v3.compute_non_compensatory_phi(rows, fail_closed_missing=False),
        lambda: v3.compute_non_compensatory_psi(["Больница", "Пекарня"], np.array([1.0, 1.0]), np.array([10.0, 10.0]), [{"node_id": "Пекарня", "actual_qualified_shifts": 10.0, "planned_qualified_shifts": 10.0}], fail_closed_missing=False),
    ):
        try:
            fn(); raise AssertionError("fail_closed_missing=False прошёл!")
        except ValueError as exc:
            assert "fail_closed_missing" in str(exc)


def test_merkle_cve_2012_2459_fixed():
    m3, m4 = kc.MerkleLogV34("sha256"), kc.MerkleLogV34("sha256")
    for r in ({"id": "A"}, {"id": "B"}, {"id": "C"}):
        m3.append_record(r); m4.append_record(r)
    m4.append_record({"id": "C"})
    assert m3.root() != m4.root()
    ml = kc.MerkleLogV34("sha256")
    for n in range(1, 26):
        ml.append_record({"k": n}); rt = ml.root()
        for idx in range(n):
            assert kc.verify_merkle_proof(ml.leaves[idx], ml.proof(idx), rt)


def test_close_bridge_unregistered_and_suspended_netting():
    reg = bf.BridgeRegistry()
    try:
        reg.close_bridge("GHOST-BR", 100.0, 20, False); raise AssertionError("ghost closed!")
    except ValueError:
        assert reg.bridges == {} and reg.legacy_ledger == []
    ba = bf.AdaptiveHysteresisBridge("AB", initial_state=bf.BridgeState.SUSPENDED)
    bb = bf.AdaptiveHysteresisBridge("BC", initial_state=bf.BridgeState.OPEN)
    bc = bf.AdaptiveHysteresisBridge("CA", initial_state=bf.BridgeState.OPEN)
    ba.b1_balance_q, bb.b1_balance_q, bc.b1_balance_q = 40.0, 30.0, 20.0
    try:
        bf.multilateral_cycle_netting([("A", "B", ba), ("B", "C", bb), ("C", "A", bc)]); raise AssertionError("SUSPENDED netted!")
    except ValueError:
        pass
    ok_res = bf.multilateral_cycle_netting([("A", "B", ba), ("B", "C", bb), ("C", "A", bc)], allow_suspended=True)
    assert ok_res["offset_per_bridge_q"] == 20.0 and ok_res["net_positions_preserved"]


def test_pls_contour_priority_and_strict_bool():
    for bad in (0, 1, "yes", None):
        try:
            pls.OstromPLSGovernor(require_s3_verdict=bad); raise AssertionError(f"accepted {bad!r}")
        except ValueError:
            pass
    gov = pls.OstromPLSGovernor(require_s3_verdict=True, require_hardship_res=True)
    gov.register_master("M-P1", initial_tranche=1)
    v_ok = {"overall_status": "PASS", "development_unlocked": True, "layers": {"S-3": "PASS", "S-2": "PASS", "S-1": "PASS"}}
    # Контур II без Hardship -> BLOCKED_MISSING_HARDSHIP
    r_c2 = gov.evaluate_application(1, "PLS-C2", "M-P1", 10.0, 60.0, three_layer_verdict=v_ok, contour_priority="CONTOUR_2_DEVELOPMENT")
    assert (not r_c2["approved"]) and r_c2["status"] == "BLOCKED_MISSING_HARDSHIP"
    # Контур I (социальный приоритет) без Hardship -> допускается, но при MAINTENANCE_MANDATE всё равно блок!
    r_c1_blk = gov.evaluate_application(1, "PLS-C1B", "M-P1", 10.0, 60.0, three_layer_verdict=v_ok, node_hardship_res={"maintenance_mandate": True, "contour2_expansion_allowed": False}, contour_priority="CONTOUR_1_SOCIAL")
    assert (not r_c1_blk["approved"]) and r_c1_blk["status"] == "BLOCKED_MAINTENANCE_MANDATE"
    r_c1_ok = gov.evaluate_application(1, "PLS-C1OK", "M-P1", 10.0, 60.0, three_layer_verdict=v_ok, contour_priority="CONTOUR_1_SOCIAL")
    assert r_c1_ok["approved"]


def test_sfc_trivium_quadrivium_module():
    sfc.main()


def run_all():
    for fn in (
        test_core_lock_unchanged,
        test_open_bridge_rejects_non_enum_initial_state,
        test_adaptive_bridge_rejects_non_enum_initial_state,
        test_v3_fail_open_switch_removed,
        test_merkle_cve_2012_2459_fixed,
        test_close_bridge_unregistered_and_suspended_netting,
        test_pls_contour_priority_and_strict_bool,
        test_sfc_trivium_quadrivium_module,
    ):
        fn()
    print("[PASS] test_binary_fixes_v34.py — ВСЕ 8 РЕГРЕССИОННЫХ БЛОКОВ (#89-#96 + Контур I/II + SFC) OK.")


if __name__ == "__main__":
    run_all()
