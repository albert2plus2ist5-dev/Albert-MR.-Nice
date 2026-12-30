"""
qbit_s123_pilot_validator_v3_3.py
Полевая read-only измерительная оболочка QBit🌐 v3.3 (S-1 ❤️ / S-2 🧠 / S-3 🌐)
поверх неизменяемого эталонного ядра QBit_v1_5_verified_RU.py (SHA-256 lock, 0 байт изменений).

Наследует все 28 закрытых замков v3.2 и добавляет 3 полевые опции для живого пилота (5–50 участников):
  [ОПЦИЯ 1 — S-3 🌐 Авто-Карно в energy_meters]:
    - Ручное поле lambda_q ЗАПРЕЩЕНО схемой (additionalProperties: False);
    - Для carrier_type='heat' фактор Карно λ(T, T0) = 1 - (T0+273.15)/(T+273.15) вычисляется
      строго из измеренных temp_c и t_ambient_c (земной диапазон [-60..+60] °C + опциональная
      сверка с метеостанцией ±5 °C для блокировки фальсификации T0 = -200 °C);
    - Для electricity / mechanical / chemical_fuel λ_q = 1.0 (консервативный потолок);
    - Полный физический каскад эксергии с проверкой 1-го и 2-го законов термодинамики.
  [ОПЦИЯ 2 — S-1 ❤️ Опциональное недельное окно week_id (YYYY-W##) для плановой медицины]:
    - Разрешено СТРОГО для medical_consultation и medical_procedure (подтверждение 1 раз/неделю
      вместо ежедневных кликов; суточная подача также полностью поддерживается);
    - Для биологических категорий (water, food, energy_heat, housing), лекарств (medical_medication)
      и экстренной помощи (medical_emergency) недельное окно СТРОГО ЗАПРЕЩЕНО (INVALID);
    - Проверка реальности ISO-недели (2027-W53 -> INVALID), строгого попадания timestamp_utc
      внутрь недели и запрет смешения дневной и недельной записи в одной неделе (INVALID).
  [ОПЦИЯ 3 — S-1 ❤️ Явный журнал переезда между ячейками (transfer_event)]:
    - Двусторонняя подпись (signed_by_from_cell == True И signed_by_to_cell == True) исключает
      односторонний «сброс» участника с дефицитом в соседнюю ячейку;
    - Запрет переезда «задним числом» (timestamp_utc[:10] <= effective_period_id), запрет
      самопереезда (from == to), проверка непрерывной цепочки владения без «потери в пути»;
    - Переезд никогда не стирает прошлый дефицит в исходной ячейке.
"""

from dataclasses import dataclass
from datetime import datetime
import csv
import hashlib
import io
import json
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import numpy as np

import qbit_s123_pilot_validator_v3_2 as v32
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
    _ASCII_UTC_RE,
    _has_forbidden_chars,
    _strict_float,
    _validate_daily_period_id,
    _validate_utc_iso,
    audit_capital_reproduction_v32,
    audit_energy_reproduction_v32,
    audit_fisher_chain_drift_v32,
    build_labor_shifts_schema_v32,
    compute_carnot_exergy_factor,
    compute_endogenous_energy_maint_norm,
    compute_non_compensatory_psi_v32,
    evaluate_ogas_flows_v32,
    evaluate_three_layer_verdict_v32,
    load_core_module,
    make_clean_v32_labor_template_csv,
    sha256_file,
    verify_immutable_core_lock,
)

DAILY_ONLY_CATEGORIES_V33: Tuple[str, ...] = (
    "water",
    "food",
    "energy_heat",
    "housing",
    "medical_medication",
    "medical_emergency",
)

WEEKLY_ALLOWED_CATEGORIES_V33: Tuple[str, ...] = (
    "medical_consultation",
    "medical_procedure",
)

VALID_CARRIER_TYPES_V33: Tuple[str, ...] = (
    "electricity",
    "mechanical",
    "heat",
    "chemical_fuel",
)

_ASCII_WEEK_RE = re.compile(r"^[0-9]{4}-W(0[1-9]|[1-4][0-9]|5[0-3])$", re.ASCII)
_ASCII_TR_ID_RE = re.compile(r"^TR-[A-Z0-9_-]{3,24}$", re.ASCII)
_ASCII_EM_ID_RE = re.compile(r"^EM-[A-Z0-9_-]{3,24}$", re.ASCII)


# =============================================================================
# 1. ВСПОМОГАТЕЛЬНЫЕ ВАЛИДАТОРЫ ISO-НЕДЕЛЬ, ПЕРИОДОВ И БУЛЕВЫХ ПОДПИСЕЙ
# =============================================================================

def _date_to_iso_week_id(day_str: str) -> str:
    dt = datetime.strptime(day_str, "%Y-%m-%d")
    iso = dt.isocalendar()
    return f"{iso[0]:04d}-W{iso[1]:02d}"


def _validate_iso_week_id(week_id: Any, ts_utc: Any) -> Tuple[bool, str]:
    """Проверяет реальность ISO-недели (напр. 2027-W53 -> False) и строгое попадание ts_utc внутрь."""
    if not isinstance(week_id, str) or _has_forbidden_chars(week_id):
        return False, "некорректный week_id"
    if not _ASCII_WEEK_RE.fullmatch(week_id):
        return False, f"week_id='{week_id}' должен иметь строгий ASCII-формат YYYY-W##"
    iso_y = int(week_id[:4])
    iso_w = int(week_id[6:8])
    try:
        datetime.fromisocalendar(iso_y, iso_w, 1)
    except ValueError:
        return False, f"невозможная ISO-неделя '{week_id}'"
    ok_ts, dt = _validate_utc_iso(ts_utc)
    if (not ok_ts) or (dt is None):
        return False, f"некорректный timestamp_utc='{ts_utc}'"
    ts_iso = dt.isocalendar()
    if (ts_iso[0], ts_iso[1]) != (iso_y, iso_w):
        return False, f"timestamp_utc='{ts_utc}' ({ts_iso[0]}-W{ts_iso[1]:02d}) не попадает в неделю '{week_id}'"
    return True, ""


def _validate_period_for_category_v33(period_id: Any, ts_utc: Any, category: str) -> Tuple[bool, str, str]:
    """
    Возвращает (ok, granularity ['daily'|'weekly'|'invalid'], error_msg).
    Недельное окно YYYY-W## разрешено СТРОГО для WEEKLY_ALLOWED_CATEGORIES_V33!
    """
    if not isinstance(period_id, str) or _has_forbidden_chars(period_id):
        return False, "invalid", "пустой или некорректный period_id"
    if _ASCII_DATE_RE.fullmatch(period_id):
        ok_d, msg_d = _validate_daily_period_id(period_id, ts_utc)
        return ok_d, ("daily" if ok_d else "invalid"), msg_d
    if _ASCII_WEEK_RE.fullmatch(period_id):
        if category not in WEEKLY_ALLOWED_CATEGORIES_V33:
            return (
                False,
                "invalid",
                f"недельное окно '{period_id}' ЗАПРЕЩЕНО для '{category}' (требуется суточное YYYY-MM-DD)",
            )
        ok_w, msg_w = _validate_iso_week_id(period_id, ts_utc)
        return ok_w, ("weekly" if ok_w else "invalid"), msg_w
    return False, "invalid", f"period_id='{period_id}' не соответствует ни YYYY-MM-DD, ни YYYY-W##"


def _parse_strict_sign_bool(val: Any) -> Tuple[bool, bool]:
    """Строгий парсер подписи ячейки (только bool True/False или ASCII-строка 'true'/'false')."""
    if isinstance(val, bool):
        return True, val
    if isinstance(val, str) and not _has_forbidden_chars(val):
        low = val.strip().lower()
        if low == "true":
            return True, True
        if low == "false":
            return True, False
    return False, False


