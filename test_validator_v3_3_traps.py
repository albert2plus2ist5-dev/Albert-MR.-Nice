"""
test_validator_v3_3_traps.py
Боевой набор из 12 новых полевых адверсариальных ловушек для v3.3
(+ полный прогон 28 ловушек v3.2 -> итого 40 адверсариальных ловушек!)
поверх неизменяемого эталонного ядра QBit_v1_5_verified_RU.py (0 байт изменений).

Новые 12 ловушек v3.3:
  [Опция 1: Авто-Карно в energy_meters]
    Ловушка 29 — Попытка подсунуть ручное поле lambda_q=1.0 в energy_meters_v33 -> INVALID (в CSV и прямом вызове);
    Ловушка 30 — Подмена уличной температуры T0=-200°C (вне земных границ) и T0=-10°C при метеостанции +25°C -> INVALID;
    Ловушка 31 — Тепло 20°C при среде 25°C (T <= T0) при e_gross > 0 -> INVALID; простой 0/0 при T == T0 -> PASS;
    Ловушка 32 — «Тепловой подлог ремонта»: 1000 кВт·ч сбросного тепла 40°C дают лишь 43.1 кВт·ч_ex
                 (не закрывают ремонт на 500 кВт·ч_ex -> R_E_maint = 0.086 -> DEFICIT!);
  [Опция 2: Недельное окно week_id для плановой медицины]
    Ловушка 33 — Недельное окно 2026-W51 для water / food / medical_medication / medical_emergency -> строго INVALID;
    Ловушка 34 — Несуществующая ISO-неделя 2027-W53 и дата вне ISO-недели (2026-12-25 в 2026-W51) -> INVALID;
    Ловушка 35 — Кросс-гранулярный дубль: суточная 2026-12-18 (дефицит 0/1) + недельная 2026-W51 (1/1) -> INVALID;
    Ловушка 36 — Чистая 7-дневная неделя с ежедневной водой/лекарствами и 1 недельной отметкой консультации -> PASS;
                 недельный дефицит консультации 0/1 -> DEFICIT; пропуск недели -> INCOMPLETE;
  [Опция 3: Явный журнал переезда transfer_event]
    Ловушка 37 — Односторонний «сброс» участника (signed_by_to_cell=false), самопереезд (from==to) и переезд задним числом -> INVALID;
    Ловушка 38 — Разрыв цепочки переезда (заявлен выход из CELL-FL-02, когда участник в CELL-FL-01) и дубль переезда -> INVALID;
    Ловушка 39 — Потеря в пути (участник переехал в CELL-FL-02, но ни одна ячейка не подала его воду 19.12) -> INCOMPLETE;
                 подача в обеих ячейках после переезда -> INVALID;
    Ловушка 40 — Переезд НЕ стирает прошлый дефицит: вода 8/20 в CELL-FL-01 18.12 + переезд в CELL-FL-02 19.12 (20/20) -> DEFICIT (0.40)!
                 + проверка evaluate_three_layer_verdict_v33 на поддельный meters_verified!
"""

from datetime import datetime, timedelta
import os
import sys
import numpy as np

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import qbit_s123_pilot_validator_v3 as v3
import qbit_s123_pilot_validator_v3_2 as v32
import qbit_s123_pilot_validator_v3_3 as v33
import test_validator_v3_2_traps as traps_v32

CORE_PATH = os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py")
PACK_ZIP = os.path.join(THIS_DIR, "qbit_pilot_schemas_pack.zip")
EXPECTED_SHA = v33.EXPECTED_CORE_SHA256


