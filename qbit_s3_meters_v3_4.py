"""
qbit_s3_meters_v3_4.py
Усиленный процессор энергосчётчиков слоя S-3 (v3.4 hardened, pure ASCII теги).
Разделение primary_generation / secondary_conversion, авто-Карно для heat и cooling,
обязательный метео-оракул T0, паспорт узлов, обязательная полнота и защита от блэкаута.
"""

import csv
import io
from typing import Any, Collection, Dict, Iterable, List, Mapping, Optional, Set, Tuple

import qbit_s123_pilot_validator_v3_2 as v32
import qbit_s123_pilot_validator_v3_3 as v33
from qbit_s123_pilot_validator_v3_2 import (
    EPS,
    LayerStatus,
    TableValidationReportV32,
    _ASCII_CELL_RE,
    _ASCII_CODE_RE,
    _ASCII_DATE_RE,
    _has_forbidden_chars,
    _strict_float,
    _validate_daily_period_id,
)

VALID_CARRIER_TYPES_V34: Tuple[str, ...] = (
    "electricity",
    "mechanical",
    "heat",
    "cooling",
    "chemical_fuel",
)

VALID_METER_ROLES_V34: Tuple[str, ...] = (
    "primary_generation",
    "secondary_conversion",
)

DEFAULT_NODE_CARRIER_PASSPORT_V34: Dict[str, Tuple[str, ...]] = {
    "Электростанция_1": ("electricity",),
    "Электростанция_2": ("electricity",),
    "Котельная_Теплосеть": ("heat",),
    "Тепловой_Насос_Сброс": ("heat",),
    "Холодильник_Больница": ("cooling",),
    "Морозильник_Рынок": ("cooling",),
    "Грузовой_автопарк": ("chemical_fuel", "electricity"),
    "Пекарня_Центр": ("heat", "electricity"),
}


def compute_carnot_exergy_v34(
    carrier_type: str,
    temp_c: Optional[float] = None,
    t_ambient_c: float = 25.0,
) -> Tuple[bool, float, str]:
    if carrier_type in ("electricity", "mechanical", "chemical_fuel"):
        return True, 1.0, "ok"
    ok_t, t_val = _strict_float(temp_c)
    ok_t0, t0_val = _strict_float(t_ambient_c)
    if (not ok_t) or (not ok_t0):
        return False, float("nan"), "некорректная или булева температура"
    t_k = t_val + 273.15
    t0_k = t0_val + 273.15
    if t_k <= 0.0 or t0_k <= 0.0:
        return False, float("nan"), "температура ниже абсолютного нуля"
    if carrier_type == "heat":
        if t_k <= t0_k:
            return False, float("nan"), f"нарушение 2-го закона для heat: T={t_val}°C <= T0={t0_val}°C"
        return True, 1.0 - (t0_k / t_k), "ok"
    if carrier_type == "cooling":
        if t_k >= t0_k:
            return False, float("nan"), f"нарушение 2-го закона для cooling: T={t_val}°C >= T0={t0_val}°C"
        return True, (t0_k - t_k) / t_k, "ok"
    return False, float("nan"), f"неизвестный carrier_type='{carrier_type}'"


def build_energy_meters_schema_v34() -> Dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-3 Energy Meters with Auto-Carnot Heat/Cooling & Role Separation (v3.4)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "cell_id",
            "node_id", "meter_id", "calibration_id", "meter_role", "carrier_type",
            "temp_c", "t_ambient_c", "e_gross_kwh", "e_self_kwh",
            "input_exergy_kwh", "eta_ex_measured", "unit", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^EM-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "node_id": {"type": "string", "minLength": 2},
            "meter_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "calibration_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "meter_role": {"type": "string", "enum": list(VALID_METER_ROLES_V34)},
            "carrier_type": {"type": "string", "enum": list(VALID_CARRIER_TYPES_V34)},
            "temp_c": {"type": ["number", "string"]},
            "t_ambient_c": {"type": ["number", "string"]},
            "e_gross_kwh": {"type": "number", "minimum": 0.0},
            "e_self_kwh": {"type": "number", "minimum": 0.0},
            "input_exergy_kwh": {"type": ["number", "string"]},
            "eta_ex_measured": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
            "unit": {"type": "string", "const": "kWh"},
            "record_kind": {"type": "string", "const": "measurement"},
        },
    }


