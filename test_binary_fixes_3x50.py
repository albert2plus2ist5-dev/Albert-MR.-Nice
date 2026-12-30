"""
test_binary_fixes_3x50.py
Регрессионные тесты бинарных и предпилотных исправлений QBit v3.4 Unified + 3x50:
  - #105–#114 (худший мост кольца, запрет ложного покоя 40/50, мульти-роли, Данбар, SFC);
  - Единая база eta_ex_0 = 0.50 (DEFAULT_ETA_EX_0) + поддержка passport_eta_ex_0;
  - Строгий fail-closed RFC-4180 CSV-парсер в веб-симуляторе;
  - Точный программный подсчёт 16 теорем Lean 4 (13 разделов, 0 sorry).
Ядро QBit_v1_5_verified_RU.py не изменяется (0 байт изменений).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import bridge_fsm as bf
import core_to_s123_adapter_v34 as adp
import qbit_s123_pilot_validator_v3_2 as v32
import qbit_s3_meters_v3_4 as s3m
import sfc_trivium_quadrivium_v34 as sfc
import triune_measure_50_v34 as tri

CORE_FILE = os.path.join(THIS_DIR, "QBit_v1_5_verified_RU.py")
EXPECTED_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
SIM_HTML = os.path.join(THIS_DIR, "qbit_simulator_nominal_real_v34.html")
LEAN_FILE = os.path.join(THIS_DIR, "formal", "QBit_Core_Statements.lean")


def test_core_lock_unchanged_3x50():
    assert hashlib.sha256(open(CORE_FILE, "rb").read()).hexdigest() == EXPECTED_SHA256


def test_lean_exact_16_theorems_and_zero_sorry():
    lean_txt = open(LEAN_FILE, "r", encoding="utf-8").read()
    body = lean_txt.split("namespace QBit.Core")[1]
    assert "sorry" not in body
    assert "rcases" not in body and "import Mathlib" not in lean_txt, "Найдена зависимость от Mathlib в чистом Lean 4 файле!"
    theorems = re.findall(r"^theorem\s+(\S+)", body, re.M)
    assert len(theorems) == 16, f"Ожидалось 16 теорем Lean 4, найдено {len(theorems)}: {theorems}"
    assert "triune_3x50_deficit_not_hidden" in theorems and "vif_gage_glanvill_monotone" in theorems


def test_dunbar_cluster_architect_belt_pre_breach_and_cell_check():
    b_ab = bf.AdaptiveHysteresisBridge("D-AB", 150.0, 150.0); b_ab.b1_balance_q = 25.0
    b_bc = bf.AdaptiveHysteresisBridge("D-BC", 150.0, 150.0); b_bc.b1_balance_q = 120.0
    b_ca = bf.AdaptiveHysteresisBridge("D-CA", 150.0, 150.0); b_ca.b1_balance_q = 15.0
    res = tri.evaluate_dunbar_triad_cluster({"A": 40, "B": 40, "C": 40}, [("A", "B", b_ab), ("B", "C", b_bc), ("C", "A", b_ca)])
    assert res["status"] == "DEFICIT" and res["contour2_allowed"] is False and res["bridge_belts"]["D-BC"]["belt"] == "ARCHITECT_ZONE"

    b_bc.b1_balance_q = 160.0
    res_inv = tri.evaluate_dunbar_triad_cluster({"A": 40, "B": 40, "C": 40}, [("A", "B", b_ab), ("B", "C", b_bc), ("C", "A", b_ca)], dry_run_netting=False)
    assert res_inv["status"] == "INVALID" and res_inv["pre_netting_breach"] and res_inv["contour2_allowed"] is False and b_bc.b1_balance_q == 160.0

    try:
        tri.evaluate_dunbar_triad_cluster({"A": 40, "B": 40, "C": 40}, [("X", "Y", b_ab), ("Y", "Z", b_bc), ("Z", "X", b_ca)])
        raise AssertionError("Незарегистрированные ячейки в рёбрах прошли!")
    except ValueError as exc:
        assert "cell_populations" in str(exc)


def test_false_calm_40_50_closed_and_multi_role_alerts():
    for kw, exp_role in (
        ({"phi_i_min": 0.85}, "MASTER"),
        ({"r_e_maint": 0.85}, "ARCHITECT"),
        ({"r_k": 0.85}, "ARCHITECT"),
        ({"eroi_op": 2.9}, "ARCHITECT"),
    ):
        base = dict(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.10, r_k=1.05, eroi_op=10.0)
        base.update(kw)
        out = tri.compute_triune_measure_50(**base)
        assert out["status"] == "DEFICIT" and (not out["contour2_allowed"]) and exp_role in out["active_alerts_roles"]

    dbl = tri.compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=False, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=False, r_e_maint=0.80, r_k=1.0, eroi_op=10.0)
    assert dbl["status"] == "INVALID" and set(dbl["active_alerts_roles"]) == {"MASTER", "ENGINEER", "ARCHITECT"}


def test_project_adapter_live_telemetry_unified_eta0_and_fail_closed():
    res_m = tri.project_adapter_tick_to_3x50({"s1": {"phi_I_min": 1.0}, "s3": {"kirchhoff_ok": True, "energy": {"R_E_maint": 1.1}, "capital": {"reproduction_ratio_K": 1.05}}})
    assert res_m["status"] == "INVALID" and res_m["I_50"] == 0.0
    res_inc = tri.project_adapter_tick_to_3x50({"s1": {"phi_I_min": 1.0}, "s3": {"kirchhoff_ok": True, "meters": {"status": "INCOMPLETE"}, "energy": {"R_E_maint": 1.1}, "capital": {"reproduction_ratio_K": 1.05}}})
    assert res_inc["status"] == "INVALID" and res_inc["I_50"] == 0.0

    # Проверка единой базы eta_ex_0 = 0.50 на живом полевом профиле (eta_ex = 0.50 -> PASS, не ложный DEFICIT!)
    field_tick = {
        "s1": {"status": "PASS", "phi_I_min": 1.0},
        "s3": {
            "status": "PASS",
            "kirchhoff_ok": True,
            "meters": {
                "status": "PASS",
                "blackout_detected": False,
                "total_primary_gross_kwh": 1000.0,
                "total_primary_self_kwh": 100.0,
                "total_primary_net_ex_kwh": 900.0,
                "total_primary_useful_ex_kwh": 450.0,
            },
            "energy": {"R_E_maint": 1.10},
            "capital": {"reproduction_ratio_K": 1.05},
        },
    }
    p_field = tri.project_adapter_tick_to_3x50(field_tick)
    assert p_field["derived_live_telemetry"]["eta_ex_0"] == tri.DEFAULT_ETA_EX_0 == 0.50
    assert p_field["I_50"] == 50.0 and p_field["status"] == "PASS" and p_field["contour2_allowed"] is True

    p_strict = tri.project_adapter_tick_to_3x50(field_tick, eta_ex_0=0.89)
    assert p_strict["status"] == "DEFICIT" and p_strict["I_50"] < 30.0 and "ENGINEER" in p_strict["active_alerts_roles"]
    field_tick_pass = json.loads(json.dumps(field_tick))
    field_tick_pass["s3"]["meters"]["passport_eta_ex_0"] = 0.89
    p_passport = tri.project_adapter_tick_to_3x50(field_tick_pass)
    assert p_passport["status"] == "DEFICIT" and p_passport["derived_live_telemetry"]["eta_ex_0"] == 0.89

    core = v32.load_core_module(CORE_FILE)
    sim = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    adapter = adp.CoreToS123AdapterV34(sim, hmac_secret=b"live-3x50-test")
    row = sim.шаг(1, режим="normal")
    snap = adapter.capture_step(1, "2026-12-25", row)
    ares = adapter.evaluate_tick(snap, core_lock_ok=True, t_ambient_c=25.0)
    proj = tri.project_adapter_tick_to_3x50(ares)
    assert proj["derived_live_telemetry"]["from_meters"] is True
    assert proj["derived_live_telemetry"]["eta_ex_0"] == 0.50
    assert 0.85 <= proj["derived_live_telemetry"]["eta_ex_t"] <= 0.92
    assert 8.0 <= proj["derived_live_telemetry"]["eroi_op"] <= 12.0
    assert proj["status"] == "PASS" and proj["contour2_allowed"] is True

    # Регрессия сквозного замка 3x50: сбой core_lock, crypto/ogas, S-2 DEFICIT, S-1 INVALID и vector8_required
    ares_bad_core = adapter.evaluate_tick(snap, core_lock_ok=False, t_ambient_c=25.0)
    p_bc = tri.project_adapter_tick_to_3x50(ares_bad_core)
    assert p_bc["status"] == "INVALID" and (not p_bc["contour2_allowed"]) and "ARCHITECT" in p_bc["active_alerts_roles"]

    ares_bad_s2 = dict(ares, s2={"layer": "S-2", "status": "DEFICIT", "passed": False})
    p_s2 = tri.project_adapter_tick_to_3x50(ares_bad_s2)
    assert p_s2["status"] == "DEFICIT" and (not p_s2["contour2_allowed"]) and "ENGINEER" in p_s2["active_alerts_roles"]

    ares_bad_cr = dict(ares, s3={**ares["s3"], "status": "INVALID", "crypto_ok": False, "ogas_audit_required": True})
    p_cr = tri.project_adapter_tick_to_3x50(ares_bad_cr)
    assert p_cr["status"] == "INVALID" and (not p_cr["contour2_allowed"]) and "ENGINEER" in p_cr["active_alerts_roles"] and "MASTER" in p_cr["active_alerts_roles"]

    ares_bad_s1 = dict(ares, s1={"layer": "S-1", "status": "INVALID", "passed": False, "phi_I_min": 1.0})
    p_s1 = tri.project_adapter_tick_to_3x50(ares_bad_s1)
    assert p_s1["status"] == "INVALID" and (not p_s1["contour2_allowed"])

    ares_v8 = dict(ares, s3={**ares["s3"], "status": "DEFICIT", "vector8_required": True})
    p_v8 = tri.project_adapter_tick_to_3x50(ares_v8)
    assert p_v8["status"] == "DEFICIT" and (not p_v8["contour2_allowed"]) and "ENGINEER" in p_v8["active_alerts_roles"]


def test_sfc_vif_gage_strict_zone_and_shock_validation():
    for bad_zone in ("mars", "", "NORTH", 123, None):
        try:
            sfc.simulate_protogenic_vif_gage_sfc(latitude_zone=bad_zone)
            raise AssertionError(f"Принята bad_zone={bad_zone!r}")
        except ValueError as exc:
            assert "latitude_zone" in str(exc)
    for bad_shock in ((8, 5), (True, 5), (1, False), (1,), (1, 2, 3), "5-8"):
        try:
            sfc.simulate_protogenic_vif_gage_sfc(shock_cycles=bad_shock)
            raise AssertionError(f"Принят bad_shock={bad_shock!r}")
        except ValueError as exc:
            assert "shock_cycles" in str(exc)


def test_websim_3bridge_corridor_all_t0_2ndlaw_and_rfc4180_import():
    html = open(SIM_HTML, "r", encoding="utf-8").read()
    for token in (
        "worstBridge", "40 - EPS", "25 - EPS", "hardDeficitLock", "activeRoles",
        "parseCsvLineRFC4180", "parseAndApplyV34CsvText", "STRICT_NUM_RE", "importV34Csv", "fridgeTemp", "kpi-line-sub",
        "tk <= 0 || t0k <= 0", "tc < -270", "hdr.includes('lambda_q')", 
    ):
        assert token in html, f"В веб-симуляторе отсутствует обязательный фикс '{token}'"

    passport = {"Электростанция_1": ("electricity",), "Котельная_Теплосеть": ("heat",), "Холодильник_Больница": ("cooling",)}
    for t0_v in (-15.0, 2.0, 10.0, 25.0, 35.0):
        t_cold = f"{t0_v - 10.0:.1f}"
        bad_2nd_csv = "\n".join([
            "source_record_id,period_id,timestamp_utc,cell_id,node_id,meter_id,calibration_id,meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured,unit,record_kind",
            f"EM-SIM-0001,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Электростанция_1,MTR-E01,CAL-2026-E01,primary_generation,electricity,NA,NA,1000.0,100.0,NA,0.50,kWh,measurement",
            f"EM-SIM-0002,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Котельная_Теплосеть,MTR-H01,CAL-2026-H01,primary_generation,heat,90.0,{t0_v:.1f},1000.0,50.0,NA,0.50,kWh,measurement",
            f"EM-SIM-0003,2026-12-25,2026-12-25T12:00:00Z,CELL-FL-01,Холодильник_Больница,MTR-C01,CAL-2026-C01,secondary_conversion,cooling,{t_cold},{t0_v:.1f},200.0,20.0,0.1,0.78,kWh,measurement",
        ]) + "\n"
        rep_b, rows_b = s3m.validate_energy_meters_csv_v34(bad_2nd_csv)
        assert rep_b.ok
        ev_b = s3m.evaluate_energy_meters_v34(
            rows_b, expected_periods=("2026-12-25",),
            node_carrier_passport=passport,
            expected_ambient_c_by_period={"2026-12-25": t0_v},
        )
        assert ev_b["status"] == "INVALID", f"Failed at T0={t0_v}: {ev_b['status']}"

    if shutil.which("node") is not None:
        node_code = r"""
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[1], 'utf8');
const js = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const ids = [...new Set([...html.matchAll(/id="([^"]+)"/g)].map(m => m[1]))];
const els = {};
for (const id of ids) {
  els[id] = { id, value: '0', checked: false, type: 'text', textContent: '', className: '', style: {}, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    classList: { classes: new Set(), add(c){this.classes.add(c);}, remove(c){this.classes.delete(c);}, contains(c){return this.classes.has(c);} }
  };
}
for (const m of html.matchAll(/<input[^>]*id="([^"]+)"[^>]*>/g)) {
  const tag = m[0], id = m[1];
  const tm = tag.match(/type="([^"]+)"/); if (tm) els[id].type = tm[1];
  const vm2 = tag.match(/value="([^"]+)"/); if (vm2) els[id].value = vm2[1];
  if (/\bchecked\b/.test(tag)) els[id].checked = true;
}
els['sel-prio'].value = 'CONTOUR_2_DEVELOPMENT';
let lastCsv = null;
const ctx = vm.createContext({
  document: { getElementById: (id) => els[id], createElement: () => ({ href: '', download: '', click(){} }) },
  Blob: class Blob { constructor(parts){ lastCsv = parts.join(''); } },
  URL: { createObjectURL: () => 'blob:mock' },
  Math, Number, Set, String, parseFloat, parseInt, isFinite, console,
});
vm.runInContext(js, ctx);
vm.runInContext('applyPreset("bakery_ok")', ctx);
els['sl-bbc'].value = '160'; vm.runInContext('recalc()', ctx);
const bStatus = els['hdr-status'].textContent;
els['sl-bbc'].value = '20'; els['sl-phi'].value = '0.85'; vm.runInContext('recalc()', ctx);
const fcStatus = els['hdr-status'].textContent;
vm.runInContext('applyPreset("bakery_ok")', ctx);
const badCsv = 'meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured\nprimary_generation,electricity,NA,NA,ABC,10,NA,0.5\n';
const impRes = ctx.parseAndApplyV34CsvText(badCsv);
const impStatus = els['hdr-status'].textContent;
vm.runInContext('applyPreset("bakery_ok")', ctx);
const quotedCsv = 'node_id,meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured\n"Пекарня, ""Центр"" (Юг)",primary_generation,electricity,NA,NA,1000,100,NA,0.50\n';
const qRes = ctx.parseAndApplyV34CsvText(quotedCsv);
const qStatus = els['hdr-status'].textContent;
vm.runInContext('applyPreset("bakery_ok")', ctx);
const unclosedCsv = 'node_id,meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured\n"Пекарня, Центр,primary_generation,electricity,NA,NA,1000,100,NA,0.50\n';
const uRes = ctx.parseAndApplyV34CsvText(unclosedCsv);
const uStatus = els['hdr-status'].textContent;
els['sl-t0'].value = '2'; els['chk-2nd'].checked = false; vm.runInContext('exportV34Csv()', ctx);
console.log(JSON.stringify({ bStatus, fcStatus, impOk: impRes.ok, impStatus, qOk: qRes.ok, qStatus, uOk: uRes.ok, uStatus, winterBadCsv: lastCsv }));
"""
        proc = subprocess.run(["node", "-e", node_code, SIM_HTML], capture_output=True, text=True, check=True)
        j = json.loads(proc.stdout)
        assert j["bStatus"] == "STATUS: INVALID" and j["fcStatus"] == "STATUS: DEFICIT"
        assert (not j["impOk"]) and j["impStatus"] == "STATUS: INVALID"
        assert j["qOk"] and j["qStatus"] == "STATUS: PASS"
        assert (not j["uOk"]) and j["uStatus"] == "STATUS: INVALID"
        rep_w, rows_w = s3m.validate_energy_meters_csv_v34(j["winterBadCsv"])
        assert rep_w.ok
        assert s3m.evaluate_energy_meters_v34(rows_w, expected_periods=("2026-12-25",), node_carrier_passport=passport, expected_ambient_c_by_period={"2026-12-25": 2.0})["status"] == "INVALID"


def run_all():
    for fn in (
        test_core_lock_unchanged_3x50,
        test_lean_exact_16_theorems_and_zero_sorry,
        test_dunbar_cluster_architect_belt_pre_breach_and_cell_check,
        test_false_calm_40_50_closed_and_multi_role_alerts,
        test_project_adapter_live_telemetry_unified_eta0_and_fail_closed,
        test_sfc_vif_gage_strict_zone_and_shock_validation,
        test_websim_3bridge_corridor_all_t0_2ndlaw_and_rfc4180_import,
    ):
        fn()
    print("[PASS] test_binary_fixes_3x50.py — ВСЕ 7 РЕГРЕССИОННЫХ БЛОКОВ (#105-#114 + ETA0 + RFC-4180 + LEAN 16) OK.")


if __name__ == "__main__":
    run_all()