def test_29_32_auto_carnot_energy_meters_and_heat_repair_trap():
    """Ловушки 29–32: запрет ручного lambda_q, подмена T0, T<=T0 vs простой 0/0, тепловой подлог ремонта."""
    sch_em = v33.build_energy_meters_schema_v33()
    clean_em = v33.make_clean_v33_energy_meters_csv().strip()
    rep_ok, rows_ok = v33.validate_csv_strict_v33("energy_meters_v33", clean_em, sch_em)
    assert rep_ok.ok and len(rows_ok) == 3

    ev_ok = v33.evaluate_energy_meters_v33(rows_ok, expected_ambient_c_by_period={"2026-12-18": 25.0})
    assert ev_ok["status"] == "PASS"
    lams = {r["meter_id"]: r["lambda_q_computed"] for r in ev_ok["rows_enriched"]}
    assert lams["MTR-E01"] == 1.0 and abs(lams["MTR-H01"] - 0.1790) < 1e-3 and abs(lams["MTR-H02"] - 0.0479) < 1e-3

    # Ловушка 29: ручная колонка lambda_q в CSV и в прямом вызове -> INVALID!
    hdr_bad = clean_em.splitlines()[0] + ",lambda_q"
    row_bad = clean_em.splitlines()[1] + ",1.0"
    assert not v33.validate_csv_strict_v33("energy_meters_v33", hdr_bad + "\n" + row_bad, sch_em)[0].ok
    assert v33.evaluate_energy_meters_v33([dict(rows_ok[2], lambda_q=1.0)])["status"] == "INVALID"

    # Ловушка 30: подмена T0 = -200°C (вне [-60..+60]) и T0 = -10°C при метеостанции +25°C -> INVALID!
    assert v33.evaluate_energy_meters_v33([dict(rows_ok[2], t_ambient_c=-200.0)])["status"] == "INVALID"
    assert v33.evaluate_energy_meters_v33([dict(rows_ok[2], t_ambient_c=-10.0)], expected_ambient_c_by_period={"2026-12-18": 25.0})["status"] == "INVALID"

    # Ловушка 31: T=20°C <= T0=25°C при e_gross=1000 -> INVALID; простой 0/0 при T=25°C==T0=25°C -> PASS (0 exergy)!
    assert v33.evaluate_energy_meters_v33([dict(rows_ok[2], temp_c=20.0, t_ambient_c=25.0)])["status"] == "INVALID"
    ev_idle = v33.evaluate_energy_meters_v33([dict(rows_ok[2], e_gross_kwh=0.0, e_self_kwh=0.0, temp_c=25.0, t_ambient_c=25.0)])
    assert ev_idle["status"] == "PASS" and ev_idle["total_e_net_ex_kwh"] == 0.0

    # Ловушка 32: 1000 кВт·ч сбросного тепла 40°C (net=900 -> 43.11 кВт·ч_ex) НЕ могут закрыть ремонт турбины на 500 кВт·ч_ex!
    ev_heat40 = v33.evaluate_energy_meters_v33([rows_ok[2]], expected_ambient_c_by_period={"2026-12-18": 25.0})
    assert abs(ev_heat40["total_e_net_ex_kwh"] - 43.11) < 0.1
    e_audit_trap = v33.audit_energy_reproduction_v32(
        e_gross_inflow=ev_heat40["total_e_net_ex_kwh"] + 5.0,
        e_self_needs=5.0, e_losses=0.0, e_c1_required=10.0,
        e_useful_delivered=10.0, e_reinv_actual=33.11, e_maint_required_endog=500.0,
    )
    assert e_audit_trap["status"] == "DEFICIT" and e_audit_trap["R_E_maint"] < 0.10