def validate_energy_meters_csv_v34(
    csv_text: str,
    schema: Optional[Dict[str, Any]] = None,
    csv_file: str = "<memory>",
    schema_file: str = "energy_meters_v3_4.schema.json",
) -> Tuple[TableValidationReportV32, List[Dict[str, Any]]]:
    sch = schema if schema is not None else build_energy_meters_schema_v34()
    if not isinstance(csv_text, str):
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), ("нестроковый CSV",)), []
    clean = csv_text.lstrip("\ufeff").strip()
    if not clean:
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), ("пустой CSV",)), []
    raw_rows = list(csv.reader(io.StringIO(clean)))
    headers = [h.strip() for h in raw_rows[0]]
    if any((not h) or _has_forbidden_chars(h) for h in headers):
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), ("пустые/невидимые символы в заголовке",)), []
    if len(headers) != len(set(headers)):
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), ("дубль колонки в заголовке CSV",)), []
    if "lambda_q" in headers:
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), ("ручное поле lambda_q запрещено в v3.4",)), []
    missing = set(sch["required"]) - set(headers)
    if missing:
        return TableValidationReportV32("energy_meters_v34", schema_file, csv_file, 0, 0, (), (f"нет колонок: {sorted(missing)}",)), []

    errors: List[str] = []
    valid_rows: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    seen_keys: Dict[Tuple[str, ...], int] = {}
    dup_keys: List[str] = []
    total = 0

    for rn, cols in enumerate(raw_rows[1:], start=2):
        if not any(c.strip() for c in cols):
            continue
        total += 1
        if len(cols) != len(headers):
            errors.append(f"стр.{rn}: неверное число колонок")
            continue
        obj, ce = v33._cast_csv_row_v33(dict(zip(headers, cols)), sch)
        re_ = ce + v32._validate_obj_strict_v32(obj, sch)
        rid = str(obj.get("source_record_id", ""))
        if rid in seen_ids:
            re_.append(f"дубль source_record_id='{rid}'")
        seen_ids.add(rid)

        if not ce:
            ok_p, p_msg = _validate_daily_period_id(obj.get("period_id"), obj.get("timestamp_utc"))
            if not ok_p:
                re_.append(p_msg)
            eg, es = float(obj["e_gross_kwh"]), float(obj["e_self_kwh"])
            role = str(obj["meter_role"])
            ct = str(obj["carrier_type"])
            inp_ex = obj["input_exergy_kwh"]

            if es > eg:
                re_.append("1-й закон: e_self_kwh > e_gross_kwh")
            elif eg > 0.0 and es <= 0.0:
                re_.append("2-й закон: e_self_kwh == 0 при e_gross_kwh > 0")

            if role == "primary_generation":
                if ct == "cooling":
                    re_.append("холод (cooling) не может быть primary_generation — только secondary_conversion")
                if inp_ex != "NA":
                    re_.append("для primary_generation поле input_exergy_kwh должно быть 'NA'")
            elif role == "secondary_conversion":
                if isinstance(inp_ex, bool) or not isinstance(inp_ex, (int, float)) or inp_ex < 0.0:
                    re_.append("для secondary_conversion требуется числовое input_exergy_kwh >= 0")

            tc, ta = obj["temp_c"], obj["t_ambient_c"]
            if ct in ("heat", "cooling"):
                if isinstance(tc, bool) or not isinstance(tc, (int, float)) or isinstance(ta, bool) or not isinstance(ta, (int, float)):
                    re_.append(f"для '{ct}' требуются числовые temp_c и t_ambient_c")
                else:
                    if ta < -60.0 or ta > 60.0:
                        re_.append(f"t_ambient_c={ta}°C вне земных границ [-60..+60] °C")
                    if ct == "heat" and tc > 1500.0:
                        re_.append(f"temp_c={tc}°C выше 1500°C")
                    if ct == "cooling" and tc < -270.0:
                        re_.append(f"temp_c={tc}°C ниже -270°C")
                    if eg == 0.0 and tc == ta:
                        pass
                    else:
                        ok_c, _, c_msg = compute_carnot_exergy_v34(ct, tc, ta)
                        if not ok_c:
                            re_.append(c_msg)
            else:
                if tc != "NA" or ta != "NA":
                    re_.append(f"для '{ct}' поля temp_c/t_ambient_c должны быть 'NA'")

            lk = (str(obj["cell_id"]), str(obj["node_id"]), str(obj["meter_id"]), str(obj["timestamp_utc"]))
            if lk in seen_keys:
                ks = "|".join(lk)
                dup_keys.append(ks)
                re_.append(f"дубль логического ключа ({ks})")
            else:
                seen_keys[lk] = rn

        if re_:
            errors.extend([f"стр.{rn}: {e}" for e in re_])
        else:
            valid_rows.append(obj)

    if total == 0:
        errors.append("пустой CSV без строк")
    rep = TableValidationReportV32("energy_meters_v34", schema_file, csv_file, total, len(valid_rows), tuple(dup_keys), tuple(errors))
    return rep, ([] if not rep.ok else valid_rows)


