"""
qbit_s12_layer_v3_4.py
Усиленные слои S-1 и S-2 (v3.4, pure ASCII layer tags "S-1"/"S-2") поверх неизменяемого ядра QBit v1.5.
"""

from datetime import datetime
import csv
import io
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import numpy as np

import qbit_s123_pilot_validator_v3_2 as v32
import qbit_s123_pilot_validator_v3_3 as v33
from qbit_s123_pilot_validator_v3_2 import (
    CANONICAL_UNIT_BY_CATEGORY_V32,
    CORE_MANDATORY_CATEGORIES_V32,
    CORE_PATH,
    EPS,
    EVENT_MEDICAL_CATEGORIES,
    EXPECTED_CORE_SHA256,
    IRREDUCIBLE_LIFE_CATEGORIES,
    LayerStatus,
    TableValidationReportV32,
    VALID_NEED_STATUSES,
    _ASCII_CELL_RE,
    _ASCII_CODE_RE,
    _ASCII_DATE_RE,
    _ASCII_PARTICIPANT_RE,
    _has_forbidden_chars,
    _strict_float,
    _validate_daily_period_id,
    _validate_utc_iso,
    verify_immutable_core_lock,
    load_core_module,
)
from qbit_s123_pilot_validator_v3_3 import (
    DAILY_ONLY_CATEGORIES_V33,
    WEEKLY_ALLOWED_CATEGORIES_V33,
    _ASCII_WEEK_RE,
    _date_to_iso_week_id,
    _parse_strict_sign_bool,
    _validate_period_for_category_v33,
    build_needs_profiles_schema_v33,
)

_ASCII_SIGNER_RE = re.compile(r"^[A-Z0-9_-]{3,24}$", re.ASCII)


def build_needs_profiles_schema_v34() -> Dict[str, Any]:
    sch = build_needs_profiles_schema_v33()
    sch["title"] = "QBit S-1 Non-Compensatory Basic Needs Profile Record (v3.4)"
    return sch


def build_labor_shifts_schema_v34() -> Dict[str, Any]:
    sch = v32.build_labor_shifts_schema_v32()
    sch["title"] = "QBit S-2 Qualified Labor Shifts Record (v3.4)"
    return sch


def build_transfer_events_schema_v34() -> Dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-1 Inter-Cell Participant Transfer Event (v3.4, distinct signers)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "effective_period_id", "timestamp_utc",
            "participant_pseudonym", "from_cell_id", "to_cell_id",
            "signed_by_from_cell", "from_signer_id",
            "signed_by_to_cell", "to_signer_id", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^TR-[A-Z0-9_-]{3,24}$"},
            "effective_period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "participant_pseudonym": {"type": "string", "pattern": r"^P-[0-9]{3,5}$"},
            "from_cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "to_cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "signed_by_from_cell": {"type": "string", "enum": ["true", "false"]},
            "from_signer_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,24}$"},
            "signed_by_to_cell": {"type": "string", "enum": ["true", "false"]},
            "to_signer_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,24}$"},
            "record_kind": {"type": "string", "const": "transfer_event"},
        },
    }