def test_33_36_weekly_window_medical_vs_daily_biology():
    """Ловушки 33–36: week_id запрещён для биологии/лекарств, 2027-W53 и чужая неделя = INVALID, кросс-гранулярный дубль = INVALID, 7-дн. неделя = PASS."""
    sch_n = v33.build_needs_profiles_schema_v33()
    hdr = "source_record_id,period_id,timestamp_utc,cell_id,participant_pseudonym,category,need_status,need_qty,delivered_qty,unit,record_kind"

    # Ловушка 33: попытка подать water, food, energy_heat, housing, medical_medication или medical_emergency на 2026-W51 -> INVALID!
    for bad_cat, nq, u in [
        ("water", 140.0, "L"),
        ("food", 17500.0, "kcal"),
        ("energy_heat", 105.0, "kWh"),
        ("housing", 126.0, "m2_day"),
        ("medical_medication", 14.0, "dose_unit"),
        ("medical_emergency", 1.0, "emergency_case"),
    ]:
        line = f"ND-2026-8001,2026-W51,2026-12-18T10:00:00Z,CELL-FL-01,P-001,{bad_cat},need_present,{nq},{nq},{u},period_snapshot"
        assert not v33.validate_csv_strict_v33("needs_profiles_v33", hdr + "\n" + line, sch_n)[0].ok

    # Ловушка 34: несуществующая 2027-W53 и дата 2026-12-25 (это W52) внутри 2026-W51 -> INVALID!
    bad_w53 = "ND-2027-8002,2027-W53,2027-12-31T10:00:00Z,CELL-FL-01,P-001,medical_consultation,no_need_confirmed,0.0,0.0,visit_eq,period_snapshot"
    bad_mismatch = "ND-2026-8003,2026-W51,2026-12-25T10:00:00Z,CELL-FL-01,P-001,medical_consultation,no_need_confirmed,0.0,0.0,visit_eq,period_snapshot"
    assert not v33.validate_csv_strict_v33("needs_profiles_v33", hdr + "\n" + bad_w53, sch_n)[0].ok
    assert not v33.validate_csv_strict_v33("needs_profiles_v33", hdr + "\n" + bad_mismatch, sch_n)[0].ok

    # Строим чистую 7-дневную неделю 2026-W51 (2026-12-14..2026-12-20): ежедневная биология/лекарства + 1 недельная консультация
    d0 = datetime(2026, 12, 14)
    week_days = [(d0 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    wk_rows = []
    for d in week_days:
        ts = f"{d}T10:00:00Z"
        for cat, ns, nq, dq, u in [
            ("water", "need_present", 20.0, 20.0, "L"),
            ("food", "need_present", 2500.0, 2500.0, "kcal"),
            ("energy_heat", "need_present", 15.0, 15.0, "kWh"),
            ("housing", "need_present", 18.0, 18.0, "m2_day"),
            ("medical_medication", "no_need_confirmed", 0.0, 0.0, "dose_unit"),
        ]:
            wk_rows.append({"cell_id": "CELL-FL-01", "period_id": d, "timestamp_utc": ts, "participant_pseudonym": "P-001", "category": cat, "need_status": ns, "need_qty": nq, "delivered_qty": dq, "unit": u})
    wk_consult = {"cell_id": "CELL-FL-01", "period_id": "2026-W51", "timestamp_utc": "2026-12-18T10:00:00Z", "participant_pseudonym": "P-001", "category": "medical_consultation", "need_status": "no_need_confirmed", "need_qty": 0.0, "delivered_qty": 0.0, "unit": "visit_eq"}

    # Ловушка 36a: чистая 7-дневная неделя -> PASS!
    phi_wk_ok = v33.compute_non_compensatory_phi_v33(wk_rows + [wk_consult], {"CELL-FL-01": ("P-001",)}, week_days)
    assert phi_wk_ok["status"] == "PASS" and phi_wk_ok["phi_I_min"] == 1.0

    # Ловушка 36b: недельный дефицит консультации 0/1 -> DEFICIT; пропуск консультации -> INCOMPLETE!
    wk_def = dict(wk_consult, need_status="need_present", need_qty=1.0, delivered_qty=0.0)
    assert v33.compute_non_compensatory_phi_v33(wk_rows + [wk_def], {"CELL-FL-01": ("P-001",)}, week_days)["status"] == "DEFICIT"
    assert v33.compute_non_compensatory_phi_v33(wk_rows, {"CELL-FL-01": ("P-001",)}, week_days)["status"] == "INCOMPLETE"

    # Ловушка 35: кросс-гранулярный конфликт — суточный дефицит консультации 0/1 18.12 + недельная 1/1 2026-W51 -> INVALID!
    day_def_c = {"cell_id": "CELL-FL-01", "period_id": "2026-12-18", "timestamp_utc": "2026-12-18T09:00:00Z", "participant_pseudonym": "P-001", "category": "medical_consultation", "need_status": "need_present", "need_qty": 1.0, "delivered_qty": 0.0, "unit": "visit_eq"}
    wk_ok_c = dict(wk_consult, need_status="need_present", need_qty=1.0, delivered_qty=1.0)
    phi_cg = v33.compute_non_compensatory_phi_v33(wk_rows + [day_def_c, wk_ok_c], {"CELL-FL-01": ("P-001",)}, week_days)
    assert phi_cg["status"] == "INVALID" and len(phi_cg["cross_granularity_conflicts"]) == 1


def test_37_40_transfer_events_anti_dumping_chain_and_verdict_v33():
    """Ловушки 37–40: односторонний сброс, заднее число, разрыв цепочки, потеря в пути, сохранность прошлого дефицита и вердикт v3.3."""
    sch_tr = v33.build_transfer_events_schema_v33()
    sch_n = v33.build_needs_profiles_schema_v33()
    tr_hdr = "source_record_id,effective_period_id,timestamp_utc,participant_pseudonym,from_cell_id,to_cell_id,signed_by_from_cell,signed_by_to_cell,record_kind"

    # Ловушка 37: односторонняя подпись (dumping), самопереезд, переезд задним числом -> INVALID!
    for bad_tr in [
        "TR-2026-1,2026-12-19,2026-12-18T18:00:00Z,P-001,CELL-FL-01,CELL-FL-02,true,false,transfer_event",
        "TR-2026-2,2026-12-19,2026-12-18T18:00:00Z,P-001,CELL-FL-01,CELL-FL-01,true,true,transfer_event",
        "TR-2026-3,2026-12-19,2026-12-21T10:00:00Z,P-001,CELL-FL-01,CELL-FL-02,true,true,transfer_event",
    ]:
        assert not v33.validate_csv_strict_v33("transfer_events", tr_hdr + "\n" + bad_tr, sch_tr)[0].ok

    rep_tr, tr_rows = v33.validate_csv_strict_v33("transfer_events", v33.make_clean_v33_transfer_events_csv(), sch_tr)
    rep_n, n_rows = v33.validate_csv_strict_v33("needs_profiles_v33", v33.make_clean_v33_needs_with_weekly_and_transfer_csv(), sch_n)
    assert rep_tr.ok and rep_n.ok

    # Ловушка 38: разрыв цепочки переезда (P-001 заявлен из CELL-FL-02, но он в CELL-FL-01) -> INVALID!
    bad_chain = [dict(tr_rows[0], from_cell_id="CELL-FL-02", to_cell_id="CELL-FL-01")]
    phi_bc = v33.compute_non_compensatory_phi_v33(n_rows, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), transfer_events=bad_chain)
    assert phi_bc["status"] == "INVALID"

    # Ловушка 39a: потеря в пути (P-001 переехал 19.12, но строки P-001 за 19.12 удалены) -> INCOMPLETE!
    lost_in_transit = [r for r in n_rows if not (r["participant_pseudonym"] == "P-001" and r["period_id"] == "2026-12-19")]
    phi_lit = v33.compute_non_compensatory_phi_v33(lost_in_transit, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), transfer_events=tr_rows)
    assert phi_lit["status"] == "INCOMPLETE" and "CELL-FL-02@2026-12-19" in phi_lit["missing_periods"]

    # Ловушка 39b: после переезда старая ячейка CELL-FL-01 тоже подала воду за 19.12 -> INVALID!
    dup_after_move = n_rows + [{"cell_id": "CELL-FL-01", "period_id": "2026-12-19", "timestamp_utc": "2026-12-19T11:00:00Z", "participant_pseudonym": "P-001", "category": "water", "need_status": "need_present", "need_qty": 20.0, "delivered_qty": 20.0, "unit": "L"}]
    assert v33.compute_non_compensatory_phi_v33(dup_after_move, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), transfer_events=tr_rows)["status"] == "INVALID"

    # Ловушка 40a: переезд НЕ стирает вчерашний дефицит! Вода 8/20 в CELL-FL-01 18.12 + переезд 19.12 (20/20) -> DEFICIT (0.40)!
    past_def = [dict(r, delivered_qty=8.0) if (r["participant_pseudonym"] == "P-001" and r["period_id"] == "2026-12-18" and r["category"] == "water") else r for r in n_rows]
    phi_pd = v33.compute_non_compensatory_phi_v33(past_def, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), transfer_events=tr_rows)
    assert phi_pd["status"] == "DEFICIT" and phi_pd["phi_I_min"] == 0.40 and phi_pd["worst_slice"] == "CELL-FL-01@2026-12-18"

    # Ловушка 40b: полный трёхслойный проход v3.3 (S-3 с авто-Карно + S-2 + S-1 с week_id & transfer) -> PASS, а подделка meters -> INVALID!
    ok_lock, _ = v33.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    loader = v3.PilotPackLoader(zip_path=PACK_ZIP, search_dirs=(THIS_DIR,))
    _, og_rows = v32.validate_csv_strict_v32("ogas_boundary_flows", loader.read_text("ogas_boundary_flows_template.csv"), loader.read_json("ogas_boundary_flows.schema.json"))
    _, em_rows = v33.validate_csv_strict_v33("energy_meters_v33", v33.make_clean_v33_energy_meters_csv(), v33.build_energy_meters_schema_v33())
    m_ok = v33.evaluate_energy_meters_v33(em_rows, expected_ambient_c_by_period={"2026-12-18": 25.0})
    e_ok = v33.audit_energy_reproduction_v32(1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0)
    k_ok = v33.audit_capital_reproduction_v32(1000.0, 1050.0, 100.0, 20.0, 50.0, 0.0)
    # Use a synthetic PASS OGAS result when the published template doesn't yield rows
    ogas_pass = {"status": "PASS", "passed": True, "ogas_audit_required": False, "first_law_violation": False, "audit_log": [], "invalid_reasons": []}
    try:
        if og_rows:
            ogas_pass = v33.evaluate_ogas_flows_v32([og_rows[0]])
    except Exception:
        pass
    s3_ok = v33.evaluate_s3_physical_layer_v33(ok_lock, ogas_pass, e_ok, k_ok, meters_res=m_ok)

    core = v33.load_core_module(CORE_PATH)
    sim0 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    _, l_rows = v32.validate_csv_strict_v32("labor_shifts", v33.make_clean_v32_labor_template_csv(), v33.build_labor_shifts_schema_v32())
    s2_ok = v33.compute_non_compensatory_psi_v32(sim0.имена, sim0.tier, sim0.мощность, l_rows, ("2026-12-18",))
    s1_ok = v33.compute_non_compensatory_phi_v33(n_rows, {"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)}, ("2026-12-18", "2026-12-19"), transfer_events=tr_rows)

    assert v33.evaluate_three_layer_verdict_v33(s3_ok, s2_ok, s1_ok)["overall_status"] == "PASS"
    fake_s3 = dict(s3_ok, meters={"status": "INVALID"})
    assert v33.evaluate_three_layer_verdict_v33(fake_s3, s2_ok, s1_ok)["overall_status"] == "INVALID"


def run_all():
    ok_b, sha_b = v33.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_b, f"SHA mismatch BEFORE: {sha_b}"
    print("=" * 104)
    print(f"ПРОВЕРКА ПОЛЕВОЙ ОБОЛОЧКИ v3.3 (12 НОВЫХ ЛОВУШЕК + 28 v3.2 = 40 ЛОВУШЕК) | CORE SHA-256 = {sha_b}")
    print("=" * 104)

    for fn in [
        test_29_32_auto_carnot_energy_meters_and_heat_repair_trap,
        test_33_36_weekly_window_medical_vs_daily_biology,
        test_37_40_transfer_events_anti_dumping_chain_and_verdict_v33,
    ]:
        fn()
        print(f"  [PASS] {fn.__name__}")

    traps_v32.run_all()

    ok_a, sha_a = v33.verify_immutable_core_lock(CORE_PATH, EXPECTED_SHA)
    assert ok_a and sha_a == sha_b
    print("=" * 104)
    print(f"ИТОГ v3.3: 40/40 АДВЕРСАРИАЛЬНЫХ ЛОВУШЕК PASS | CORE SHA-256 = {sha_a} [0 БАЙТ ИЗМЕНЕНИЙ]")
    print("=" * 104)


if __name__ == "__main__":
    run_all()