# =============================================================================
# 2. JSON-СХЕМЫ v3.3 (ENERGY_METERS АВТО-КАРНО, NEEDS С WEEK_ID, TRANSFER_EVENTS)
# =============================================================================

def build_energy_meters_schema_v33() -> Dict[str, Any]:
    """
    Схема energy_meters v3.3:
      - НЕТ ручного поля lambda_q (additionalProperties: False блокирует его подстановку!);
      - Обязательны carrier_type, temp_c, t_ambient_c (для heat — числа, для не-тепла — 'NA').
    """
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-3 Energy Meters with Auto-Carnot Exergy (v3.3)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "cell_id",
            "node_id", "meter_id", "calibration_id", "carrier_type",
            "temp_c", "t_ambient_c", "e_gross_kwh", "e_self_kwh",
            "eta_ex_measured", "unit", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^EM-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "node_id": {"type": "string", "minLength": 2},
            "meter_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "calibration_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "carrier_type": {"type": "string", "enum": list(VALID_CARRIER_TYPES_V33)},
            "temp_c": {"type": ["number", "string"]},
            "t_ambient_c": {"type": ["number", "string"]},
            "e_gross_kwh": {"type": "number", "minimum": 0.0},
            "e_self_kwh": {"type": "number", "minimum": 0.0},
            "eta_ex_measured": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
            "unit": {"type": "string", "const": "kWh"},
            "record_kind": {"type": "string", "const": "measurement"},
        },
    }


def build_needs_profiles_schema_v33() -> Dict[str, Any]:
    """Схема S-1 v3.3: допускает YYYY-MM-DD (для всех) и YYYY-W## (только для плановой медицины)."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-1 Non-Compensatory Basic Needs Profile Record (v3.3)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "cell_id",
            "participant_pseudonym", "category", "need_status",
            "need_qty", "delivered_qty", "unit", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^ND-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{4}-W(0[1-9]|[1-4][0-9]|5[0-3]))$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "participant_pseudonym": {"type": "string", "pattern": r"^P-[0-9]{3,5}$"},
            "category": {"type": "string", "enum": list(CANONICAL_UNIT_BY_CATEGORY_V32.keys())},
            "need_status": {"type": "string", "enum": list(VALID_NEED_STATUSES)},
            "need_qty": {"type": "number", "minimum": 0.0},
            "delivered_qty": {"type": "number", "minimum": 0.0},
            "unit": {"type": "string", "enum": sorted(set(CANONICAL_UNIT_BY_CATEGORY_V32.values()))},
            "record_kind": {"type": "string", "const": "period_snapshot"},
        },
    }


def build_transfer_events_schema_v33() -> Dict[str, Any]:
    """Схема S-1 v3.3: журнал подтверждённого двустороннего переезда участника между ячейками."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-1 Inter-Cell Participant Transfer Event (v3.3)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "effective_period_id", "timestamp_utc",
            "participant_pseudonym", "from_cell_id", "to_cell_id",
            "signed_by_from_cell", "signed_by_to_cell", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^TR-[A-Z0-9_-]{3,24}$"},
            "effective_period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "participant_pseudonym": {"type": "string", "pattern": r"^P-[0-9]{3,5}$"},
            "from_cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "to_cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "signed_by_from_cell": {"type": "string", "enum": ["true", "false"]},
            "signed_by_to_cell": {"type": "string", "enum": ["true", "false"]},
            "record_kind": {"type": "string", "const": "transfer_event"},
        },
    }


# =============================================================================
# 3. УНИВЕРСАЛЬНЫЙ СТРОГИЙ CSV-ШЛЮЗ v3.3
# =============================================================================

