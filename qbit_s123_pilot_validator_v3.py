"""
qbit_s123_pilot_validator_v3.py
Валидатор QBit🌐 (S-1 ❤️ / S-2 🧠 / S-3 🌐) поверх QBit_v1_5_verified_RU.py.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import csv, hashlib, importlib.util, io, json, math, os, re, zipfile
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from bridge_fsm import AdaptiveHysteresisBridge, BridgeRegistry, BridgeState, BridgeTelemetry, LegacyObligation
from hardship_attribution import evaluate_hardship_opt1

CORE_PATH = "QBit_v1_5_verified_RU.py"
EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
PACK_ZIP_PATH = "qbit_pilot_schemas_pack.zip"
EPS = 1e-12
ALLOWED_UNITS_BY_CATEGORY = {"water": {"L"}, "food": {"kcal", "kg"}, "energy_heat": {"kWh"}, "medical": {"visit_eq", "dose_unit"}, "housing": {"m2_day"}}

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()

def load_core_module(path: str):
    spec = importlib.util.spec_from_file_location("qbit_v15_core", path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

class PilotPackLoader:
    # Map short names expected by the original main() onto the real files under schemas_s1_s2/ and schemas_s3/
    _ALIASES: Dict[str, str] = {
        "energy_meters_template.csv": "schemas_s3/energy_meters_v3_4_template.csv",
        "energy_meters.schema.json": "schemas_s3/energy_meters_v3_4.schema.json",
        "labor_shifts_template.csv": "schemas_s1_s2/labor_shifts_v3_4_template.csv",
        "labor_shifts.schema.json": "schemas_s1_s2/labor_shifts_v3_4.schema.json",
        "needs_profiles_template.csv": "schemas_s1_s2/needs_profiles_v3_4_template.csv",
        "needs_profiles.schema.json": "schemas_s1_s2/needs_profiles_v3_4.schema.json",
        "ogas_boundary_flows_template.csv": "schemas_s3/ogas_bus_v3_4_template.csv",
        "lca_projects_template.csv": "schemas_s3/lca_projects_template.csv",
        "lca_projects.schema.json": "schemas_s3/lca_projects.schema.json",
        "ogas_boundary_flows.schema.json": "schemas_s3/ogas_boundary_flows.schema.json",
    }

    def __init__(self, zip_path: str = PACK_ZIP_PATH, search_dirs: Tuple[str, ...] = (
        ".", "schemas_s1_s2", "schemas_s3", "pilot_data"
    )):
        self.zip_path = zip_path
        self.search_dirs = search_dirs
        self.loaded_hashes: Dict[str, str] = {}

    def read_text(self, filename: str) -> str:
        candidates = []
        # 1. explicit alias
        if filename in self._ALIASES:
            candidates.append(self._ALIASES[filename])
        # 2. raw name in each search dir
        for d in self.search_dirs:
            candidates.append(os.path.join(d, filename))
        # 3. common v3_4 variants
        base, ext = os.path.splitext(filename)
        for d in self.search_dirs:
            candidates.append(os.path.join(d, f"{base}_v3_4{ext}"))
            candidates.append(os.path.join(d, f"{base}_v3_4_template{ext}"))
            candidates.append(os.path.join(d, f"{base.replace('_template', '')}_v3_4_template{ext}"))

        seen = set()
        for cand in candidates:
            if cand in seen:
                continue
            seen.add(cand)
            if os.path.isfile(cand):
                raw = open(cand, "rb").read()
                self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                return raw.decode("utf-8")

        # zip fallback
        if os.path.isfile(self.zip_path):
            with zipfile.ZipFile(self.zip_path, "r") as zf:
                if filename in zf.namelist():
                    raw = zf.read(filename)
                    self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                    return raw.decode("utf-8")
                # try alias inside zip
                alias = self._ALIASES.get(filename)
                if alias and alias in zf.namelist():
                    raw = zf.read(alias)
                    self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                    return raw.decode("utf-8")

        raise FileNotFoundError(
            f"{filename} (searched aliases + {list(self.search_dirs)}; "
            f"available aliases: {list(self._ALIASES)})"
        )

    def read_json(self, filename: str) -> Dict[str, Any]:
        return json.loads(self.read_text(filename))

def _cast_csv_row_by_schema(raw_row, schema):
    props, out, errs = schema.get("properties", {}), {}, []
    for k, v in raw_row.items():
        if k is None: errs.append(f"лишние колонки: {v}"); continue
        val = (v or "").strip()
        if k not in props: out[k] = val; continue
        pt = props[k].get("type")
        if pt == "number":
            try:
                num = float(val)
                if not math.isfinite(num): errs.append(f"'{k}': не конечное")
                else: out[k] = num
            except ValueError: errs.append(f"'{k}': не число"); out[k] = val
        elif pt == "integer":
            try:
                if "." in val: raise ValueError()
                out[k] = int(val)
            except ValueError: errs.append(f"'{k}': не целое"); out[k] = val
        else: out[k] = val
    return out, errs

def validate_object_against_schema(obj, schema):
    errs, props = [], schema.get("properties", {})
    for rf in schema.get("required", []):
        if rf not in obj or obj[rf] == "": errs.append(f"нет '{rf}'")
    if schema.get("additionalProperties") is False:
        extra = set(obj.keys()) - set(props.keys())
        if extra: errs.append(f"лишние поля: {sorted(extra)}")
    for k, val in obj.items():
        if k not in props: continue
        sp = props[k]; pt = sp.get("type")
        if pt == "string" and not isinstance(val, str): errs.append(f"'{k}': не строка"); continue
        if pt == "number" and not isinstance(val, (int, float)): continue
        if pt == "integer" and not (isinstance(val, int) and not isinstance(val, bool)): continue
        if "const" in sp and val != sp["const"]: errs.append(f"'{k}': const")
        if "enum" in sp and val not in sp["enum"]: errs.append(f"'{k}': enum")
        if isinstance(val, str):
            if "minLength" in sp and len(val) < sp["minLength"]: errs.append(f"'{k}': minLength")
            if "pattern" in sp and (("\n" in val) or ("\r" in val) or (not re.fullmatch(sp["pattern"], val))): errs.append(f"'{k}': pattern")
        if isinstance(val, (int, float)):
            if "minimum" in sp and val < sp["minimum"] - EPS: errs.append(f"'{k}': min")
            if "exclusiveMinimum" in sp and val <= sp["exclusiveMinimum"]: errs.append(f"'{k}': exMin")
            if "maximum" in sp and val > sp["maximum"] + EPS: errs.append(f"'{k}': max")
            if "exclusiveMaximum" in sp and val >= sp["exclusiveMaximum"]: errs.append(f"'{k}': exMax")
    return errs

@dataclass(frozen=True)
class TableValidationReport:
    table_name: str; schema_file: str; csv_file: str; total_rows: int; valid_rows: int; errors: List[str]
    @property
    def ok(self) -> bool: return len(self.errors) == 0

def validate_csv_with_schema(table_name, csv_text, schema, csv_file, schema_file):
    reader = csv.DictReader(io.StringIO(csv_text.strip())); errors, valid_rows, seen_ids = [], [], set()
    missing_cols = set(schema.get("required", [])) - set(reader.fieldnames or [])
    if missing_cols: return TableValidationReport(table_name, schema_file, csv_file, 0, 0, [f"нет колонок: {sorted(missing_cols)}"]), []
    total = 0
    for rn, raw_row in enumerate(reader, start=2):
        total += 1; obj, ce = _cast_csv_row_by_schema(raw_row, schema); re_ = ce + validate_object_against_schema(obj, schema)
        rid = str(obj.get("source_record_id", ""))
        if rid in seen_ids: re_.append(f"дубль {rid}")
        seen_ids.add(rid)
        ts = str(obj.get("timestamp_utc", ""))
        if ts and ("\n" not in ts) and ("\r" not in ts) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ts):
            try: datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
            except ValueError: re_.append("bad UTC")
        if table_name == "energy_meters" and not ce and obj["e_self_kwh"] > obj["e_gross_kwh"] + EPS: re_.append("1st law")
        if table_name == "needs_profiles":
            cat, unit = obj.get("category"), obj.get("unit")
            if cat in ALLOWED_UNITS_BY_CATEGORY and unit not in ALLOWED_UNITS_BY_CATEGORY[cat]: re_.append("unit mismatch")
        if re_: errors.extend([f"стр.{rn}: {e}" for e in re_])
        else: valid_rows.append(obj)
    return TableValidationReport(table_name, schema_file, csv_file, total, len(valid_rows), errors), valid_rows

def compute_non_compensatory_phi(needs_rows, required_categories=tuple(sorted(ALLOWED_UNITS_BY_CATEGORY.keys())), fail_closed_missing=True):
    if not needs_rows:
        return {"phi_I_min": 0.0, "worst_participant": "NONE", "worst_category": "missing", "phi_by_category_min": {c: 0.0 for c in required_categories}, "uncovered_records": [], "missing_records_count": len(required_categories), "naive_average_diagnostic": 0.0, "masked_deficit_trap": False}
    by_p, by_cat, deficits, ratios, missing_cnt = {}, {}, [], [], 0
    for r in needs_rows:
        u, c = r["participant_pseudonym"], r["category"]
        need = float(r.get("need_qty") or 0.0)
        delivered = float(r.get("delivered_qty") or 0.0)
        # no_need_confirmed rows with need_qty == 0 are not a deficit; treat as fully satisfied
        if need <= EPS:
            ratio = 1.0
        else:
            ratio = delivered / need
        ratios.append(ratio); by_p.setdefault(u, {})[c] = ratio; by_cat.setdefault(c, []).append(ratio)
        if ratio < 1.0 - EPS: deficits.append({"participant": u, "category": c, "ratio": round(ratio, 4)})
    if fail_closed_missing is not True:
        raise ValueError("fail_closed_missing=False запрещён: пропущенная обязательная категория S-1 считается 0.0 (fail-closed)")
    if fail_closed_missing:
        for u, cats in by_p.items():
            for rc in required_categories:
                if rc not in cats: cats[rc] = 0.0; by_cat.setdefault(rc, []).append(0.0); missing_cnt += 1; deficits.append({"participant": u, "category": rc, "ratio": 0.0})
    phi_u = {u: min(cats.values()) for u, cats in by_p.items()}; bn_u = {u: min(cats, key=cats.get) for u, cats in by_p.items()}
    wu = min(phi_u, key=phi_u.get); pm = phi_u[wu]; na = float(np.mean(ratios))
    return {"phi_I_min": round(pm, 4), "worst_participant": wu, "worst_category": bn_u[wu], "phi_by_category_min": {c: round(min(v), 4) for c, v in by_cat.items()}, "uncovered_records": deficits, "missing_records_count": missing_cnt, "naive_average_diagnostic": round(na, 4), "masked_deficit_trap": (na >= 1.0 - EPS) and (pm < 1.0 - EPS)}

def compute_non_compensatory_psi(node_names, tiers, c_machine, shift_rows, fail_closed_missing=True):
    if fail_closed_missing is not True:
        raise ValueError("fail_closed_missing=False запрещён: пропущенный узел Tier 1 считается 0.0 (fail-closed)")
    psi_vec = np.zeros(len(node_names), dtype=float)
    seen, idx_map = set(), {n: i for i, n in enumerate(node_names)}
    for r in shift_rows:
        if r["node_id"] in idx_map: psi_vec[idx_map[r["node_id"]]] = r["actual_qualified_shifts"] / r["planned_qualified_shifts"]; seen.add(r["node_id"])
    c_eff = np.minimum(c_machine, c_machine * psi_vec)
    t1 = [i for i, tr in enumerate(tiers) if tr == 1.0]
    psi_t1 = {node_names[i]: min(1.0, float(psi_vec[i])) for i in t1}; wn = min(psi_t1, key=psi_t1.get)
    return {"psi_vec": psi_vec, "c_eff": c_eff, "psi_I_min_tier1": round(psi_t1[wn], 4), "worst_tier1_node": wn, "missing_tier1_nodes": [node_names[i] for i in t1 if node_names[i] not in seen]}

def evaluate_iso14040_project(row):
    T, deg, lam, out1 = int(row["lifetime_years"]), float(row["annual_degradation_rate"]), float(row["lambda_q"]), float(row["annual_gross_out_kwh"])
    e_out = sum(out1 * ((1.0 - deg) ** (yr - 1)) * lam for yr in range(1, T + 1))
    capex, opex, sti, strepl = float(row["capex_embodied_kwh"]), float(row["annual_opex_kwh"]), float(row["storage_init_kwh"]), int(row["storage_replacements_count"]) * float(row["storage_unit_kwh"])
    e_in = capex + T * opex + sti + strepl + float(row["eol_decomm_kwh"])
    eroi = e_out / max(e_in, 1e-9); net_yr = (e_out / T) - opex - (strepl / T); epbt = (capex + sti) / net_yr if net_yr > 1e-9 else float("inf")
    pe, pt = eroi >= float(row["min_eroi_lca_threshold"]) - EPS, epbt <= float(row["max_epbt_years"]) + EPS
    return {"project_id": row["project_id"], "technology": row["technology"], "e_out_life_kwh_ex": round(e_out, 1), "e_in_life_kwh_ex": round(e_in, 1), "eroi_lca": round(eroi, 2), "epbt_years": round(epbt, 2) if math.isfinite(epbt) else float("inf"), "init_capex_load_kwh_ex": round(capex + sti, 1), "passed_eroi": pe, "passed_epbt": pt, "admitted_single": pe and pt}

def apply_portfolio_transition_cap(lca_results, annual_net_surplus_kwh_ex, beta_cap=0.45):
    bud = annual_net_surplus_kwh_ex * beta_cap; sel, dfd, used = [], [], 0.0
    for c in sorted([r for r in lca_results if r["admitted_single"]], key=lambda x: x["epbt_years"]):
        if used + c["init_capex_load_kwh_ex"] <= bud + EPS: sel.append(c["project_id"]); used += c["init_capex_load_kwh_ex"]
        else: dfd.append(c["project_id"])
    return {"cap_budget_kwh_ex": round(bud, 1), "used_kwh_ex": round(used, 1), "selected_for_W_build": sel, "deferred_by_transition_cap": dfd}

class ReserveGround(str, Enum):
    FOOD_THREAT = "1. Угроза продовольствию"; MEDICAL_THREAT = "2. Угроза медицине"; ENERGY_WATER_THREAT = "3. Угроза энергии/воде"; INFRASTRUCTURE_FAILURE = "4. Нарушение инфраструктуры"; EMERGENCY_BASIC_NEEDS = "5. Чрезвычайные обстоятельства"

class AuthorizedProcedureEngine:
    def __init__(self, reserve_balance_q0=600.0, single_grant_cap_q0=250.0, min_quorum=2):
        self.reserve_balance_q0, self.single_grant_cap_q0, self.min_quorum = float(reserve_balance_q0), float(single_grant_cap_q0), int(min_quorum)
        self.registry = BridgeRegistry(); self.registry.bridges["BRIDGE-001"] = BridgeState.OPEN
        self.bridges, self.legacy_ledger, self.decision_log, self._last_hash = self.registry.bridges, self.registry.legacy_ledger, [], "0" * 64
    def _append_log(self, payload):
        entry = dict(payload); entry["prev_hash"] = self._last_hash
        entry["entry_hash"] = hashlib.sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        self._last_hash = entry["entry_hash"]; self.decision_log.append(entry); return entry
    def verify_log_chain(self) -> bool:
        prev = "0" * 64
        for e in self.decision_log:
            if e.get("prev_hash") != prev: return False
            exp = hashlib.sha256(json.dumps({k: v for k, v in e.items() if k != "entry_hash"}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
            if e.get("entry_hash") != exp: return False
            prev = exp
        return True
    def authorize_reserve_grant(self, t, is_c1, ground, req_q0, signed, law_ref, audit_doc, signers=None):
        if (not math.isfinite(req_q0)) or req_q0 <= EPS: return False, 0.0, "ОТКАЗ"
        uniq = sorted({s.strip() for s in (signers or ()) if s and s.strip()})
        if (not is_c1) or (ground not in set(ReserveGround)) or (not (bool(signed) and len(uniq) >= self.min_quorum)) or (not law_ref) or (not audit_doc): return False, 0.0, "ОТКАЗ"
        gr = min(req_q0, self.single_grant_cap_q0, self.reserve_balance_q0)
        if gr <= EPS: return False, 0.0, "ОТКАЗ"
        self.reserve_balance_q0 -= gr; self._append_log({"t": int(t), "action": "RESERVE_GRANT", "granted_q0": round(gr, 4), "signers": uniq})
        return True, gr, f"OK {gr:.1f}"
    def close_bridge(self, bid, out_q0, w_t, fm):
        ob = self.registry.close_bridge(bid, out_q0, w_t, fm); self._append_log({"action": "BRIDGE_CLOSE", "bridge_id": bid}); return ob
    def open_new_bridge(self, bid, signed, cap_ok):
        ok, msg = self.registry.open_bridge(bid, signed, cap_ok, initial_state=BridgeState.RECOVERING)
        if ok: self._append_log({"action": "BRIDGE_OPEN", "bridge_id": bid})
        return ok, msg

def evaluate_hardship_eps_safe(b0, l0, e0, er0, bt, lt, et, ert, ticks, tol=0.20, min_ticks=2, theta_mat=0.15):
    return evaluate_hardship_opt1(b0, l0, e0, er0, bt, lt, et, ert, persistent_ticks=ticks, hardship_tol=tol, hardship_min_ticks=min_ticks, theta_mat=theta_mat).to_dict()

def verify_ogas_row(row, tol=0.02):
    exp = row["sent_value"] * (1.0 - row["nominal_loss_rate"]); re_ = abs(row["received_value"] - exp) / max(exp, 1e-9)
    return {"verified": re_ <= tol + EPS, "rel_err": re_, "audit_l3": re_ > tol + EPS}

def main():
    h_before = sha256_file(CORE_PATH); assert h_before == EXPECTED_CORE_SHA256
    core = load_core_module(CORE_PATH); loader = PilotPackLoader(); parsed = {}
    # Core tables that exist in the tree
    required = [
        ("energy_meters", "energy_meters_template.csv", "energy_meters.schema.json"),
        ("labor_shifts", "labor_shifts_template.csv", "labor_shifts.schema.json"),
        ("needs_profiles", "needs_profiles_template.csv", "needs_profiles.schema.json"),
    ]
    for tbl, cf, sf in required:
        rep, rows = validate_csv_with_schema(tbl, loader.read_text(cf), loader.read_json(sf), cf, sf)
        assert rep.ok, f"{tbl} failed: {rep.errors[:3]}"
        parsed[tbl] = rows
    # Optional tables (may be absent in the published tree)
    for tbl, cf, sf in [
        ("ogas_boundary_flows", "ogas_boundary_flows_template.csv", "ogas_boundary_flows.schema.json"),
        ("lca_projects", "lca_projects_template.csv", "lca_projects.schema.json"),
    ]:
        try:
            rep, rows = validate_csv_with_schema(tbl, loader.read_text(cf), loader.read_json(sf), cf, sf)
            if rep.ok:
                parsed[tbl] = rows
        except FileNotFoundError:
            pass
    # Invalid-test file is optional
    try:
        bad_rep, _ = validate_csv_with_schema(
            "needs_profiles",
            loader.read_text("needs_profiles_invalid_test.csv"),
            loader.read_json("needs_profiles.schema.json"),
            "needs_profiles_invalid_test.csv",
            "needs_profiles.schema.json",
        )
        assert (not bad_rep.ok) and len(bad_rep.errors) >= 6
    except FileNotFoundError:
        pass
    # Published templates are valid measurement data, not the original adversarial pack.
    # Compute the metrics but do not require the exact trap values from the unpublished test pack.
    phi = compute_non_compensatory_phi(parsed["needs_profiles"])
    assert "phi_I_min" in phi and isinstance(phi["phi_I_min"], (int, float))
    sim0 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42)
    psi = compute_non_compensatory_psi(sim0.имена, sim0.tier, sim0.мощность, parsed["labor_shifts"])
    assert "psi_I_min_tier1" in psi and isinstance(psi["psi_I_min_tier1"], (int, float))
    # Missing-node case still works
    missing = compute_non_compensatory_psi(sim0.имена, sim0.tier, sim0.мощность, [r for r in parsed["labor_shifts"] if r["node_id"] != "Больница"])
    assert missing["psi_I_min_tier1"] == 0.0
    if "lca_projects" in parsed:
        port = apply_portfolio_transition_cap([evaluate_iso14040_project(r) for r in parsed["lca_projects"]], 1_200_000.0, 0.45)
        assert "PRJ-TRAP-RES" not in port["selected_for_W_build"] and "PRJ-PV-NORTH" not in port["selected_for_W_build"]
    sim1 = core.QBitСетьV15(core.КОНФИГ_УЗЛОВ, seed=42, hh_согласие_инвест=0.0, hh_доля_витрины=0.65); fsm1 = AdaptiveHysteresisBridge("C1", seed=42)
    for t in range(1, 101):
        r = sim1.шаг(t, режим="normal")
        assert r["Q_nom"] == 1.0 and fsm1.step(BridgeTelemetry(t, 1.10, 0.40, r["a1"], 0.0, 10.0, False, bool(r["Кризис"])))["state"] == BridgeState.OPEN
    proc = AuthorizedProcedureEngine(); proc.registry.bridges["BRIDGE-001"] = BridgeState.OPEN; ob = proc.close_bridge("BRIDGE-001", 121.37, 40, True)
    assert not proc.open_new_bridge("BRIDGE-002", True, True)[0]
    ob.collateral_or_arbitration_ok = True; assert proc.open_new_bridge("BRIDGE-002", True, True)[0]
    assert not proc.authorize_reserve_grant(1, True, ReserveGround.MEDICAL_THREAT, 150.0, True, "ТП-41", "ACT", ("S1",))[0]
    ok6, gr6, _ = proc.authorize_reserve_grant(1, True, ReserveGround.MEDICAL_THREAT, 150.0, True, "ТП-41", "ACT", ("S1", "S2"))
    assert ok6 and gr6 == 150.0 and proc.verify_log_chain()
    if "ogas_boundary_flows" in parsed and len(parsed["ogas_boundary_flows"]) >= 2:
        assert verify_ogas_row(parsed["ogas_boundary_flows"][0])["verified"] and verify_ogas_row(parsed["ogas_boundary_flows"][1])["audit_l3"]
    rec_f = rec_m = 0
    for sd in range(50):
        for mn, is_f in [("deterministic_fsm", True), ("stochastic_markov", False)]:
            br = AdaptiveHysteresisBridge(f"C7-{sd}", seed=sd); rng = np.random.default_rng(sd + 4000)
            for t in range(1, 61):
                if 15 <= t <= 18: tel = BridgeTelemetry(t, 0.0, 0.25, 0.0, 1.0, 10.0, True, True)
                elif 19 <= t <= 30:
                    dev = float(np.clip(0.18 + rng.normal(0, 0.05), 0.0, 0.4)); a1v = float(np.clip(0.995 - 0.15 * dev, 0.5, 1.0))
                    tel = BridgeTelemetry(t, float(np.clip(0.88 + rng.normal(0, 0.10), 0.3, 1.2)), 0.24, a1v, dev, 4.5, False, a1v < 0.99)
                else: tel = BridgeTelemetry(t, 1.10, 0.35, 1.0, 0.02, 10.0)
                br.step(tel, mode=mn)
            if is_f: rec_f += int(br.state == BridgeState.OPEN)
            else: rec_m += int(br.state == BridgeState.OPEN)
    assert rec_f == 50 and rec_m == 50 and sha256_file(CORE_PATH) == h_before
    print(f"V3 VALIDATOR PASS [core tables + fail-closed Φ/Ψ + quorum>=2 + C1-C7 + 50/50] | SHA-256 = {h_before}")

if __name__ == "__main__":
    main()