def validate_s1_s2_csv_v34(
    table_name: str,
    csv_text: str,
    schema: Dict[str, Any],
    csv_file: str = "<memory>",
    schema_file: str = "<schema>",
    canonical_units: Optional[Dict[str, str]] = None,
) -> Tuple[TableValidationReportV32, List[Dict[str, Any]]]:
    if table_name == "labor_shifts_v34":
        return v32.validate_csv_strict_v32("labor_shifts", csv_text, schema, csv_file, schema_file, canonical_units)
    if table_name == "pls_applications_v34":
        rep_p, p_rows = v32.validate_csv_strict_v32("pls_applications", csv_text, schema, csv_file, schema_file, canonical_units)
        if not rep_p.ok:
            return rep_p, []
        extra_errs: List[str] = []
        for idx_p, pr in enumerate(p_rows, start=2):
            ok_dp, msg_dp = _validate_daily_period_id(pr.get("period_id"), pr.get("timestamp_utc"))
            if not ok_dp:
                extra_errs.append(f"стр.{idx_p}: {msg_dp}")
            app_id = str(pr.get("applicant_id", ""))
            g_raw = str(pr.get("peer_guarantor_ids", "NONE")).strip()
            if g_raw and g_raw != "NONE":
                g_ids = [g.strip() for g in g_raw.split("|") if g.strip()]
                if app_id in g_ids:
                    extra_errs.append(f"стр.{idx_p}: самопоручительство запрещено ({app_id})")
                if len(g_ids) != len(set(g_ids)):
                    extra_errs.append(f"стр.{idx_p}: дубль поручителя в peer_guarantor_ids")
                for gid in g_ids:
                    if not _ASCII_SIGNER_RE.fullmatch(gid):
                        extra_errs.append(f"стр.{idx_p}: некорректный ASCII поручитель '{gid}'")
        if extra_errs:
            return TableValidationReportV32(
                table_name=table_name, schema_file=schema_file, csv_file=csv_file,
                total_rows=rep_p.total_rows, valid_rows=0,
                duplicate_logical_keys=rep_p.duplicate_logical_keys,
                errors=rep_p.errors + tuple(extra_errs),
            ), []
        return rep_p, p_rows
    if table_name not in ("needs_profiles_v34", "transfer_events_v34"):
        raise ValueError(f"Неизвестная таблица S-1/S-2: '{table_name}'")

    if not isinstance(csv_text, str):
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("нестроковый CSV",)), []
    text_clean = csv_text.lstrip("\ufeff").strip()
    if not text_clean:
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("пустой CSV (FAIL-CLOSED)",)), []

    raw_rows = list(csv.reader(io.StringIO(text_clean)))
    if not raw_rows:
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("нет заголовка CSV",)), []

    headers = [h.strip() for h in raw_rows[0]]
    if any((not h) or _has_forbidden_chars(h) for h in headers):
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("пустые/невидимые символы в заголовке CSV",)), []
    if len(headers) != len(set(headers)):
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("дублирующиеся колонки в заголовке CSV (FAIL-CLOSED)",)), []

    missing_cols = set(schema.get("required", [])) - set(headers)
    if missing_cols:
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), (f"отсутствуют колонки: {sorted(missing_cols)}",)), []

    unit_map = canonical_units if canonical_units is not None else CANONICAL_UNIT_BY_CATEGORY_V32
    errors: List[str] = []
    valid_rows: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    seen_logical: Dict[Tuple[str, ...], int] = {}
    seen_weekly_global: Dict[Tuple[str, str, str], int] = {}
    dup_keys: List[str] = []
    total = 0

    for rn, cols in enumerate(raw_rows[1:], start=2):
        if not any(c.strip() for c in cols):
            continue
        total += 1
        if len(cols) != len(headers):
            errors.append(f"стр.{rn}: число колонок ({len(cols)}) != заголовку ({len(headers)})")
            continue
        obj, ce = v33._cast_csv_row_v33(dict(zip(headers, cols)), schema)
        row_errs = ce + v32._validate_obj_strict_v32(obj, schema)

        rid = str(obj.get("source_record_id", ""))
        if rid in seen_ids:
            row_errs.append(f"дубль source_record_id='{rid}'")
        seen_ids.add(rid)

        if table_name == "needs_profiles_v34" and not ce:
            cat = str(obj.get("category", ""))
            unit = str(obj.get("unit", ""))
            pid = str(obj.get("period_id", ""))
            u = str(obj.get("participant_pseudonym", ""))
            cid = str(obj.get("cell_id", ""))
            ok_p, gran, p_msg = _validate_period_for_category_v33(pid, obj.get("timestamp_utc"), cat)
            if not ok_p:
                row_errs.append(p_msg)
            if cat == "medical":
                row_errs.append("грубая категория 'medical' запрещена")
            elif cat in unit_map and unit != unit_map[cat]:
                row_errs.append(f"единица '{unit}' != канонической '{unit_map[cat]}'")
            nq, dq = float(obj["need_qty"]), float(obj["delivered_qty"])
            ns = str(obj.get("need_status", ""))
            if cat in IRREDUCIBLE_LIFE_CATEGORIES:
                if nq <= 0.0 or ns != "need_present":
                    row_errs.append(f"биологическая категория '{cat}' требует need_qty > 0 и need_status='need_present'")
            elif cat in EVENT_MEDICAL_CATEGORIES:
                if ns == "no_need_confirmed":
                    if nq != 0.0 or dq != 0.0:
                        row_errs.append(f"при no_need_confirmed в '{cat}' требуется 0/0")
                elif ns == "need_present" and nq <= 0.0:
                    row_errs.append(f"при need_present в '{cat}' требуется need_qty > 0")

            if gran == "weekly":
                wg = (pid, u, cat)
                if wg in seen_weekly_global:
                    ks = f"WEEKLY|{pid}|{u}|{cat}"
                    dup_keys.append(ks)
                    row_errs.append(f"кросс-ячеечный дубль недельной записи ({ks}) — ранее в стр.{seen_weekly_global[wg]}")
                else:
                    seen_weekly_global[wg] = rn
            else:
                lkey = (cid, pid, u, cat)
                if lkey in seen_logical:
                    ks = "|".join(lkey)
                    dup_keys.append(ks)
                    row_errs.append(f"дубль логического ключа ({ks}) — ранее в стр.{seen_logical[lkey]}")
                else:
                    seen_logical[lkey] = rn

        elif table_name == "transfer_events_v34" and not ce:
            ep = str(obj.get("effective_period_id", ""))
            ts = str(obj.get("timestamp_utc", ""))
            ok_ts, _ = _validate_utc_iso(ts)
            if not ok_ts:
                row_errs.append(f"некорректный timestamp_utc='{ts}'")
            if not _ASCII_DATE_RE.fullmatch(ep):
                row_errs.append(f"некорректный effective_period_id='{ep}'")
            else:
                try:
                    datetime.strptime(ep, "%Y-%m-%d")
                except ValueError:
                    row_errs.append(f"невозможная дата effective_period_id='{ep}'")
            if ok_ts and _ASCII_DATE_RE.fullmatch(ep) and ts[:10] > ep:
                row_errs.append(f"переезд задним числом запрещён: timestamp_utc='{ts}' > effective_period_id='{ep}'")
            if obj["from_cell_id"] == obj["to_cell_id"]:
                row_errs.append("самопереезд запрещён: from_cell_id == to_cell_id")
            if obj["signed_by_from_cell"] != "true" or obj["signed_by_to_cell"] != "true":
                row_errs.append("требуются обе подписи: signed_by_from_cell=true И signed_by_to_cell=true")
            fs = str(obj.get("from_signer_id", ""))
            tsg = str(obj.get("to_signer_id", ""))
            if (not _ASCII_SIGNER_RE.fullmatch(fs)) or (not _ASCII_SIGNER_RE.fullmatch(tsg)):
                row_errs.append("некорректные ASCII идентификаторы подписантов переезда")
            elif fs == tsg:
                row_errs.append(f"нарушение разделения ролей Вектора 8 № 6: один подписант '{fs}' с обеих сторон переезда")
            lkey = (str(obj["participant_pseudonym"]), ep)
            if lkey in seen_logical:
                ks = "|".join(lkey)
                dup_keys.append(ks)
                row_errs.append(f"дубль переезда ({ks}) — ранее в стр.{seen_logical[lkey]}")
            else:
                seen_logical[lkey] = rn

        if row_errs:
            errors.extend([f"стр.{rn}: {e}" for e in row_errs])
        else:
            valid_rows.append(obj)

    if total == 0:
        errors.append("CSV содержит только заголовок без строк")

    rep = TableValidationReportV32(
        table_name=table_name, schema_file=schema_file, csv_file=csv_file,
        total_rows=total, valid_rows=len(valid_rows),
        duplicate_logical_keys=tuple(dup_keys), errors=tuple(errors),
    )
    return rep, ([] if not rep.ok else valid_rows)