def _cast_csv_row_v33(raw_row: Dict[str, str], schema: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    props = schema.get("properties", {})
    out: Dict[str, Any] = {}
    errs: List[str] = []
    for k, v in raw_row.items():
        if v is None:
            errs.append(f"усечённая строка: отсутствует значение поля '{k}'")
            out[k] = ""
            continue
        raw_s = v.strip()
        if _has_forbidden_chars(raw_s):
            errs.append(f"поле '{k}' содержит невидимые/управляющие символы")
            out[k] = raw_s
            continue
        if k not in props:
            out[k] = raw_s
            continue
        pt = props[k].get("type")
        if pt == "number":
            ok_f, num = _strict_float(raw_s)
            if not ok_f:
                errs.append(f"'{k}': ожидалось конечное число, получено '{raw_s}'")
                out[k] = raw_s
            else:
                out[k] = num
        elif pt == ["number", "string"]:
            if raw_s.upper() == "NA":
                out[k] = "NA"
            else:
                ok_f, num = _strict_float(raw_s)
                if ok_f:
                    out[k] = num
                else:
                    errs.append(f"'{k}': ожидалось число или 'NA', получено '{raw_s}'")
                    out[k] = raw_s
        elif pt == "integer":
            if (not raw_s) or ("." in raw_s) or (not re.fullmatch(r"^-?[0-9]+$", raw_s, re.ASCII)):
                errs.append(f"'{k}': ожидалось целое ASCII-число")
                out[k] = raw_s
            else:
                out[k] = int(raw_s)
        else:
            out[k] = raw_s
    return out, errs


def validate_csv_strict_v33(
    table_name: str,
    csv_text: str,
    schema: Dict[str, Any],
    csv_file: str = "<memory>",
    schema_file: str = "<schema>",
    canonical_units: Optional[Dict[str, str]] = None,
) -> Tuple[TableValidationReportV32, List[Dict[str, Any]]]:
    """
    Расширенный строгий CSV-шлюз v3.3:
      - Поддерживает energy_meters_v33 (авто-Карно без lambda_q),
        needs_profiles_v33 (сутки + опциональный week_id для плановой медицины),
        transfer_events (двусторонние подписи переезда без заднего числа),
        а для остальных таблиц делегирует в проверенный v32.validate_csv_strict_v32.
    """
    if table_name not in ("energy_meters_v33", "needs_profiles_v33", "transfer_events"):
        return v32.validate_csv_strict_v32(table_name, csv_text, schema, csv_file, schema_file, canonical_units)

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
    dup_keys: List[str] = []
    total = 0

    for rn, cols in enumerate(raw_rows[1:], start=2):
        if not any(c.strip() for c in cols):
            continue
        total += 1
        if len(cols) != len(headers):
            errors.append(f"стр.{rn}: число колонок ({len(cols)}) != заголовку ({len(headers)})")
            continue
        raw_dict = dict(zip(headers, cols))
        obj, ce = _cast_csv_row_v33(raw_dict, schema)
        row_errs = ce + v32._validate_obj_strict_v32(obj, schema)

        rid = str(obj.get("source_record_id", ""))
        if rid in seen_ids:
            row_errs.append(f"дубль source_record_id='{rid}'")
        seen_ids.add(rid)

        lkey: Optional[Tuple[str, ...]] = None

        if table_name == "energy_meters_v33" and not ce:
            ok_p, p_msg = _validate_daily_period_id(obj.get("period_id"), obj.get("timestamp_utc"))
            if not ok_p:
                row_errs.append(p_msg)
            eg, es = float(obj["e_gross_kwh"]), float(obj["e_self_kwh"])
            if es > eg:
                row_errs.append("нарушение 1-го закона: e_self_kwh > e_gross_kwh")
            elif eg > 0.0 and es <= 0.0:
                row_errs.append("нарушение 2-го закона: e_self_kwh == 0 при e_gross_kwh > 0")
            ct = str(obj["carrier_type"])
            tc, ta = obj["temp_c"], obj["t_ambient_c"]
            if ct == "heat":
                if not isinstance(tc, (int, float)) or isinstance(tc, bool) or not isinstance(ta, (int, float)) or isinstance(ta, bool):
                    row_errs.append("для heat требуются числовые temp_c и t_ambient_c")
                else:
                    if ta < -60.0 or ta > 60.0:
                        row_errs.append(f"t_ambient_c={ta}°C вне физического земного диапазона [-60..+60] °C")
                    if tc > 1500.0:
                        row_errs.append(f"temp_c={tc}°C превышает предел 1500 °C")
                    if eg == 0.0 and tc == ta:
                        pass  # Штатный простой теплового узла в тепловом равновесии со средой
                    else:
                        ok_c, _, c_msg = compute_carnot_exergy_factor("heat", tc, ta)
                        if not ok_c:
                            row_errs.append(c_msg)
            else:
                if tc != "NA" or ta != "NA":
                    row_errs.append(f"для носителя '{ct}' поля temp_c и t_ambient_c должны быть строго 'NA'")
            lkey = (str(obj["cell_id"]), str(obj["node_id"]), str(obj["meter_id"]), str(obj["timestamp_utc"]))

        elif table_name == "needs_profiles_v33" and not ce:
            cat = str(obj.get("category", ""))
            unit = str(obj.get("unit", ""))
            ok_p, _, p_msg = _validate_period_for_category_v33(obj.get("period_id"), obj.get("timestamp_utc"), cat)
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
                    row_errs.append(f"биологическая категория '{cat}' обязана иметь need_qty > 0 и need_status='need_present'")
            elif cat in EVENT_MEDICAL_CATEGORIES:
                if ns == "no_need_confirmed":
                    if nq != 0.0 or dq != 0.0:
                        row_errs.append(f"при no_need_confirmed в '{cat}' требуется 0/0")
                elif ns == "need_present" and nq <= 0.0:
                    row_errs.append(f"при need_present в '{cat}' требуется need_qty > 0")
            lkey = (str(obj["cell_id"]), str(obj["period_id"]), str(obj["participant_pseudonym"]), cat)

        elif table_name == "transfer_events" and not ce:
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
                row_errs.append("переезд требует двустороннего подтверждения (signed_by_from_cell=true И signed_by_to_cell=true)")
            lkey = (str(obj["participant_pseudonym"]), ep)

        if lkey is not None:
            if lkey in seen_logical:
                ks = "|".join(lkey)
                dup_keys.append(ks)
                row_errs.append(f"дубль логического ключа ({ks}) — ранее в стр.{seen_logical[lkey]}")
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


# =============================================================================
# 4. ОПЦИЯ 1 (S-3 🌐): ОЦЕНКА ЭНЕРГОСЧЁТЧИКОВ С АВТО-КАРНО И КАСКАДОМ ЭКСЕРГИИ
# =============================================================================

def evaluate_energy_meters_v33(
    meter_rows: Iterable[Dict[str, Any]],
    expected_ambient_c_by_period: Optional[Mapping[str, float]] = None,
    ambient_tol_c: float = 5.0,
) -> Dict[str, Any]:
    """
    Полевой процессор энергосчётчиков S-3 🌐 с автоматическим расчётом фактора Карно:
      - Полностью исключает ручное задание lambda_q (если ключ 'lambda_q' передан -> INVALID);
      - Вычисляет λ_q строго из carrier_type + (temp_c, t_ambient_c) с контролем земного диапазона
        [-60..+60] °C и опциональной сверкой с метеодатчиком expected_ambient_c_by_period (±5 °C);
      - Строит 100 % замкнутый эксергетический каскад по каждому счётчику (1-й и 2-й законы).
    """
    rows = list(meter_rows)
    if not rows:
        return {
            "layer": "S-3 🌐 (meters)", "status": LayerStatus.INCOMPLETE.value, "passed": False,
            "total_e_gross_kwh": 0.0, "total_e_self_kwh": 0.0, "total_e_net_kwh": 0.0,
            "total_e_net_ex_kwh": 0.0, "total_e_useful_ex_kwh": 0.0, "weighted_lambda_q": 0.0,
            "rows_enriched": [], "invalid_reasons": ["нет данных энергосчётчиков"],
        }

    invalid_reasons: List[str] = []
    seen_keys: Set[Tuple[str, ...]] = set()
    enriched: List[Dict[str, Any]] = []
    tot_gross = tot_self = tot_net = tot_net_ex = tot_useful_ex = 0.0

    for idx, r in enumerate(rows):
        if "lambda_q" in r:
            invalid_reasons.append(f"строка #{idx}: ручное поле 'lambda_q' запрещено в v3.3 (вычисляется автоматически из Карно)")
            continue
        cid = r.get("cell_id", "")
        nid = r.get("node_id", "")
        mid = r.get("meter_id", "")
        cal = r.get("calibration_id", "")
        pid = r.get("period_id", "")
        ts = r.get("timestamp_utc", "")
        ct = r.get("carrier_type", "")

        if not isinstance(cid, str) or not _ASCII_CELL_RE.fullmatch(cid):
            invalid_reasons.append(f"строка #{idx}: некорректный ASCII cell_id='{cid}'")
            continue
        if not isinstance(nid, str) or not nid.strip() or _has_forbidden_chars(nid):
            invalid_reasons.append(f"строка #{idx}: некорректный node_id='{nid}'")
            continue
        if not isinstance(mid, str) or not _ASCII_CODE_RE.fullmatch(mid) or not isinstance(cal, str) or not _ASCII_CODE_RE.fullmatch(cal):
            invalid_reasons.append(f"строка #{idx}: некорректные ASCII meter_id/calibration_id")
            continue
        ok_p, p_msg = _validate_daily_period_id(pid, ts)
        if not ok_p:
            invalid_reasons.append(f"строка #{idx}: {p_msg}")
            continue
        if ct not in VALID_CARRIER_TYPES_V33:
            invalid_reasons.append(f"строка #{idx}: неизвестный carrier_type='{ct}'")
            continue

        ok_g, eg = _strict_float(r.get("e_gross_kwh"))
        ok_s, es = _strict_float(r.get("e_self_kwh"))
        ok_e, eta = _strict_float(r.get("eta_ex_measured"))
        if (not ok_g) or (not ok_s) or (not ok_e):
            invalid_reasons.append(f"строка #{idx}: нечисловые или булевы e_gross/e_self/eta_ex")
            continue
        if eg < 0.0 or es < 0.0 or eta <= 0.0 or eta > 1.0:
            invalid_reasons.append(f"строка #{idx}: нарушение физических границ (eg={eg}, es={es}, eta={eta})")
            continue
        if es > eg:
            invalid_reasons.append(f"строка #{idx}: 1-й закон нарушен (e_self > e_gross)")
            continue
        if eg > 0.0 and es <= 0.0:
            invalid_reasons.append(f"строка #{idx}: 2-й закон нарушен (e_self == 0 при e_gross > 0)")
            continue

        lkey = (cid, nid, mid, ts)
        if lkey in seen_keys:
            invalid_reasons.append(f"строка #{idx}: дубль ключа счётчика {lkey}")
            continue
        seen_keys.add(lkey)

        if ct == "heat":
            ok_tc, tc = _strict_float(r.get("temp_c"))
            ok_ta, ta = _strict_float(r.get("t_ambient_c"))
            if (not ok_tc) or (not ok_ta):
                invalid_reasons.append(f"строка #{idx}: для heat нужны числовые temp_c и t_ambient_c")
                continue
            if ta < -60.0 or ta > 60.0 or tc > 1500.0:
                invalid_reasons.append(f"строка #{idx}: температура вне земных физических пределов (T={tc}, T0={ta})")
                continue
            if expected_ambient_c_by_period is not None and pid in expected_ambient_c_by_period:
                ok_ea, ea = _strict_float(expected_ambient_c_by_period[pid])
                if not ok_ea:
                    invalid_reasons.append(f"некорректный метеодатчик expected_ambient_c_by_period['{pid}']")
                    continue
                if abs(ta - ea) > ambient_tol_c + EPS:
                    invalid_reasons.append(
                        f"строка #{idx}: подмена уличной температуры T0={ta}°C расходится с метеодатчиком {ea}°C (> ±{ambient_tol_c}°C)"
                    )
                    continue
            if eg == 0.0 and tc == ta:
                lam = 0.0
            else:
                ok_c, lam, c_msg = compute_carnot_exergy_factor("heat", tc, ta)
                if not ok_c:
                    invalid_reasons.append(f"строка #{idx}: {c_msg}")
                    continue
        else:
            raw_tc, raw_ta = r.get("temp_c", "NA"), r.get("t_ambient_c", "NA")
            if raw_tc not in ("NA", "", None) or raw_ta not in ("NA", "", None):
                invalid_reasons.append(f"строка #{idx}: для носителя '{ct}' temp_c/t_ambient_c должны быть 'NA'")
                continue
            lam = 1.0  # electricity / mechanical / chemical_fuel (консервативный потолок <= 1.0)

        e_net = eg - es
        e_net_ex = lam * e_net
        e_anergy = (1.0 - lam) * e_net
        e_useful_ex = eta * e_net_ex
        e_ex_destr = (1.0 - eta) * e_net_ex
        bal_err = abs(eg - (es + e_anergy + e_ex_destr + e_useful_ex))
        assert bal_err < 1e-6

        tot_gross += eg
        tot_self += es
        tot_net += e_net
        tot_net_ex += e_net_ex
        tot_useful_ex += e_useful_ex
        enriched.append({
            "source_record_id": str(r.get("source_record_id", f"EM-{idx}")),
            "period_id": pid, "cell_id": cid, "node_id": nid, "meter_id": mid,
            "carrier_type": ct, "lambda_q_computed": round(lam, 6),
            "e_gross_kwh": round(eg, 4), "e_self_kwh": round(es, 4),
            "e_net_kwh": round(e_net, 4), "e_net_ex_kwh": round(e_net_ex, 4),
            "e_useful_ex_kwh": round(e_useful_ex, 4), "balance_err": bal_err,
        })

    if invalid_reasons:
        return {
            "layer": "S-3 🌐 (meters)", "status": LayerStatus.INVALID.value, "passed": False,
            "total_e_gross_kwh": 0.0, "total_e_self_kwh": 0.0, "total_e_net_kwh": 0.0,
            "total_e_net_ex_kwh": 0.0, "total_e_useful_ex_kwh": 0.0, "weighted_lambda_q": 0.0,
            "rows_enriched": [], "invalid_reasons": invalid_reasons,
        }

    w_lam = (tot_net_ex / tot_net) if tot_net > EPS else 0.0
    return {
        "layer": "S-3 🌐 (meters)",
        "status": LayerStatus.PASS.value,
        "passed": True,
        "total_e_gross_kwh": round(tot_gross, 4),
        "total_e_self_kwh": round(tot_self, 4),
        "total_e_net_kwh": round(tot_net, 4),
        "total_e_net_ex_kwh": round(tot_net_ex, 4),
        "total_e_useful_ex_kwh": round(tot_useful_ex, 4),
        "weighted_lambda_q": round(w_lam, 6),
        "rows_enriched": enriched,
        "invalid_reasons": [],
    }


def evaluate_s3_physical_layer_v33(
    core_lock_ok: bool,
    ogas_res: Dict[str, Any],
    energy_res: Dict[str, Any],
    capital_res: Dict[str, Any],
    meters_res: Optional[Dict[str, Any]] = None,
    fisher_res: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Сводная оценка слоя S-3 🌐 v3.3 с поддержкой авто-Карно энергосчётчиков."""
    base = v32.evaluate_s3_physical_layer_v32(core_lock_ok, ogas_res, energy_res, capital_res, fisher_res)
    if meters_res is None:
        base["meters_verified"] = False
        return base
    m_st = str(meters_res.get("status", LayerStatus.INVALID.value))
    sub_statuses = [base["status"], m_st]
    if any(s == LayerStatus.INVALID.value or s not in {x.value for x in LayerStatus} for s in sub_statuses):
        st = LayerStatus.INVALID.value
    elif any(s == LayerStatus.INCOMPLETE.value for s in sub_statuses):
        st = LayerStatus.INCOMPLETE.value
    elif any(s == LayerStatus.DEFICIT.value for s in sub_statuses):
        st = LayerStatus.DEFICIT.value
    else:
        st = LayerStatus.PASS.value
    passed = (st == LayerStatus.PASS.value)
    base["status"] = st
    base["passed"] = passed
    base["sustainable"] = passed
    base["meters_verified"] = (m_st == LayerStatus.PASS.value)
    base["meters"] = meters_res
    return base


# =============================================================================
# 5. ОПЦИЯ 3 (S-1 ❤️): РАЗРЕШЕНИЕ ПЕРЕЕЗДОВ МЕЖДУ ЯЧЕЙКАМИ (TRANSFER_EVENT)
# =============================================================================

def resolve_cell_membership_v33(
    initial_participants_by_cell: Mapping[str, Iterable[str]],
    expected_periods: Sequence[str],
    transfer_events: Optional[Iterable[Dict[str, Any]]] = None,
) -> Tuple[bool, Dict[str, Dict[str, str]], List[str]]:
    """
    Строит точную по-дневную карту принадлежности membership_by_day[day][participant] = cell_id:
      - На старте каждый участник принадлежит строго 1 ячейке (дубли в стартовом реестре -> INVALID);
      - Каждый transfer_event обязан иметь двустороннее согласие (from И to == True),
        запрет переезда задним числом (timestamp_utc[:10] <= effective_period_id),
        from_cell_id != to_cell_id, отсутствие дублей на один день и непрерывность цепочки!
    """
    invalid_reasons: List[str] = []
    known_cells: Set[str] = set()
    current_cell_of: Dict[str, str] = {}

    if not isinstance(initial_participants_by_cell, Mapping) or len(initial_participants_by_cell) == 0:
        return False, {}, ["пустой стартовый реестр initial_participants_by_cell"]

    for cid_raw, plist in initial_participants_by_cell.items():
        cid = str(cid_raw)
        if not _ASCII_CELL_RE.fullmatch(cid):
            invalid_reasons.append(f"некорректный ASCII cell_id='{cid}' в реестре")
            continue
        known_cells.add(cid)
        mat = [str(u) for u in plist]
        for u in mat:
            if not _ASCII_PARTICIPANT_RE.fullmatch(u):
                invalid_reasons.append(f"некорректный ASCII псевдоним '{u}' в реестре '{cid}'")
                continue
            if u in current_cell_of and current_cell_of[u] != cid:
                invalid_reasons.append(f"участник '{u}' одновременно заявлен в стартовых реестрах '{current_cell_of[u]}' и '{cid}'")
            else:
                current_cell_of[u] = cid

    if not current_cell_of:
        invalid_reasons.append("в стартовом реестре нет ни одного участника")

    days_sorted = sorted(set(str(p) for p in expected_periods))
    if not days_sorted or any(not _ASCII_DATE_RE.fullmatch(d) for d in days_sorted):
        invalid_reasons.append("expected_periods должен содержать валидные ASCII даты YYYY-MM-DD")

    if invalid_reasons:
        return False, {}, invalid_reasons

    # Валидация событий переезда
    parsed_transfers: List[Tuple[str, str, str, str]] = []  # (effective_day, u, from_c, to_c)
    seen_tr_keys: Set[Tuple[str, str]] = set()
    if transfer_events is not None:
        for idx, ev in enumerate(transfer_events):
            ep = ev.get("effective_period_id", "")
            ts = ev.get("timestamp_utc", "")
            u = ev.get("participant_pseudonym", "")
            fc = ev.get("from_cell_id", "")
            tc = ev.get("to_cell_id", "")
            ok_sf, sf = _parse_strict_sign_bool(ev.get("signed_by_from_cell"))
            ok_st, st_ = _parse_strict_sign_bool(ev.get("signed_by_to_cell"))

            if not isinstance(ep, str) or not _ASCII_DATE_RE.fullmatch(ep):
                invalid_reasons.append(f"transfer #{idx}: некорректный effective_period_id='{ep}'")
                continue
            try:
                datetime.strptime(ep, "%Y-%m-%d")
            except ValueError:
                invalid_reasons.append(f"transfer #{idx}: невозможная дата '{ep}'")
                continue
            ok_ts, _ = _validate_utc_iso(ts)
            if not ok_ts:
                invalid_reasons.append(f"transfer #{idx}: некорректный timestamp_utc='{ts}'")
                continue
            if ts[:10] > ep:
                invalid_reasons.append(f"transfer #{idx}: запрещён переезд задним числом ({ts} > {ep})")
                continue
            if not isinstance(u, str) or not _ASCII_PARTICIPANT_RE.fullmatch(u):
                invalid_reasons.append(f"transfer #{idx}: некорректный псевдоним '{u}'")
                continue
            if fc not in known_cells or tc not in known_cells:
                invalid_reasons.append(f"transfer #{idx}: неизвестная ячейка ({fc} -> {tc})")
                continue
            if fc == tc:
                invalid_reasons.append(f"transfer #{idx}: самопереезд {fc} -> {tc}")
                continue
            if (not ok_sf) or (not ok_st) or (not sf) or (not st_):
                invalid_reasons.append(f"transfer #{idx} ({u}): нет двусторонней подписи from={sf}, to={st_} (защита от сброса!)")
                continue
            if (u, ep) in seen_tr_keys:
                invalid_reasons.append(f"transfer #{idx}: дубль переезда {u} в день {ep}")
                continue
            seen_tr_keys.add((u, ep))
            parsed_transfers.append((ep, u, fc, tc))

    if invalid_reasons:
        return False, {}, invalid_reasons

    # Хронологическая проверка цепочки владения и построение membership_by_day
    parsed_transfers.sort(key=lambda x: (x[0], x[1]))
    transfers_by_day: Dict[str, List[Tuple[str, str, str]]] = {}
    state = dict(current_cell_of)
    for ep, u, fc, tc in parsed_transfers:
        if state.get(u) != fc:
            return False, {}, [f"разрыв цепочки переезда {u} на {ep}: числился в '{state.get(u)}', а заявлен выход из '{fc}'"]
        state[u] = tc
        transfers_by_day.setdefault(ep, []).append((u, fc, tc))

    # Проигрываем по всем дням (учитывая и переезды до первого дня окна, если они были)
    live_state = dict(current_cell_of)
    applied_days = set()
    membership_by_day: Dict[str, Dict[str, str]] = {}
    all_event_days = sorted(transfers_by_day.keys())
    for d in days_sorted:
        for ev_d in all_event_days:
            if ev_d <= d and ev_d not in applied_days:
                for u, _, tc in transfers_by_day[ev_d]:
                    live_state[u] = tc
                applied_days.add(ev_d)
        membership_by_day[d] = dict(live_state)

    return True, membership_by_day, []


# =============================================================================
# 6. ОПЦИИ 2 + 3 (S-1 ❤️): НЕКОМПЕНСАТОРНЫЙ ДОСТАТОК v3.3 (СУТКИ + WEEK_ID + ПЕРЕЕЗДЫ)
# =============================================================================

def compute_non_compensatory_phi_v33(
    needs_rows: Iterable[Dict[str, Any]],
    expected_participants_by_cell: Optional[Mapping[str, Iterable[str]]] = None,
    expected_periods: Optional[Iterable[str]] = None,
    transfer_events: Optional[Iterable[Dict[str, Any]]] = None,
    required_categories: Sequence[str] = CORE_MANDATORY_CATEGORIES_V32,
    canonical_units: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Полевой расчёт некомпенсаторного достатка S-1 ❤️ v3.3:
      - Сохраняет все инварианты v3.2 (неснимаемое биологическое ядро, запрет bool/ASCII/омоглифов,
        4 статуса PASS / DEFICIT / INCOMPLETE / INVALID, одноразовые генераторы);
      - [Опция 2] Допускает недельное окно YYYY-W## СТРОГО для medical_consultation и medical_procedure
        с проверкой реальности ISO-недели и запретом смешения суточной и недельной гранулярности;
      - [Опция 3] Поддерживает явный журнал двусторонних переездов transfer_events без потери
        участника в пути и без стирания прошлого дефицита.
    """
    unit_map = canonical_units if canonical_units is not None else CANONICAL_UNIT_BY_CATEGORY_V32
    req_cats = tuple(required_categories)
    invalid_reasons: List[str] = []

    missing_irred = [c for c in IRREDUCIBLE_LIFE_CATEGORIES if c not in req_cats]
    if missing_irred:
        invalid_reasons.append(f"попытка убрать неснимаемые биологические категории: {missing_irred}")

    rows = list(needs_rows)
    tr_list = list(transfer_events) if transfer_events is not None else None

    if expected_periods is None:
        # Восстанавливаем дни из записей (по timestamp_utc[:10]) если expected_periods не передан явно
        inferred_days = sorted({str(r.get("timestamp_utc", ""))[:10] for r in rows if isinstance(r.get("timestamp_utc"), str) and len(r.get("timestamp_utc")) >= 10 and _ASCII_DATE_RE.fullmatch(r.get("timestamp_utc")[:10])})
        exp_days = inferred_days
    else:
        exp_days = sorted(set(str(p) for p in expected_periods))
        if not exp_days or any(not _ASCII_DATE_RE.fullmatch(d) for d in exp_days):
            invalid_reasons.append("expected_periods должен содержать валидные ASCII даты YYYY-MM-DD")

    if invalid_reasons:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_config", "duplicate_keys": [], "cross_cell_conflicts": [],
            "cross_granularity_conflicts": [], "missing_participants": [], "missing_periods": [],
            "missing_category_records": [], "uncovered_records": [], "phi_by_category_min": {},
            "naive_average_diagnostic": 0.0, "masked_deficit_trap": False, "invalid_reasons": invalid_reasons,
        }

    if not rows:
        if not isinstance(expected_participants_by_cell, Mapping) or len(expected_participants_by_cell) == 0:
            return {
                "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
                "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
                "worst_category": "missing_registry", "duplicate_keys": [], "cross_cell_conflicts": [],
                "cross_granularity_conflicts": [], "missing_participants": [], "missing_periods": exp_days,
                "missing_category_records": [], "uncovered_records": [], "phi_by_category_min": {},
                "naive_average_diagnostic": 0.0, "masked_deficit_trap": False, "invalid_reasons": ["нет реестра участников"],
            }
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INCOMPLETE.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "NONE", "worst_participant": "ALL",
            "worst_category": "missing_data", "duplicate_keys": [], "cross_cell_conflicts": [],
            "cross_granularity_conflicts": [],
            "missing_participants": sorted({str(u) for plist in expected_participants_by_cell.values() for u in plist}),
            "missing_periods": exp_days, "missing_category_records": [], "uncovered_records": [],
            "phi_by_category_min": {c: 0.0 for c in req_cats}, "naive_average_diagnostic": 0.0,
            "masked_deficit_trap": False, "invalid_reasons": ["нет данных потребностей"],
        }

    # Собираем все даты из expected_periods + даты timestamp_utc недельных строк внутри охваченных ISO-недель
    weeks_spanned_pre = {_date_to_iso_week_id(d) for d in exp_days}
    extra_week_ts_days = [
        str(r.get("timestamp_utc", ""))[:10]
        for r in rows
        if isinstance(r.get("period_id"), str) and _ASCII_WEEK_RE.fullmatch(r.get("period_id"))
        and r.get("period_id") in weeks_spanned_pre
        and isinstance(r.get("timestamp_utc"), str) and len(r.get("timestamp_utc")) >= 10
        and _ASCII_DATE_RE.fullmatch(r.get("timestamp_utc")[:10])
    ]
    all_days_to_resolve = sorted(set(exp_days) | set(extra_week_ts_days))
    ok_mem, membership_by_day, mem_errs = resolve_cell_membership_v33(
        expected_participants_by_cell or {}, all_days_to_resolve, tr_list
    )
    if not ok_mem:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_registry_or_transfer", "duplicate_keys": [],
            "cross_cell_conflicts": [], "cross_granularity_conflicts": [], "missing_participants": [],
            "missing_periods": [], "missing_category_records": [], "uncovered_records": [],
            "phi_by_category_min": {}, "naive_average_diagnostic": 0.0, "masked_deficit_trap": False,
            "invalid_reasons": mem_errs,
        }

    known_cells = set(str(k) for k in expected_participants_by_cell.keys())
    all_participants = sorted({u for dmap in membership_by_day.values() for u in dmap.keys()})
    weeks_spanned: Dict[str, List[str]] = {}
    for d in exp_days:
        weeks_spanned.setdefault(_date_to_iso_week_id(d), []).append(d)

    daily_records: Dict[Tuple[str, str, str], Tuple[float, float, str]] = {}   # (day, u, cat) -> (eff, raw, cell_id)
    weekly_records: Dict[Tuple[str, str, str], Tuple[float, float, str]] = {}  # (week_id, u, cat) -> (eff, raw, cell_id)
    person_cell_on_day_obs: Dict[Tuple[str, str], str] = {}
    dup_keys: List[str] = []
    cross_cell_conflicts: List[str] = []
    cross_granularity_conflicts: List[str] = []
    raw_ratios: List[float] = []

    for idx, r in enumerate(rows):
        cid = r.get("cell_id", "")
        pid = r.get("period_id", "")
        ts = r.get("timestamp_utc", "")
        u = r.get("participant_pseudonym", "")
        cat = r.get("category", "")
        unit = r.get("unit", "")
        ns = str(r.get("need_status", "need_present"))

        if not isinstance(cid, str) or not _ASCII_CELL_RE.fullmatch(cid) or cid not in known_cells:
            invalid_reasons.append(f"запись #{idx}: некорректный или неизвестный cell_id='{cid}'")
            continue
        if not isinstance(u, str) or not _ASCII_PARTICIPANT_RE.fullmatch(u):
            invalid_reasons.append(f"запись #{idx}: некорректный ASCII псевдоним '{u}'")
            continue
        if not isinstance(cat, str) or cat == "medical" or cat not in unit_map:
            invalid_reasons.append(f"запись #{idx} ({u}): недопустимая категория '{cat}'")
            continue
        if not isinstance(unit, str) or unit != unit_map[cat]:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): единица '{unit}' != '{unit_map[cat]}'")
            continue
        if ns not in VALID_NEED_STATUSES:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): неизвестный need_status='{ns}'")
            continue

        ok_p, gran, p_msg = _validate_period_for_category_v33(pid, ts, cat)
        if not ok_p:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): {p_msg}")
            continue

        ts_day = ts[:10]
        if gran == "daily" and pid not in exp_days:
            invalid_reasons.append(f"запись #{idx}: день '{pid}' выходит за пределы expected_periods")
            continue
        if gran == "weekly" and pid not in weeks_spanned:
            invalid_reasons.append(f"запись #{idx}: неделя '{pid}' выходит за пределы expected_periods")
            continue
        expected_c = membership_by_day.get(ts_day, {}).get(u)
        if expected_c is None:
            invalid_reasons.append(f"запись #{idx}: участник '{u}' отсутствует в реестре на день {ts_day}")
            continue
        if cid != expected_c:
            c_str = f"{u}@{ts_day}:got={cid}!=expected={expected_c}"
            cross_cell_conflicts.append(c_str)
            invalid_reasons.append(f"ячеечный конфликт (без подтверждённого transfer_event): {c_str}")
            continue

        if (u, ts_day) in person_cell_on_day_obs and person_cell_on_day_obs[(u, ts_day)] != cid:
            c_str = f"{u}@{ts_day}:{person_cell_on_day_obs[(u, ts_day)]}!={cid}"
            cross_cell_conflicts.append(c_str)
            invalid_reasons.append(f"кросс-ячеечный конфликт в один день: {c_str}")
            continue
        person_cell_on_day_obs[(u, ts_day)] = cid

        ok_n, need_q = _strict_float(r.get("need_qty"))
        ok_d, deliv_q = _strict_float(r.get("delivered_qty"))
        if (not ok_n) or (not ok_d) or need_q < 0.0 or deliv_q < 0.0:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): нечисловые, булевы или отрицательные need/delivered")
            continue

        if cat in IRREDUCIBLE_LIFE_CATEGORIES:
            if need_q <= 0.0 or ns != "need_present":
                invalid_reasons.append(f"запись #{idx} ({u}, {cat}): биологическая категория требует need_qty > 0")
                continue
            raw_ratio = deliv_q / need_q
            eff_ratio = min(1.0, raw_ratio)
        else:
            if ns == "no_need_confirmed":
                if need_q != 0.0 or deliv_q != 0.0:
                    invalid_reasons.append(f"запись #{idx} ({u}, {cat}): при no_need_confirmed требуется 0/0")
                    continue
                raw_ratio = 1.0
                eff_ratio = 1.0
            else:
                if need_q <= 0.0:
                    invalid_reasons.append(f"запись #{idx} ({u}, {cat}): при need_present требуется need_qty > 0")
                    continue
                raw_ratio = deliv_q / need_q
                eff_ratio = min(1.0, raw_ratio)

        if gran == "daily":
            dkey = (pid, u, cat)
            if dkey in daily_records:
                ds = f"{cid}|{pid}|{u}|{cat}"
                dup_keys.append(ds)
                invalid_reasons.append(f"дубль суточной записи '{ds}'")
                continue
            daily_records[dkey] = (eff_ratio, raw_ratio, cid)
        else:
            wkey = (pid, u, cat)
            if wkey in weekly_records:
                ws = f"{cid}|{pid}|{u}|{cat}"
                dup_keys.append(ws)
                invalid_reasons.append(f"дубль недельной записи '{ws}'")
                continue
            weekly_records[wkey] = (eff_ratio, raw_ratio, cid)
        raw_ratios.append(raw_ratio)

    # Проверка кросс-гранулярного конфликта (суточная + недельная запись в одной ISO-неделе)
    for (wk, u, cat) in weekly_records:
        for (dy, u2, cat2) in daily_records:
            if u2 == u and cat2 == cat and _date_to_iso_week_id(dy) == wk:
                cg = f"{u}|{cat}|{wk}+{dy}"
                cross_granularity_conflicts.append(cg)
                invalid_reasons.append(f"смешение суточной и недельной записи в одной неделе: {cg}")

    if invalid_reasons or dup_keys or cross_cell_conflicts or cross_granularity_conflicts:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_input", "duplicate_keys": dup_keys,
            "cross_cell_conflicts": cross_cell_conflicts,
            "cross_granularity_conflicts": cross_granularity_conflicts,
            "missing_participants": [], "missing_periods": [], "missing_category_records": [],
            "uncovered_records": [], "phi_by_category_min": {c: 0.0 for c in req_cats},
            "naive_average_diagnostic": round(float(np.mean(raw_ratios)), 4) if raw_ratios else 0.0,
            "masked_deficit_trap": False, "invalid_reasons": invalid_reasons,
        }

    # Некомпенсаторный расчёт по всем дням (для суточных) и по всем неделям (для плановой медицины)
    missing_participants: Set[str] = set()
    missing_periods_out: Set[str] = set()
    missing_cat_records: List[Dict[str, Any]] = []
    uncovered_records: List[Dict[str, Any]] = []
    by_cat_all: Dict[str, List[float]] = {c: [] for c in req_cats}
    worst_phi = float("inf")
    worst_slice = ""
    worst_p = ""
    worst_cat = ""

    daily_req_cats = [c for c in req_cats if c not in WEEKLY_ALLOWED_CATEGORIES_V33]
    weekly_elig_req_cats = [c for c in req_cats if c in WEEKLY_ALLOWED_CATEGORIES_V33]

    # 1) Все суточные обязательные категории + любые дополнительные суточные записи
    for d in exp_days:
        for u in all_participants:
            cid = membership_by_day[d][u]
            sl = f"{cid}@{d}"
            extra_daily_cats = sorted({c for (dy, u2, c) in daily_records if dy == d and u2 == u and c not in daily_req_cats and c not in weekly_elig_req_cats})
            any_rec_for_u_day = any((d, u, c) in daily_records for c in daily_req_cats)
            if not any_rec_for_u_day:
                missing_participants.add(u)
                missing_periods_out.add(sl)
            for c in daily_req_cats + extra_daily_cats:
                rec = daily_records.get((d, u, c))
                if rec is None:
                    missing_cat_records.append({"slice": sl, "participant": u, "category": c})
                    by_cat_all.setdefault(c, []).append(0.0)
                    if 0.0 < worst_phi:
                        worst_phi, worst_slice, worst_p, worst_cat = 0.0, sl, u, c
                else:
                    eff_r = rec[0]
                    by_cat_all.setdefault(c, []).append(eff_r)
                    if eff_r < 1.0 - EPS:
                        uncovered_records.append({"slice": sl, "participant": u, "category": c, "ratio": round(eff_r, 4)})
                    if eff_r < worst_phi:
                        worst_phi, worst_slice, worst_p, worst_cat = eff_r, sl, u, c

    # 2) Плановые медицинские категории (недельная ИЛИ полная суточная подача в рамках каждой ISO-недели)
    for wk, wk_days in sorted(weeks_spanned.items()):
        for u in all_participants:
            extra_wk_cats = sorted({c for (w2, u2, c) in weekly_records if w2 == wk and u2 == u and c not in weekly_elig_req_cats})
            for c in weekly_elig_req_cats + extra_wk_cats:
                wrec = weekly_records.get((wk, u, c))
                if wrec is not None:
                    eff_r, _, w_cid = wrec
                    sl = f"{w_cid}@{wk}"
                    by_cat_all.setdefault(c, []).append(eff_r)
                    if eff_r < 1.0 - EPS:
                        uncovered_records.append({"slice": sl, "participant": u, "category": c, "ratio": round(eff_r, 4)})
                    if eff_r < worst_phi:
                        worst_phi, worst_slice, worst_p, worst_cat = eff_r, sl, u, c
                else:
                    # Если недельной записи нет — обязан быть суточный срез на каждый день этой недели в окне
                    for d in wk_days:
                        cid = membership_by_day[d][u]
                        sl = f"{cid}@{d}"
                        drec = daily_records.get((d, u, c))
                        if drec is None:
                            missing_cat_records.append({"slice": sl, "participant": u, "category": c})
                            by_cat_all.setdefault(c, []).append(0.0)
                            if 0.0 < worst_phi:
                                worst_phi, worst_slice, worst_p, worst_cat = 0.0, sl, u, c
                        else:
                            eff_r = drec[0]
                            by_cat_all.setdefault(c, []).append(eff_r)
                            if eff_r < 1.0 - EPS:
                                uncovered_records.append({"slice": sl, "participant": u, "category": c, "ratio": round(eff_r, 4)})
                            if eff_r < worst_phi:
                                worst_phi, worst_slice, worst_p, worst_cat = eff_r, sl, u, c

    naive_avg = float(np.mean(raw_ratios)) if raw_ratios else 0.0
    masked_trap = (naive_avg >= 1.0 - EPS) and (worst_phi < 1.0 - EPS)
    has_deficit = len(uncovered_records) > 0
    has_missing = (len(missing_participants) > 0) or (len(missing_periods_out) > 0) or (len(missing_cat_records) > 0)

    if has_deficit:
        status = LayerStatus.DEFICIT
    elif has_missing:
        status = LayerStatus.INCOMPLETE
    else:
        status = LayerStatus.PASS

    passed = (status == LayerStatus.PASS)
    return {
        "layer": "S-1 ❤️",
        "status": status.value,
        "passed": passed,
        "phi_I_min": round(worst_phi, 4),
        "worst_slice": worst_slice,
        "worst_participant": worst_p,
        "worst_category": worst_cat,
        "duplicate_keys": [],
        "cross_cell_conflicts": [],
        "cross_granularity_conflicts": [],
        "missing_participants": sorted(missing_participants),
        "missing_periods": sorted(missing_periods_out),
        "missing_category_records": missing_cat_records,
        "uncovered_records": uncovered_records,
        "phi_by_category_min": {c: round(min(v), 4) for c, v in by_cat_all.items() if v},
        "naive_average_diagnostic": round(naive_avg, 4),
        "masked_deficit_trap": masked_trap,
        "transfers_applied": len(tr_list) if tr_list else 0,
        "invalid_reasons": [],
    }