def evaluate_energy_meters_v34(
    meter_rows: Iterable[Dict[str, Any]],
    *,
    expected_periods: Optional[Iterable[str]],
    node_carrier_passport: Optional[Mapping[str, Collection[str]]],
    expected_ambient_c_by_period: Optional[Mapping[str, float]] = None,
    required_meter_nodes: Optional[Collection[str]] = None,
    require_all_passport_nodes: bool = True,
    ambient_tol_c: float = 5.0,
) -> Dict[str, Any]:
    def _empty(status: str, reasons: List[str], missing_p: List[str] = None, missing_n: List[str] = None, blackout: bool = False) -> Dict[str, Any]:
        return {
            "layer": "S-3 (meters)", "status": status, "passed": False,
            "blackout_detected": blackout,
            "total_primary_gross_kwh": 0.0, "total_primary_gross_ex_kwh": 0.0,
            "total_primary_self_kwh": 0.0, "total_primary_net_kwh": 0.0,
            "total_primary_net_ex_kwh": 0.0, "total_primary_useful_ex_kwh": 0.0,
            "total_secondary_service_ex_kwh": 0.0, "total_secondary_input_ex_kwh": 0.0,
            "total_e_gross_kwh": 0.0, "total_e_self_kwh": 0.0, "total_e_net_kwh": 0.0,
            "total_e_net_ex_kwh": 0.0, "total_e_useful_ex_kwh": 0.0, "weighted_lambda_q": 0.0,
            "missing_periods": missing_p or [], "missing_nodes": missing_n or [],
            "rows_enriched": [], "invalid_reasons": reasons,
        }

    ok_atol, atol_v = _strict_float(ambient_tol_c)
    if (not ok_atol) or atol_v < 0.0 or atol_v > 25.0:
        return _empty(LayerStatus.INVALID.value, [f"некорректный ambient_tol_c={ambient_tol_c!r} (допустимо [0..25]°C, не bool/NaN)"])
    ambient_tol_c = atol_v
    if expected_periods is None:
        return _empty(LayerStatus.INVALID.value, ["отсутствует обязательный expected_periods"])
    exp_list = [str(p) for p in expected_periods]
    if not exp_list or any(not _ASCII_DATE_RE.fullmatch(p) for p in exp_list):
        return _empty(LayerStatus.INVALID.value, ["expected_periods пуст или содержит не-ASCII даты"])
    exp_set = set(exp_list)

    if not isinstance(node_carrier_passport, Mapping) or len(node_carrier_passport) == 0:
        return _empty(LayerStatus.INVALID.value, ["отсутствует обязательный паспорт node_carrier_passport"])

    if required_meter_nodes is not None:
        req_nodes = set(str(n) for n in required_meter_nodes)
    elif require_all_passport_nodes:
        req_nodes = set(str(n) for n in node_carrier_passport.keys())
    else:
        req_nodes = set()

    rows = list(meter_rows)
    if not rows:
        return _empty(LayerStatus.INCOMPLETE.value, ["нет записей энергосчётчиков"], sorted(exp_set), sorted(req_nodes))

    invalid_reasons: List[str] = []
    missing_weather_periods: Set[str] = set()
    seen_nodes_by_period: Dict[str, Set[str]] = {p: set() for p in exp_set}
    seen_keys: Set[Tuple[str, ...]] = set()
    enriched: List[Dict[str, Any]] = []

    prim_g = prim_gx = prim_s = prim_n = prim_nx = prim_ux = 0.0
    sec_out_ex = sec_in_ex = 0.0
    prim_net_ex_by_period: Dict[str, float] = {p: 0.0 for p in exp_set}

    for idx, r in enumerate(rows):
        if "lambda_q" in r:
            invalid_reasons.append(f"стр.{idx}: ручное поле 'lambda_q' запрещено в v3.4")
            continue
        cid = r.get("cell_id", "")
        nid = r.get("node_id", "")
        mid = r.get("meter_id", "")
        cal = r.get("calibration_id", "")
        pid = r.get("period_id", "")
        ts = r.get("timestamp_utc", "")
        ct = r.get("carrier_type", "")
        role = r.get("meter_role", "")

        if not isinstance(cid, str) or not _ASCII_CELL_RE.fullmatch(cid):
            invalid_reasons.append(f"стр.{idx}: некорректный ASCII cell_id")
            continue
        if not isinstance(nid, str) or not nid.strip() or _has_forbidden_chars(nid):
            invalid_reasons.append(f"стр.{idx}: некорректный node_id")
            continue
        if nid not in node_carrier_passport:
            invalid_reasons.append(f"стр.{idx}: узел '{nid}' отсутствует в паспорте")
            continue
        if role not in VALID_METER_ROLES_V34:
            invalid_reasons.append(f"стр.{idx}: отсутствует или некорректный meter_role='{role}'")
            continue
        if ct not in VALID_CARRIER_TYPES_V34 or ct not in node_carrier_passport[nid]:
            invalid_reasons.append(f"стр.{idx}: недопустимый carrier_type='{ct}' для узла '{nid}'")
            continue
        if role == "primary_generation" and ct == "cooling":
            invalid_reasons.append(f"стр.{idx}: cooling не может быть primary_generation")
            continue
        if not isinstance(mid, str) or not _ASCII_CODE_RE.fullmatch(mid) or not isinstance(cal, str) or not _ASCII_CODE_RE.fullmatch(cal):
            invalid_reasons.append(f"стр.{idx}: некорректные ASCII meter_id/calibration_id")
            continue
        ok_p, p_msg = _validate_daily_period_id(pid, ts)
        if not ok_p:
            invalid_reasons.append(f"стр.{idx}: {p_msg}")
            continue
        if pid not in exp_set:
            invalid_reasons.append(f"стр.{idx}: период '{pid}' вне expected_periods")
            continue

        ok_g, eg = _strict_float(r.get("e_gross_kwh"))
        ok_s, es = _strict_float(r.get("e_self_kwh"))
        ok_e, eta = _strict_float(r.get("eta_ex_measured"))
        if (not ok_g) or (not ok_s) or (not ok_e):
            invalid_reasons.append(f"стр.{idx}: нечисловые или булевы показания")
            continue
        if eg < 0.0 or es < 0.0 or eta <= 0.0 or eta > 1.0:
            invalid_reasons.append(f"стр.{idx}: нарушение физических границ")
            continue
        if es > eg:
            invalid_reasons.append(f"стр.{idx}: 1-й закон нарушен (e_self > e_gross)")
            continue
        if eg > 0.0 and es <= 0.0:
            invalid_reasons.append(f"стр.{idx}: 2-й закон нарушен (e_self == 0 при e_gross > 0)")
            continue

        lk = (cid, nid, mid, ts)
        if lk in seen_keys:
            invalid_reasons.append(f"стр.{idx}: дубль счётчика {lk}")
            continue
        seen_keys.add(lk)

        if ct in ("heat", "cooling"):
            ok_tc, tc = _strict_float(r.get("temp_c"))
            ok_ta, ta = _strict_float(r.get("t_ambient_c"))
            if (not ok_tc) or (not ok_ta):
                invalid_reasons.append(f"стр.{idx}: для '{ct}' требуются числовые temp_c и t_ambient_c")
                continue
            if ta < -60.0 or ta > 60.0 or (ct == "heat" and tc > 1500.0) or (ct == "cooling" and tc < -270.0):
                invalid_reasons.append(f"стр.{idx}: температура вне земных пределов")
                continue
            if not isinstance(expected_ambient_c_by_period, Mapping) or pid not in expected_ambient_c_by_period:
                missing_weather_periods.add(pid)
                continue
            ok_ea, ea = _strict_float(expected_ambient_c_by_period[pid])
            if not ok_ea:
                invalid_reasons.append(f"некорректный метео-оракул на '{pid}'")
                continue
            if abs(ta - ea) > ambient_tol_c + EPS:
                invalid_reasons.append(f"стр.{idx}: подмена T0={ta}°C != метео-оракулу {ea}°C")
                continue
            if eg == 0.0 and tc == ta:
                lam = 0.0
            else:
                ok_c, lam, c_msg = compute_carnot_exergy_v34(ct, tc, ta)
                if not ok_c:
                    invalid_reasons.append(f"стр.{idx}: {c_msg}")
                    continue
        else:
            if r.get("temp_c", "NA") not in ("NA", "", None) or r.get("t_ambient_c", "NA") not in ("NA", "", None):
                invalid_reasons.append(f"стр.{idx}: для '{ct}' temp_c/t_ambient_c должны быть 'NA'")
                continue
            lam = 1.0

        e_net = eg - es
        e_net_ex = lam * e_net
        e_useful_ex = eta * e_net_ex

        if role == "secondary_conversion":
            ok_in, inp_ex = _strict_float(r.get("input_exergy_kwh"))
            if (not ok_in) or inp_ex < 0.0:
                invalid_reasons.append(f"стр.{idx}: для secondary_conversion требуется input_exergy_kwh >= 0")
                continue
            if e_net_ex > inp_ex + 1e-6:
                invalid_reasons.append(
                    f"стр.{idx}: нарушение 2-го закона на '{nid}': выход эксергии ({e_net_ex:.2f}) > входной эксергии ({inp_ex:.2f})"
                )
                continue
            sec_out_ex += e_net_ex
            sec_in_ex += inp_ex
        else:
            if r.get("input_exergy_kwh", "NA") not in ("NA", "", None):
                invalid_reasons.append(f"стр.{idx}: для primary_generation поле input_exergy_kwh должно быть 'NA'")
                continue
            prim_g += eg
            prim_gx += lam * eg
            prim_s += es
            prim_n += e_net
            prim_nx += e_net_ex
            prim_ux += e_useful_ex
            prim_net_ex_by_period[pid] += e_net_ex

        seen_nodes_by_period[pid].add(nid)
        enriched.append({
            "source_record_id": str(r.get("source_record_id", f"EM-{idx}")),
            "period_id": pid, "cell_id": cid, "node_id": nid, "meter_id": mid,
            "meter_role": role, "carrier_type": ct, "lambda_q_computed": round(lam, 6),
            "e_gross_kwh": round(eg, 4), "e_self_kwh": round(es, 4),
            "e_net_kwh": round(e_net, 4), "e_net_ex_kwh": round(e_net_ex, 4),
            "e_useful_ex_kwh": round(e_useful_ex, 4),
        })

    if invalid_reasons:
        return _empty(LayerStatus.INVALID.value, invalid_reasons)

    missing_p_list: List[str] = sorted(missing_weather_periods)
    missing_n_list: List[str] = []
    for p in sorted(exp_set):
        if not seen_nodes_by_period[p]:
            if p not in missing_p_list:
                missing_p_list.append(p)
        for rn in sorted(req_nodes):
            if rn not in seen_nodes_by_period[p]:
                missing_n_list.append(f"{rn}@{p}")

    if missing_p_list or missing_n_list:
        reasons = []
        if missing_weather_periods:
            reasons.append(f"нет метео-оракула T0 для {sorted(missing_weather_periods)}")
        if missing_n_list:
            reasons.append(f"пропущены обязательные счётчики: {missing_n_list[:5]}")
        return _empty(LayerStatus.INCOMPLETE.value, reasons, missing_p_list, missing_n_list)

    blackout_days = [p for p, val in sorted(prim_net_ex_by_period.items()) if val <= EPS]
    w_lam = (prim_nx / prim_n) if prim_n > EPS else 0.0
    if blackout_days:
        return {
            "layer": "S-3 (meters)", "status": LayerStatus.DEFICIT.value, "passed": False,
            "blackout_detected": True,
            "total_primary_gross_kwh": round(prim_g, 4), "total_primary_gross_ex_kwh": round(prim_gx, 4),
            "total_primary_self_kwh": round(prim_s, 4), "total_primary_net_kwh": round(prim_n, 4),
            "total_primary_net_ex_kwh": round(prim_nx, 4), "total_primary_useful_ex_kwh": round(prim_ux, 4),
            "total_secondary_service_ex_kwh": round(sec_out_ex, 4), "total_secondary_input_ex_kwh": round(sec_in_ex, 4),
            "total_e_gross_kwh": round(prim_g, 4), "total_e_self_kwh": round(prim_s, 4),
            "total_e_net_kwh": round(prim_n, 4), "total_e_net_ex_kwh": round(prim_nx, 4),
            "total_e_useful_ex_kwh": round(prim_ux, 4), "weighted_lambda_q": round(w_lam, 6),
            "missing_periods": [], "missing_nodes": [], "rows_enriched": enriched,
            "invalid_reasons": [f"блэкаут первичной генерации (0 кВт·ч_ex) в дни: {blackout_days}"],
        }

    return {
        "layer": "S-3 (meters)", "status": LayerStatus.PASS.value, "passed": True,
        "blackout_detected": False,
        "total_primary_gross_kwh": round(prim_g, 4), "total_primary_gross_ex_kwh": round(prim_gx, 4),
        "total_primary_self_kwh": round(prim_s, 4), "total_primary_net_kwh": round(prim_n, 4),
        "total_primary_net_ex_kwh": round(prim_nx, 4), "total_primary_useful_ex_kwh": round(prim_ux, 4),
        "total_secondary_service_ex_kwh": round(sec_out_ex, 4), "total_secondary_input_ex_kwh": round(sec_in_ex, 4),
        "total_e_gross_kwh": round(prim_g, 4), "total_e_self_kwh": round(prim_s, 4),
        "total_e_net_kwh": round(prim_n, 4), "total_e_net_ex_kwh": round(prim_nx, 4),
        "total_e_useful_ex_kwh": round(prim_ux, 4), "weighted_lambda_q": round(w_lam, 6),
        "missing_periods": [], "missing_nodes": [], "rows_enriched": enriched, "invalid_reasons": [],
    }


def make_clean_v34_energy_meters_csv() -> str:
    return "\n".join([
        "source_record_id,period_id,timestamp_utc,cell_id,node_id,meter_id,calibration_id,meter_role,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,input_exergy_kwh,eta_ex_measured,unit,record_kind",
        "EM-2026-0001,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Электростанция_1,MTR-E01,CAL-2026-E01,primary_generation,electricity,NA,NA,1000.0,100.0,NA,0.88,kWh,measurement",
        "EM-2026-0002,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Котельная_Теплосеть,MTR-H01,CAL-2026-H01,primary_generation,heat,90.0,25.0,1000.0,50.0,NA,0.85,kWh,measurement",
        "EM-2026-0003,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Тепловой_Насос_Сброс,MTR-H02,CAL-2026-H02,secondary_conversion,heat,40.0,25.0,1000.0,100.0,150.0,0.80,kWh,measurement",
        "EM-2026-0004,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Холодильник_Больница,MTR-C01,CAL-2026-C01,secondary_conversion,cooling,4.0,25.0,500.0,50.0,120.0,0.75,kWh,measurement",
    ]) + "\n"