def _validate_transfer_signers_distinct(transfer_events: Optional[Iterable[Dict[str, Any]]]) -> Tuple[bool, List[Dict[str, Any]], List[str]]:
    if transfer_events is None:
        return True, [], []
    mat = list(transfer_events)
    errs: List[str] = []
    for idx, ev in enumerate(mat):
        fs = ev.get("from_signer_id")
        tsg = ev.get("to_signer_id")
        if (not isinstance(fs, str)) or (not isinstance(tsg, str)):
            errs.append(f"transfer #{idx}: отсутствуют обязательные from_signer_id / to_signer_id (v3.4)")
            continue
        if (not _ASCII_SIGNER_RE.fullmatch(fs)) or (not _ASCII_SIGNER_RE.fullmatch(tsg)):
            errs.append(f"transfer #{idx}: некорректные ASCII идентификаторы подписантов")
            continue
        if fs == tsg:
            errs.append(f"transfer #{idx}: один и тот же подписант '{fs}' с обеих сторон переезда")
    return (len(errs) == 0), mat, errs


def compute_non_compensatory_phi_s1_v34(
    needs_rows: Iterable[Dict[str, Any]],
    expected_participants_by_cell: Optional[Mapping[str, Iterable[str]]],
    expected_periods: Optional[Iterable[str]],
    transfer_events: Optional[Iterable[Dict[str, Any]]] = None,
    required_categories: Sequence[str] = CORE_MANDATORY_CATEGORIES_V32,
    canonical_units: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    invalid_reasons: List[str] = []
    if expected_periods is None:
        invalid_reasons.append("отсутствует обязательный параметр expected_periods")
        exp_days: List[str] = []
    else:
        exp_raw = [str(p) for p in expected_periods]
        if not exp_raw or any(not _ASCII_DATE_RE.fullmatch(d) for d in exp_raw):
            invalid_reasons.append("expected_periods пуст или содержит не-ASCII даты (нужны YYYY-MM-DD)")
            exp_days = []
        else:
            exp_days = sorted(set(exp_raw))

    ok_tr_s, tr_mat, tr_s_errs = _validate_transfer_signers_distinct(transfer_events)
    if not ok_tr_s:
        invalid_reasons.extend(tr_s_errs)

    if invalid_reasons:
        return {
            "layer": "S-1", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_contract", "duplicate_keys": [], "cross_cell_conflicts": [],
            "cross_granularity_conflicts": [], "missing_participants": [], "missing_periods": [],
            "missing_category_records": [], "uncovered_records": [], "phi_by_category_min": {},
            "naive_average_diagnostic": 0.0, "masked_deficit_trap": False,
            "transfers_applied": 0, "invalid_reasons": invalid_reasons,
        }

    out = dict(v33.compute_non_compensatory_phi_v33(
        needs_rows=needs_rows,
        expected_participants_by_cell=expected_participants_by_cell,
        expected_periods=exp_days,
        transfer_events=tr_mat if transfer_events is not None else None,
        required_categories=required_categories,
        canonical_units=canonical_units,
    ))
    out["layer"] = "S-1"
    return out


def compute_non_compensatory_psi_s2_v34(
    node_names: Sequence[str],
    tiers: Sequence[float],
    c_machine: np.ndarray,
    shift_rows: Sequence[Dict[str, Any]],
    expected_periods: Optional[Iterable[str]],
    tier15_survival_floor: float = 0.45,
    tier15_full_pass_floor: float = 0.99,
    overload_threshold: float = 1.15,
) -> Dict[str, Any]:
    n = len(node_names)
    if expected_periods is None:
        return {
            "layer": "S-2", "status": LayerStatus.INVALID.value, "passed": False,
            "psi_I_min_tier1": 0.0, "psi_I_min_tier15": 0.0, "tier15_survival_ok": False,
            "worst_node": "INVALID", "missing_tier1_nodes": [], "missing_tier15_nodes": [],
            "missing_periods": [], "duplicate_keys": [], "overload_warning": False,
            "overloaded_nodes": [], "psi_vec_raw": np.zeros(n), "psi_vec_peak": np.zeros(n),
            "c_eff": np.zeros(n),
            "invalid_reasons": ["отсутствует обязательный expected_periods для S-2 labor_shifts"],
        }
    exp_raw = [str(p) for p in expected_periods]
    if not exp_raw or any(not _ASCII_DATE_RE.fullmatch(d) for d in exp_raw):
        return {
            "layer": "S-2", "status": LayerStatus.INVALID.value, "passed": False,
            "psi_I_min_tier1": 0.0, "psi_I_min_tier15": 0.0, "tier15_survival_ok": False,
            "worst_node": "INVALID", "missing_tier1_nodes": [], "missing_tier15_nodes": [],
            "missing_periods": [], "duplicate_keys": [], "overload_warning": False,
            "overloaded_nodes": [], "psi_vec_raw": np.zeros(n), "psi_vec_peak": np.zeros(n),
            "c_eff": np.zeros(n),
            "invalid_reasons": ["expected_periods пуст или содержит не-ASCII даты (нужны YYYY-MM-DD)"],
        }
    out = dict(v32.compute_non_compensatory_psi_v32(
        node_names=node_names,
        tiers=tiers,
        c_machine=c_machine,
        shift_rows=shift_rows,
        expected_periods=sorted(set(exp_raw)),
        tier15_survival_floor=tier15_survival_floor,
        tier15_full_pass_floor=tier15_full_pass_floor,
        overload_threshold=overload_threshold,
    ))
    out["layer"] = "S-2"
    return out


def evaluate_s1_s2_combined_v34(
    s1_res: Mapping[str, Any],
    s2_res: Mapping[str, Any],
) -> Dict[str, Any]:
    valid_st = {x.value for x in LayerStatus}
    resolved: Dict[str, str] = {}
    inconsistencies: List[str] = []

    for exp_tag, payload in (("S-1", s1_res), ("S-2", s2_res)):
        if not isinstance(payload, Mapping):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: не словарь")
            continue
        if payload.get("layer") != exp_tag:
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"подмена слоя: ожидался '{exp_tag}', получен '{payload.get('layer')}'")
            continue
        st = payload.get("status")
        pf = payload.get("passed")
        if st not in valid_st or not isinstance(pf, bool) or ((st == LayerStatus.PASS.value) != pf):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: противоречие status='{st}' и passed={pf}")
            continue
        resolved[exp_tag] = st

    vals = list(resolved.values())
    if LayerStatus.INVALID.value in vals:
        overall = LayerStatus.INVALID.value
    elif LayerStatus.INCOMPLETE.value in vals:
        overall = LayerStatus.INCOMPLETE.value
    elif LayerStatus.DEFICIT.value in vals:
        overall = LayerStatus.DEFICIT.value
    else:
        overall = LayerStatus.PASS.value

    both_pass = (overall == LayerStatus.PASS.value)
    return {
        "overall_status": overall,
        "overall_passed": both_pass,
        "contour1_access": True,
        "hh_b1_debt": 0.0,
        "contour2_expansion_allowed": both_pass,
        "layers": resolved,
        "inconsistencies": inconsistencies,
    }


def make_clean_v34_transfers_csv() -> str:
    return "\n".join([
        "source_record_id,effective_period_id,timestamp_utc,participant_pseudonym,from_cell_id,to_cell_id,signed_by_from_cell,from_signer_id,signed_by_to_cell,to_signer_id,record_kind",
        "TR-2026-0001,2026-12-19,2026-12-18T18:00:00Z,P-001,CELL-FL-01,CELL-FL-02,true,SGN-FL01-A,true,SGN-FL02-B,transfer_event",
    ]) + "\n"


def make_clean_v34_needs_csv() -> str:
    return v33.make_clean_v33_needs_with_weekly_and_transfer_csv()


def make_clean_v34_labor_csv() -> str:
    return v32.make_clean_v32_labor_template_csv()