def evaluate_three_layer_verdict_v33(
    s3_physical: Mapping[str, Any],
    s2_production: Mapping[str, Any],
    s1_sufficiency: Mapping[str, Any],
) -> Dict[str, Any]:
    """Расширенный вердикт v3.3: помимо всех проверок v3.2 сверяет целостность meters внутри S-3."""
    res = evaluate_three_layer_verdict_v32(s3_physical, s2_production, s1_sufficiency)
    if isinstance(s3_physical, Mapping) and "meters" in s3_physical:
        m_obj = s3_physical.get("meters")
        m_st = m_obj.get("status") if isinstance(m_obj, Mapping) else None
        if s3_physical.get("status") == LayerStatus.PASS.value and (
            m_st != LayerStatus.PASS.value or s3_physical.get("meters_verified") is not True
        ):
            res["layers"]["S-3 🌐"] = LayerStatus.INVALID.value
            res["overall_status"] = LayerStatus.INVALID.value
            res["overall_passed"] = False
            res["development_unlocked"] = False
            res["inconsistencies"].append("S-3 🌐: status='PASS' противоречит meters/meters_verified")
    return res


# =============================================================================
# 7. ЭТАЛОННЫЕ ПОЛЕВЫЕ ШАБЛОНЫ v3.3
# =============================================================================

