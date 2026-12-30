"""
test_stage02_s1_s2_live.py
Трёхпроходная проверка слоёв S-1 и S-2 + PLS/Остром (v3.4, pure ASCII layer tags).
"""

from datetime import datetime, timedelta
import json
import os
import sys

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import contour2_pls_gate_v3_4 as pls
import qbit_s12_layer_v3_4 as s12
import qbit_s123_pilot_validator_v3_2 as v32
import statements_core_v1 as st_core
import statements_s1_s2_v1 as st_12

CORE_PATH = os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py")
SCHEMAS_DIR = os.path.join(THIS_DIR, "schemas_s1_s2")
EXPECTED_SHA = st_core.EXPECTED_CORE_SHA256


def _load_schema(name: str):
    with open(os.path.join(SCHEMAS_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def _load_csv(name: str) -> str:
    with open(os.path.join(SCHEMAS_DIR, name), "r", encoding="utf-8") as f:
        return f.read()


def test_pass1_01_schemas_templates_and_mandatory_expected_periods():
    rep_n, n_rows = s12.validate_s1_s2_csv_v34("needs_profiles_v34", _load_csv("needs_profiles_v3_4_template.csv"), _load_schema("needs_profiles_v3_4.schema.json"))
    rep_t, t_rows = s12.validate_s1_s2_csv_v34("transfer_events_v34", _load_csv("transfer_events_v3_4_template.csv"), _load_schema("transfer_events_v3_4.schema.json"))
    rep_l, l_rows = s12.validate_s1_s2_csv_v34("labor_shifts_v34", _load_csv("labor_shifts_v3_4_template.csv"), _load_schema("labor_shifts_v3_4.schema.json"))
    rep_p, p_rows = s12.validate_s1_s2_csv_v34("pls_applications_v34", _load_csv("pls_applications_v3_4_template.csv"), _load_schema("pls_applications_v3_4.schema.json"))
    assert rep_n.ok and len(n_rows) == 22
    assert rep_t.ok and len(t_rows) == 1
    assert rep_l.ok and len(l_rows) == 20
    assert rep_p.ok and len(p_rows) == 2

    reg = {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}
    s1_ok = s12.compute_non_compensatory_phi_s1_v34(n_rows, reg, ("2026-12-18", "2026-12-19"), t_rows)
    assert s1_ok["layer"] == "S-1" and s1_ok["status"] == "PASS"
    assert s12.compute_non_compensatory_phi_s1_v34(n_rows, reg, None, t_rows)["status"] == "INVALID"
    assert s12.compute_non_compensatory_phi_s1_v34(n_rows, reg, (), t_rows)["status"] == "INVALID"

    core = s12.load_core_module(CORE_PATH)
    sim0 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    s2_ok = s12.compute_non_compensatory_psi_s2_v34(sim0.имена, sim0.tier, sim0.мощность, l_rows, ("2026-12-18",))
    assert s2_ok["layer"] == "S-2" and s2_ok["status"] == "PASS"
    comb = s12.evaluate_s1_s2_combined_v34(s1_ok, s2_ok)
    assert st_12.verify_s1_s2_statements(s1_ok, s2_ok, comb)[0]
    assert s12.compute_non_compensatory_psi_s2_v34(sim0.имена, sim0.tier, sim0.мощность, l_rows, None)["status"] == "INVALID"


def test_pass1_02_weekly_cross_cell_csv_dedup_and_28day_drought():
    sch_n = _load_schema("needs_profiles_v3_4.schema.json")
    clean_n = _load_csv("needs_profiles_v3_4_template.csv").strip()
    both_wk = clean_n + "\nND-2026-0299,2026-W51,2026-12-19T10:00:00Z,CELL-FL-02,P-001,medical_consultation,need_present,1.0,1.0,visit_eq,period_snapshot"
    rep_bw, _ = s12.validate_s1_s2_csv_v34("needs_profiles_v34", both_wk, sch_n)
    assert (not rep_bw.ok) and any("WEEKLY|" in k for k in rep_bw.duplicate_logical_keys)

    d0 = datetime(2026, 12, 14)
    days28 = [(d0 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(28)]
    rows28 = []
    for i, d in enumerate(days28):
        ts = f"{d}T10:00:00Z"
        wd = 0.0 if i < 3 else 22.4
        for cat, ns, nq, dq, u in [("water", "need_present", 20.0, wd, "L"), ("food", "need_present", 2500.0, 2500.0, "kcal"), ("energy_heat", "need_present", 15.0, 15.0, "kWh"), ("housing", "need_present", 18.0, 18.0, "m2_day"), ("medical_medication", "no_need_confirmed", 0.0, 0.0, "dose_unit")]:
            rows28.append({"cell_id": "CELL-FL-01", "period_id": d, "timestamp_utc": ts, "participant_pseudonym": "P-001", "category": cat, "need_status": ns, "need_qty": nq, "delivered_qty": dq, "unit": u})
    for wk in ("2026-W51", "2026-W52", "2026-W53", "2027-W01"):
        ts_day = next(d for d in days28 if s12._date_to_iso_week_id(d) == wk)
        rows28.append({"cell_id": "CELL-FL-01", "period_id": wk, "timestamp_utc": f"{ts_day}T10:00:00Z", "participant_pseudonym": "P-001", "category": "medical_consultation", "need_status": "no_need_confirmed", "need_qty": 0.0, "delivered_qty": 0.0, "unit": "visit_eq"})
    assert s12.compute_non_compensatory_phi_s1_v34(rows28, {"CELL-FL-01": ("P-001",)}, days28)["status"] == "DEFICIT"


def test_pass1_03_bilateral_transfers_distinct_signers_and_multihop():
    sch_tr = _load_schema("transfer_events_v3_4.schema.json")
    hdr_tr = "source_record_id,effective_period_id,timestamp_utc,participant_pseudonym,from_cell_id,to_cell_id,signed_by_from_cell,from_signer_id,signed_by_to_cell,to_signer_id,record_kind"
    assert not s12.validate_s1_s2_csv_v34("transfer_events_v34", hdr_tr + "\nTR-2026-1,2026-12-19,2026-12-18T18:00:00Z,P-001,CELL-FL-01,CELL-FL-02,true,SGN-SAME,true,SGN-SAME,transfer_event", sch_tr)[0].ok
    _, n_rows = s12.validate_s1_s2_csv_v34("needs_profiles_v34", _load_csv("needs_profiles_v3_4_template.csv"), _load_schema("needs_profiles_v3_4.schema.json"))
    _, t_rows = s12.validate_s1_s2_csv_v34("transfer_events_v34", _load_csv("transfer_events_v3_4_template.csv"), sch_tr)
    n_def = [dict(r, delivered_qty=8.0) if (r["participant_pseudonym"] == "P-001" and r["period_id"] == "2026-12-18" and r["category"] == "water") else r for r in n_rows]
    phi_pd = s12.compute_non_compensatory_phi_s1_v34(n_def, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), t_rows)
    assert phi_pd["status"] == "DEFICIT" and phi_pd["phi_I_min"] == 0.40


def test_pass1_04_contour2_tranches_cooldown_ostrom_and_fake_success():
    gov = pls.OstromPLSGovernor(t0_cooldown=2, successes_for_t2=2, successes_for_t3=4, require_s3_verdict=False, require_hardship_res=False)
    gov.register_master("M-001", initial_tranche=1, verified_exergy_track=0.0)
    gov.register_master("M-002", initial_tranche=1, verified_exergy_track=0.0)
    gov.register_master("M-004", initial_tranche=3, verified_exergy_track=120.0)
    gov.register_master("M-005", initial_tranche=3, verified_exergy_track=150.0)
    gov.register_master("M-006", roles=("ogas_l3_auditor",), initial_tranche=3, verified_exergy_track=200.0)
    s12_pass = {"overall_status": "PASS", "contour2_expansion_allowed": True}

    a1 = gov.evaluate_application(1, "PLS-M1-A", "M-001", 50.0, 60.0, s12_pass)
    assert a1["approved"] and abs(a1["approved_cap_q"] - 12.0) < 1e-9
    assert gov.record_project_outcome(2, "PLS-M1-A", "SUCCESS", va_net=10.0, r_e_maint=0.5, y_accepted=True, exergy_gain=5.0)["status"] == "INVALID_FAKE_SUCCESS"
    gov.record_project_outcome(2, "PLS-M1-A", "SUCCESS", va_net=15.0, r_e_maint=1.1, y_accepted=True, exergy_gain=8.0)

    gov.evaluate_application(1, "PLS-M2-1", "M-002", 12.0, 60.0, s12_pass)
    assert gov.record_project_outcome(2, "PLS-M2-1", "FAIL", external_crisis=False)["cooldown_until_tick"] == 4
    gov.evaluate_application(4, "PLS-M2-2", "M-002", 12.0, 60.0, s12_pass)
    assert gov.record_project_outcome(5, "PLS-M2-2", "FAIL", external_crisis=False)["cooldown_until_tick"] == 9
    assert gov.evaluate_application(10, "PLS-M2-3A", "M-002", 12.0, 60.0, s12_pass)["status"] == "OSTROM_REQUIRED"
    assert gov.evaluate_application(10, "PLS-M2-3D", "M-002", 12.0, 60.0, s12_pass, peer_guarantor_ids=("M-004", "M-006"))["status"] == "INVALID"
    assert gov.evaluate_application(10, "PLS-M2-3OK", "M-002", 12.0, 60.0, s12_pass, peer_guarantor_ids=("M-004", "M-005"))["approved"]
    f3 = gov.record_project_outcome(11, "PLS-M2-3OK", "FAIL", external_crisis=False)
    assert f3["cooldown_until_tick"] == 19 and gov.masters["M-004"].tranche_level == 2 and f3["hh_b1_debt"] == 0.0
    assert gov.verify_log_chain()


def run_all():
    ok_b, sha_b = s12.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_b
    for fn in (
        test_pass1_01_schemas_templates_and_mandatory_expected_periods,
        test_pass1_02_weekly_cross_cell_csv_dedup_and_28day_drought,
        test_pass1_03_bilateral_transfers_distinct_signers_and_multihop,
        test_pass1_04_contour2_tranches_cooldown_ostrom_and_fake_success,
    ):
        fn()
    ok_a, sha_a = s12.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_a and sha_a == sha_b
    print(f"STAGE 02 S1/S2 + PLS/OSTROM PASS | SHA-256 = {sha_a}")


if __name__ == "__main__":
    run_all()