def make_clean_v33_energy_meters_csv() -> str:
    return "\n".join([
        "source_record_id,period_id,timestamp_utc,cell_id,node_id,meter_id,calibration_id,carrier_type,temp_c,t_ambient_c,e_gross_kwh,e_self_kwh,eta_ex_measured,unit,record_kind",
        "EM-2026-0001,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Электростанция_1,MTR-E01,CAL-2026-E01,electricity,NA,NA,1000.0,100.0,0.88,kWh,measurement",
        "EM-2026-0002,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Котельная_Теплосеть,MTR-H01,CAL-2026-H01,heat,90.0,25.0,1000.0,50.0,0.85,kWh,measurement",
        "EM-2026-0003,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,Тепловой_Насос_Сброс,MTR-H02,CAL-2026-H02,heat,40.0,25.0,1000.0,100.0,0.80,kWh,measurement",
    ]) + "\n"


def make_clean_v33_transfer_events_csv() -> str:
    return "\n".join([
        "source_record_id,effective_period_id,timestamp_utc,participant_pseudonym,from_cell_id,to_cell_id,signed_by_from_cell,signed_by_to_cell,record_kind",
        "TR-2026-0001,2026-12-19,2026-12-18T18:00:00Z,P-001,CELL-FL-01,CELL-FL-02,true,true,transfer_event",
    ]) + "\n"


def make_clean_v33_needs_with_weekly_and_transfer_csv() -> str:
    """
    2-дневный полевой пример (2026-12-18 и 2026-12-19, оба в 2026-W51):
      - P-001 живёт в CELL-FL-01 18.12 и переезжает в CELL-FL-02 19.12 (по TR-2026-0001);
      - P-002 живёт в CELL-FL-02 оба дня;
      - Вода/еда/тепло/жильё/лекарства сдаются ЕЖЕДНЕВНО;
      - Плановая консультация medical_consultation сдана 1 раз на неделю 2026-W51!
    """
    return "\n".join([
        "source_record_id,period_id,timestamp_utc,cell_id,participant_pseudonym,category,need_status,need_qty,delivered_qty,unit,record_kind",
        # День 1 (2026-12-18): P-001 в CELL-FL-01
        "ND-2026-0101,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,water,need_present,20.0,21.0,L,period_snapshot",
        "ND-2026-0102,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,food,need_present,2500.0,2550.0,kcal,period_snapshot",
        "ND-2026-0103,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,energy_heat,need_present,15.0,15.5,kWh,period_snapshot",
        "ND-2026-0104,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0105,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,medical_medication,need_present,2.0,2.0,dose_unit,period_snapshot",
        "ND-2026-0106,2026-W51,2026-12-18T10:00:00Z,CELL-FL-01,P-001,medical_consultation,need_present,1.0,1.0,visit_eq,period_snapshot",
        # День 1 (2026-12-18): P-002 в CELL-FL-02
        "ND-2026-0111,2026-12-18,2026-12-18T10:05:00Z,CELL-FL-02,P-002,water,need_present,20.0,20.0,L,period_snapshot",
        "ND-2026-0112,2026-12-18,2026-12-18T10:05:00Z,CELL-FL-02,P-002,food,need_present,2500.0,2500.0,kcal,period_snapshot",
        "ND-2026-0113,2026-12-18,2026-12-18T10:05:00Z,CELL-FL-02,P-002,energy_heat,need_present,15.0,15.0,kWh,period_snapshot",
        "ND-2026-0114,2026-12-18,2026-12-18T10:05:00Z,CELL-FL-02,P-002,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0115,2026-12-18,2026-12-18T10:05:00Z,CELL-FL-02,P-002,medical_medication,no_need_confirmed,0.0,0.0,dose_unit,period_snapshot",
        "ND-2026-0116,2026-W51,2026-12-18T10:05:00Z,CELL-FL-02,P-002,medical_consultation,no_need_confirmed,0.0,0.0,visit_eq,period_snapshot",
        # День 2 (2026-12-19): P-001 переехал в CELL-FL-02, P-002 там же
        "ND-2026-0201,2026-12-19,2026-12-19T10:00:00Z,CELL-FL-02,P-001,water,need_present,20.0,20.0,L,period_snapshot",
        "ND-2026-0202,2026-12-19,2026-12-19T10:00:00Z,CELL-FL-02,P-001,food,need_present,2500.0,2500.0,kcal,period_snapshot",
        "ND-2026-0203,2026-12-19,2026-12-19T10:00:00Z,CELL-FL-02,P-001,energy_heat,need_present,15.0,15.0,kWh,period_snapshot",
        "ND-2026-0204,2026-12-19,2026-12-19T10:00:00Z,CELL-FL-02,P-001,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0205,2026-12-19,2026-12-19T10:00:00Z,CELL-FL-02,P-001,medical_medication,need_present,2.0,2.0,dose_unit,period_snapshot",
        "ND-2026-0211,2026-12-19,2026-12-19T10:05:00Z,CELL-FL-02,P-002,water,need_present,20.0,20.0,L,period_snapshot",
        "ND-2026-0212,2026-12-19,2026-12-19T10:05:00Z,CELL-FL-02,P-002,food,need_present,2500.0,2500.0,kcal,period_snapshot",
        "ND-2026-0213,2026-12-19,2026-12-19T10:05:00Z,CELL-FL-02,P-002,energy_heat,need_present,15.0,15.0,kWh,period_snapshot",
        "ND-2026-0214,2026-12-19,2026-12-19T10:05:00Z,CELL-FL-02,P-002,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0215,2026-12-19,2026-12-19T10:05:00Z,CELL-FL-02,P-002,medical_medication,no_need_confirmed,0.0,0.0,dose_unit,period_snapshot",
    ]) + "\n"


if __name__ == "__main__":
    ok_lock, sha = verify_immutable_core_lock()
    assert ok_lock, f"Нарушен SHA-256 ядра: {sha}"
    rep_em, em_rows = validate_csv_strict_v33("energy_meters_v33", make_clean_v33_energy_meters_csv(), build_energy_meters_schema_v33())
    assert rep_em.ok, f"energy_meters_v33 error: {rep_em.errors}"
    em_eval = evaluate_energy_meters_v33(em_rows, expected_ambient_c_by_period={"2026-12-18": 25.0})
    assert em_eval["status"] == "PASS"

    rep_tr, tr_rows = validate_csv_strict_v33("transfer_events", make_clean_v33_transfer_events_csv(), build_transfer_events_schema_v33())
    assert rep_tr.ok, f"transfer_events error: {rep_tr.errors}"
    rep_n, n_rows = validate_csv_strict_v33("needs_profiles_v33", make_clean_v33_needs_with_weekly_and_transfer_csv(), build_needs_profiles_schema_v33())
    assert rep_n.ok, f"needs_profiles_v33 error: {rep_n.errors}"
    phi = compute_non_compensatory_phi_v33(
        n_rows,
        expected_participants_by_cell={"CELL-FL-01": ("P-001",), "CELL-FL-02": ("P-002",)},
        expected_periods=("2026-12-18", "2026-12-19"),
        transfer_events=tr_rows,
    )
    assert phi["status"] == "PASS" and phi["phi_I_min"] == 1.0 and phi["transfers_applied"] == 1
    print(f"VALIDATOR v3.3 SMOKE PASS | Auto-Carnot exergy={em_eval['total_e_net_ex_kwh']:.1f} kWh_ex (λ_w={em_eval['weighted_lambda_q']:.4f}) | phi_I_min={phi['phi_I_min']} (weekly+transfer OK) | Core SHA-256={sha} [LOCKED]")
