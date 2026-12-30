"""
qbit_s123_pilot_validator_v3_2.py
Боевая read-only измерительная оболочка QBit🌐 v3.2 (S-1 ❤️ / S-2 🧠 / S-3 🌐)
поверх неизменяемого эталонного ядра QBit_v1_5_verified_RU.py (SHA-256 lock, 0 байт изменений).

Закрывает все 28 дефектов и ловушек, выявленных в четырёх кругах перекрёстного аудита:
  - Единая 4-статусная терминология во всех слоях: PASS / DEFICIT / INCOMPLETE / INVALID
    (вспомогательные флаги ogas_audit_required, buffer_draw, overload_warning, fisher_drift_warning
    не являются пятым статусом и никогда не подменяют отказ).
  - Слой S-3 🌐 (физические пределы и воспроизводимость):
      * Эндогенная норма обязательного ремонта E_maint_req из паспорта/мощности и физического
        пола износа (исключает Закон Гудхарта: 0 ремонта -> R_maint = 0.0 DEFICIT, δ=0 -> INVALID);
      * Точный баланс фондов ΔK с полным физическим износом (без двойного счёта ремонт_деньгами)
        и жёстким тождеством «запас — поток» |(K_added + K_restored - K_wear_total - K_retired) - (K_end - K_start)| <= tol;
      * Эксергия Карно λ(T, T0) для тепла (40°C / 25°C -> 0.0479, 90°C / 25°C -> 0.1790);
      * Двухуровневый ОГАС: самопетли, общий meter_id и вакуум 0 -> + отклоняются на входе CSV (INVALID),
        а расхождение двух реальных счётчиков (1000 -> 1130) сохраняется в журнале с флагом
        ogas_audit_required=True и статусом S-3 = INVALID;
      * 2-й закон на energy_meters: при e_gross > 0 строго e_self > 0 (0 / 0 — явный простой);
      * Ежегодный внешний контроль цепного индекса Фишера I_r против прямого индекса 0 -> T.
  - Слой S-2 🧠 (добровольная организация и смены):
      * Раздельный контроль Tier 1 (>= 1.0) И Tier 1.5 (>= 0.45 выживание / >= 0.99 снятие кризиса);
      * Полное удаление лазейки fail_closed_missing=False;
      * Сохранение реальной переработки (> 1.0) в psi_vec_raw + флаг overload_warning.
  - Слой S-1 ❤️ (реальная обеспеченность человека):
      * Ежедневное подокно period_id (YYYY-MM-DD, строгое совпадение с датой timestamp_utc без ±5 мин) —
        лечит сдвиг на 1 секунду и блокирует маскировку засухи внутри 28-дневного цикла Хроноса;
      * Поячеечный реестр expected_participants_by_cell + запрет присутствия одного участника
        в двух ячейках в один день (INVALID);
      * Неснимаемое биологическое ядро (water, food, energy_heat, housing): need_qty > 0 строго;
      * Медицинские подкатегории: need_qty == 0 допустимо ТОЛЬКО при need_status='no_need_confirmed'
        и delivered_qty == 0.0;
      * Разделение DEFICIT (измеренная нехватка) и INCOMPLETE (пропущенный день/участник/категория).
  - Входной шлюз и анти-обход (единые стражи для CSV и прямых вызовов):
      * Запрет дублирующихся колонок CSV до csv.DictReader + снятие UTF-8 BOM (\ufeff);
      * Запрет невидимых/zero-width символов (U+200B и др.), кириллических омоглифов (re.ASCII)
        и арабских цифр (P-٠٠١);
      * Строгие физические границы без допуска ±EPS на сырых замерах (-5e-13 и 1+5e-13 -> INVALID);
      * Глобальный бан bool (isinstance(x, bool)) во всех числовых проверках;
      * В evaluate_three_layer_verdict_v32(): проверка точных тегов layer (S-3, S-2, S-1)
        и перекрёстная сверка флагов passed / sustainable / core_lock_ok / ogas_audit_required.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import csv
import hashlib
import importlib.util
import io
import json
import math
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import numpy as np

CORE_PATH = "QBit_v1_5_verified_RU.py"
EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
EPS = 1e-12


class LayerStatus(str, Enum):
    PASS = "PASS"
    DEFICIT = "DEFICIT"
    INCOMPLETE = "INCOMPLETE"
    INVALID = "INVALID"


# =============================================================================
# 1. СТРОГИЕ СТРАЖИ ГИГИЕНЫ ДАННЫХ (ASCII, ZERO-WIDTH, BOOL, UTC, ДАТЫ)
# =============================================================================

_ASCII_CELL_RE = re.compile(r"^[A-Z0-9_-]{3,32}$", re.ASCII)
_ASCII_PARTICIPANT_RE = re.compile(r"^P-[0-9]{3,5}$", re.ASCII)
_ASCII_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)
_ASCII_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", re.ASCII)
_ASCII_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,32}$", re.ASCII)

_FORBIDDEN_INVISIBLE_CHARS = frozenset({
    "\u200b", "\u200c", "\u200d", "\u200e", "\u200f",
    "\ufeff", "\u2060", "\u00a0", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
})


def _has_forbidden_chars(s: str) -> bool:
    if not isinstance(s, str):
        return True
    for ch in s:
        if ch in _FORBIDDEN_INVISIBLE_CHARS or ord(ch) < 32 or ord(ch) == 127:
            return True
    return False


def _strict_float(val: Any) -> Tuple[bool, float]:
    """Строгий парсер числа с баном bool, None, NaN, inf."""
    if isinstance(val, bool) or val is None:
        return False, float("nan")
    if isinstance(val, (int, float)):
        f = float(val)
        return math.isfinite(f), f
    if isinstance(val, str):
        if _has_forbidden_chars(val):
            return False, float("nan")
        try:
            f = float(val.strip())
            return math.isfinite(f), f
        except ValueError:
            return False, float("nan")
    return False, float("nan")


def _validate_utc_iso(ts: Any) -> Tuple[bool, Optional[datetime]]:
    if not isinstance(ts, str) or _has_forbidden_chars(ts):
        return False, None
    if not _ASCII_UTC_RE.fullmatch(ts):
        return False, None
    try:
        return True, datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False, None


def _validate_daily_period_id(period_id: Any, ts_utc: Any) -> Tuple[bool, str]:
    """Строгое совпадение календарного дня period_id (YYYY-MM-DD) с датой UTC (без ±5 мин)."""
    if not isinstance(period_id, str) or _has_forbidden_chars(period_id):
        return False, "некорректный period_id (пустой или невидимые символы)"
    if not _ASCII_DATE_RE.fullmatch(period_id):
        return False, f"period_id='{period_id}' должен иметь строго ASCII-формат YYYY-MM-DD"
    try:
        datetime.strptime(period_id, "%Y-%m-%d")
    except ValueError:
        return False, f"невозможная календарная дата period_id='{period_id}'"
    ok_ts, _ = _validate_utc_iso(ts_utc)
    if not ok_ts:
        return False, f"некорректный timestamp_utc='{ts_utc}'"
    if ts_utc[:10] != period_id:
        return False, f"timestamp_utc='{ts_utc}' выходит за календарные сутки period_id='{period_id}'"
    return True, ""


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_immutable_core_lock(core_path: str = CORE_PATH, expected_sha: str = EXPECTED_CORE_SHA256) -> Tuple[bool, str]:
    actual = sha256_file(core_path)
    return (actual == expected_sha), actual


def load_core_module(core_path: str = CORE_PATH):
    spec = importlib.util.spec_from_file_location("qbit_v15_core_v32", core_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# =============================================================================
# 2. КАНОНИЧЕСКИЕ КАТЕГОРИИ S-1 ❤️ И СХЕМЫ v3.2
# =============================================================================

IRREDUCIBLE_LIFE_CATEGORIES: Tuple[str, ...] = (
    "water",
    "food",
    "energy_heat",
    "housing",
)

EVENT_MEDICAL_CATEGORIES: Tuple[str, ...] = (
    "medical_consultation",
    "medical_medication",
    "medical_emergency",
    "medical_procedure",
)

CANONICAL_UNIT_BY_CATEGORY_V32: Dict[str, str] = {
    "water": "L",
    "food": "kcal",
    "energy_heat": "kWh",
    "housing": "m2_day",
    "medical_consultation": "visit_eq",
    "medical_medication": "dose_unit",
    "medical_emergency": "emergency_case",
    "medical_procedure": "procedure_unit",
}

CORE_MANDATORY_CATEGORIES_V32: Tuple[str, ...] = (
    "water",
    "food",
    "energy_heat",
    "housing",
    "medical_consultation",
    "medical_medication",
)

VALID_NEED_STATUSES = ("need_present", "no_need_confirmed")


def build_needs_profiles_schema_v32() -> Dict[str, Any]:
    """Строгая JSON-схема S-1 v3.2: period_id, need_status, ASCII-коды, 1 категория = 1 единица."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-1 Non-Compensatory Basic Needs Profile Record (v3.2)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "cell_id",
            "participant_pseudonym", "category", "need_status",
            "need_qty", "delivered_qty", "unit", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^ND-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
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


def build_labor_shifts_schema_v32() -> Dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-2 Qualified Labor Shifts Record (v3.2)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "cell_id",
            "node_id", "tier", "planned_qualified_shifts", "actual_qualified_shifts",
            "unit", "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^LB-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "cell_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,32}$"},
            "node_id": {"type": "string", "minLength": 2},
            "tier": {"type": "number", "enum": [1.0, 1.5, 2.0]},
            "planned_qualified_shifts": {"type": "number", "exclusiveMinimum": 0.0},
            "actual_qualified_shifts": {"type": "number", "minimum": 0.0},
            "unit": {"type": "string", "const": "shift_eq"},
            "record_kind": {"type": "string", "const": "measurement"},
        },
    }


# =============================================================================
# 3. СТРОГИЙ CSV-ВАЛИДАТОР v3.2 (ЗАПРЕТ ДУБЛЕЙ КОЛОНОК, BOM, RE.ASCII, БЕЗ ±EPS)
# =============================================================================

@dataclass(frozen=True)
class TableValidationReportV32:
    table_name: str
    schema_file: str
    csv_file: str
    total_rows: int
    valid_rows: int
    duplicate_logical_keys: Tuple[str, ...]
    errors: Tuple[str, ...]

    @property
    def ok(self) -> bool:
        return (len(self.errors) == 0) and (len(self.duplicate_logical_keys) == 0) and (self.total_rows > 0)


def _cast_csv_row_v32(raw_row: Dict[str, str], schema: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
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
            errs.append(f"поле '{k}' содержит невидимые/управляющие символы (FAIL-CLOSED)")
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
        elif pt == "integer":
            if (not raw_s) or ("." in raw_s) or (not re.fullmatch(r"^-?[0-9]+$", raw_s, re.ASCII)):
                errs.append(f"'{k}': ожидалось целое ASCII-число, получено '{raw_s}'")
                out[k] = raw_s
            else:
                out[k] = int(raw_s)
        else:
            out[k] = raw_s
    return out, errs


def _validate_obj_strict_v32(obj: Dict[str, Any], schema: Dict[str, Any]) -> List[str]:
    """Строгие границы БЕЗ ±EPS люфта на сырых измерениях + re.ASCII на всех pattern."""
    errs: List[str] = []
    props = schema.get("properties", {})
    for rf in schema.get("required", []):
        if rf not in obj or obj[rf] == "":
            errs.append(f"отсутствует обязательное поле '{rf}'")
    if schema.get("additionalProperties") is False:
        extra = set(obj.keys()) - set(props.keys())
        if extra:
            errs.append(f"запрещённые лишние поля: {sorted(extra)}")
    for k, val in obj.items():
        if k not in props:
            continue
        sp = props[k]
        pt = sp.get("type")
        if pt == "string":
            if not isinstance(val, str) or _has_forbidden_chars(val):
                errs.append(f"'{k}': некорректная строка")
                continue
        elif pt == "number":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
        elif pt == "integer":
            if isinstance(val, bool) or not isinstance(val, int):
                continue

        if "const" in sp and val != sp["const"]:
            errs.append(f"'{k}': ожидалось '{sp['const']}', получено '{val}'")
        if "enum" in sp and val not in sp["enum"]:
            errs.append(f"'{k}': значение '{val}' вне enum")
        if isinstance(val, str):
            if "minLength" in sp and len(val) < sp["minLength"]:
                errs.append(f"'{k}': длина < {sp['minLength']}")
            if "pattern" in sp and not re.fullmatch(sp["pattern"], val, re.ASCII):
                errs.append(f"'{k}': '{val}' нарушает строгий ASCII-шаблон {sp['pattern']}")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if not math.isfinite(val):
                errs.append(f"'{k}': не конечное значение")
                continue
            # Строгие физические пределы на сырых измерениях БЕЗ ±EPS поблажек!
            if "minimum" in sp and val < sp["minimum"]:
                errs.append(f"'{k}': {val} < minimum {sp['minimum']}")
            if "exclusiveMinimum" in sp and val <= sp["exclusiveMinimum"]:
                errs.append(f"'{k}': {val} <= exclusiveMinimum {sp['exclusiveMinimum']}")
            if "maximum" in sp and val > sp["maximum"]:
                errs.append(f"'{k}': {val} > maximum {sp['maximum']}")
            if "exclusiveMaximum" in sp and val >= sp["exclusiveMaximum"]:
                errs.append(f"'{k}': {val} >= exclusiveMaximum {sp['exclusiveMaximum']}")
    return errs


def _logical_key_v32(table_name: str, obj: Dict[str, Any]) -> Optional[Tuple[str, ...]]:
    if table_name == "needs_profiles":
        return (
            str(obj.get("cell_id", "")),
            str(obj.get("period_id", obj.get("timestamp_utc", ""))),
            str(obj.get("participant_pseudonym", "")),
            str(obj.get("category", "")),
        )
    if table_name == "labor_shifts":
        return (
            str(obj.get("cell_id", "")),
            str(obj.get("period_id", obj.get("timestamp_utc", ""))),
            str(obj.get("node_id", "")),
        )
    if table_name == "energy_meters":
        return (
            str(obj.get("cell_id", "")),
            str(obj.get("node_id", "")),
            str(obj.get("meter_id", "")),
            str(obj.get("timestamp_utc", "")),
        )
    if table_name == "ogas_boundary_flows":
        return (
            str(obj.get("sender_id", "")),
            str(obj.get("receiver_id", "")),
            str(obj.get("sender_meter_id", "")),
            str(obj.get("receiver_meter_id", "")),
            str(obj.get("timestamp_utc", "")),
        )
    if table_name == "lca_projects":
        return (str(obj.get("project_id", "")), str(obj.get("timestamp_utc", "")))
    return None


def validate_csv_strict_v32(
    table_name: str,
    csv_text: str,
    schema: Dict[str, Any],
    csv_file: str = "<memory>",
    schema_file: str = "<schema>",
    canonical_units: Optional[Dict[str, str]] = None,
) -> Tuple[TableValidationReportV32, List[Dict[str, Any]]]:
    """
    Строгий fail-closed входной шлюз CSV v3.2:
      - Снимает ведущий UTF-8 BOM (\ufeff) от Excel;
      - Проверяет уникальность имён заголовков ДО csv.DictReader (закрывает дубль колонок!);
      - Проверяет re.ASCII, запрещает невидимые символы (U+200B и т.п.) и омоглифы cell_id;
      - Проверяет строгие физические пределы без ±EPS люфта;
      - Для needs_profiles: запрещает need_qty == 0 для биологических категорий и требует
        need_status == 'no_need_confirmed' + delivered_qty == 0 для нулевых медкатегорий;
      - Для energy_meters: 1-й закон (e_self <= e_gross) и 2-й закон (при e_gross > 0 строго e_self > 0);
      - Для ogas_boundary_flows: структурно отклоняет самопетли (sender == receiver),
        общий прибор (sender_meter == receiver_meter) и «вакуумную энергию» (sent == 0, received > 0).
    """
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
        return TableValidationReportV32(table_name, schema_file, csv_file, 0, 0, (), ("пустые или невидимые символы в заголовке CSV",)), []
    if len(headers) != len(set(headers)):
        seen_h, dups_h = set(), []
        for h in headers:
            if h in seen_h:
                dups_h.append(h)
            seen_h.add(h)
        return TableValidationReportV32(
            table_name, schema_file, csv_file, 0, 0, (),
            (f"дублирующиеся колонки в заголовке CSV: {sorted(set(dups_h))} (FAIL-CLOSED)",),
        ), []

    missing_cols = set(schema.get("required", [])) - set(headers)
    if missing_cols:
        return TableValidationReportV32(
            table_name, schema_file, csv_file, 0, 0, (),
            (f"отсутствуют обязательные колонки: {sorted(missing_cols)}",),
        ), []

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
        obj, ce = _cast_csv_row_v32(raw_dict, schema)
        row_errs = ce + _validate_obj_strict_v32(obj, schema)

        rid = str(obj.get("source_record_id", ""))
        if rid in seen_ids:
            row_errs.append(f"дубль source_record_id='{rid}'")
        seen_ids.add(rid)

        if "cell_id" in obj and obj["cell_id"] and not _ASCII_CELL_RE.fullmatch(str(obj["cell_id"])):
            row_errs.append(f"cell_id='{obj['cell_id']}' нарушает строгий ASCII-формат (защита от омоглифов)")

        ts = obj.get("timestamp_utc", "")
        ok_ts, _ = _validate_utc_iso(ts)
        if not ok_ts:
            row_errs.append(f"некорректный timestamp_utc='{ts}'")
        elif "period_id" in obj:
            ok_p, p_msg = _validate_daily_period_id(obj["period_id"], ts)
            if not ok_p:
                row_errs.append(p_msg)

        if table_name == "energy_meters" and not ce:
            eg = float(obj["e_gross_kwh"])
            es = float(obj["e_self_kwh"])
            if es > eg:
                row_errs.append("нарушение 1-го закона: e_self_kwh > e_gross_kwh")
            elif eg > 0.0 and es <= 0.0:
                row_errs.append("нарушение 2-го закона: e_self_kwh == 0 при e_gross_kwh > 0 (EROI = inf)")

        if table_name == "ogas_boundary_flows" and not ce:
            if str(obj.get("sender_id", "")) == str(obj.get("receiver_id", "")):
                row_errs.append("самопетля ОГАС: sender_id == receiver_id (нет стыка двух узлов)")
            if str(obj.get("sender_meter_id", "")) == str(obj.get("receiver_meter_id", "")):
                row_errs.append("общий счётчик ОГАС: sender_meter_id == receiver_meter_id (нет двух приборов)")
            sv = float(obj["sent_value"])
            rv = float(obj["received_value"])
            if sv == 0.0 and rv > 0.0:
                row_errs.append("вакуумный поток ОГАС: sent_value == 0 при received_value > 0 (отказ на входе)")

        if table_name == "needs_profiles" and not ce:
            cat = str(obj.get("category", ""))
            unit = str(obj.get("unit", ""))
            if cat == "medical":
                row_errs.append("грубая категория 'medical' запрещена в v3.2")
            elif cat in unit_map and unit != unit_map[cat]:
                row_errs.append(f"единица '{unit}' != канонической '{unit_map[cat]}' для '{cat}'")
            nq = float(obj["need_qty"]) if isinstance(obj.get("need_qty"), (int, float)) else -1.0
            dq = float(obj["delivered_qty"]) if isinstance(obj.get("delivered_qty"), (int, float)) else -1.0
            ns = str(obj.get("need_status", "need_present"))
            if cat in IRREDUCIBLE_LIFE_CATEGORIES:
                if nq <= 0.0 or ns != "need_present":
                    row_errs.append(f"биологическая категория '{cat}' обязана иметь need_qty > 0 и need_status='need_present'")
            elif cat in EVENT_MEDICAL_CATEGORIES:
                if ns == "no_need_confirmed":
                    if nq != 0.0 or dq != 0.0:
                        row_errs.append(f"при no_need_confirmed в '{cat}' требуется need_qty == 0 и delivered_qty == 0")
                elif ns == "need_present":
                    if nq <= 0.0:
                        row_errs.append(f"при need_present в '{cat}' требуется need_qty > 0")

        lkey = _logical_key_v32(table_name, obj)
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
        errors.append("CSV содержит только заголовок без строк (FAIL-CLOSED)")

    rep = TableValidationReportV32(
        table_name=table_name, schema_file=schema_file, csv_file=csv_file,
        total_rows=total, valid_rows=len(valid_rows),
        duplicate_logical_keys=tuple(dup_keys), errors=tuple(errors),
    )
    return rep, ([] if not rep.ok else valid_rows)


# =============================================================================
# 4. СЛОЙ S-3 🌐: ЭКСЕРГИЯ КАРНО, ОГАС, ЭНДОГЕННОЕ ΔE/R_maint, ΔK/R_K И ФИШЕР
# =============================================================================

def compute_carnot_exergy_factor(
    carrier_type: str,
    temp_c: Optional[float] = None,
    t_ambient_c: float = 25.0,
) -> Tuple[bool, float, str]:
    """
    Вычисляет физический фактор эксергетического качества λ из 2-го закона термодинамики:
      - electricity / mechanical -> 1.0
      - heat -> λ = 1 - (T0 + 273.15) / (T + 273.15), строго при T > T0 (не свободное поле!).
    """
    if carrier_type in ("electricity", "mechanical"):
        return True, 1.0, "ok"
    if carrier_type == "heat":
        ok_t, t_val = _strict_float(temp_c)
        ok_t0, t0_val = _strict_float(t_ambient_c)
        if (not ok_t) or (not ok_t0):
            return False, float("nan"), "некорректная температура теплоносителя или среды"
        t_k = t_val + 273.15
        t0_k = t0_val + 273.15
        if t0_k <= 0.0 or t_k <= t0_k:
            return False, float("nan"), f"нарушение 2-го закона: T={t_val}°C <= T0={t0_val}°C"
        lam = 1.0 - (t0_k / t_k)
        return True, lam, "ok"
    return False, float("nan"), f"неизвестный энергоноситель '{carrier_type}'"


def evaluate_ogas_flows_v32(
    ogas_rows: Sequence[Dict[str, Any]],
    tolerance_rate: float = 0.02,
) -> Dict[str, Any]:
    """
    Физический гейт стыков ОГАС (S-3 🌐):
      - Структурно невозможные строки (самопетля, общий прибор, вакуум 0 -> +, bool, дубль) -> INVALID;
      - Расхождение двух настоящих приборов сверх допуска (напр. 1000 -> 1130) СОХРАНЯЕТСЯ
        в журнале audit_log, выставляет ogas_audit_required=True (и first_law_violation при recv > sent)
        и переводит слой в INVALID (истинный поток неизвестен, улика не стирается!).
    """
    rows = list(ogas_rows)
    if not rows:
        return {
            "status": LayerStatus.INCOMPLETE.value,
            "passed": False,
            "ogas_audit_required": False,
            "first_law_violation": False,
            "audit_log": [],
            "invalid_reasons": ["нет стыковых замеров ОГАС"],
        }

    audit_log: List[Dict[str, Any]] = []
    invalid_reasons: List[str] = []
    ogas_audit_required = False
    first_law_violation = False
    seen_keys: Set[Tuple[str, ...]] = set()

    for idx, r in enumerate(rows):
        s_id = str(r.get("sender_id", "")).strip()
        r_id = str(r.get("receiver_id", "")).strip()
        sm_id = str(r.get("sender_meter_id", "")).strip()
        rm_id = str(r.get("receiver_meter_id", "")).strip()
        ts = r.get("timestamp_utc", "")

        ok_ts, _ = _validate_utc_iso(ts)
        ok_sv, sv = _strict_float(r.get("sent_value"))
        ok_rv, rv = _strict_float(r.get("received_value"))
        ok_lr, lr = _strict_float(r.get("nominal_loss_rate"))

        if (not s_id) or (not r_id) or _has_forbidden_chars(s_id) or _has_forbidden_chars(r_id):
            invalid_reasons.append(f"строка #{idx}: некорректные sender_id/receiver_id")
            continue
        if (not _ASCII_CODE_RE.fullmatch(sm_id)) or (not _ASCII_CODE_RE.fullmatch(rm_id)):
            invalid_reasons.append(f"строка #{idx}: некорректные ASCII meter_id")
            continue
        if not ok_ts:
            invalid_reasons.append(f"строка #{idx}: некорректный timestamp_utc='{ts}'")
            continue
        if s_id == r_id:
            invalid_reasons.append(f"строка #{idx}: самопетля sender_id == receiver_id ('{s_id}')")
            continue
        if sm_id == rm_id:
            invalid_reasons.append(f"строка #{idx}: один прибор на обоих концах ('{sm_id}')")
            continue
        if (not ok_sv) or (not ok_rv) or (not ok_lr) or sv < 0.0 or rv < 0.0 or lr < 0.0 or lr >= 1.0:
            invalid_reasons.append(f"строка #{idx}: недопустимые sent/received/loss")
            continue
        if sv == 0.0 and rv > 0.0:
            invalid_reasons.append(f"строка #{idx}: вакуумный поток (sent=0, received={rv})")
            continue

        lkey = (s_id, r_id, sm_id, rm_id, ts)
        if lkey in seen_keys:
            invalid_reasons.append(f"строка #{idx}: дубль ключа ОГАС {lkey}")
            continue
        seen_keys.add(lkey)

        expected_recv = sv * (1.0 - lr)
        disc = rv - expected_recv
        rel_err = abs(disc) / max(expected_recv, 1e-9) if expected_recv > 0.0 else (0.0 if rv == 0.0 else float("inf"))
        exceeds_tol = rel_err > tolerance_rate + EPS
        is_1st_law_breach = rv > sv + EPS
        if exceeds_tol or is_1st_law_breach:
            ogas_audit_required = True
        if is_1st_law_breach:
            first_law_violation = True

        audit_log.append({
            "source_record_id": str(r.get("source_record_id", f"ROW-{idx}")),
            "timestamp_utc": ts,
            "sender_id": s_id,
            "receiver_id": r_id,
            "sent_value": round(sv, 4),
            "expected_received": round(expected_recv, 4),
            "received_value": round(rv, 4),
            "rel_err": round(rel_err, 6),
            "ogas_audit_required": exceeds_tol or is_1st_law_breach,
            "first_law_violation": is_1st_law_breach,
        })

    if invalid_reasons or ogas_audit_required:
        return {
            "status": LayerStatus.INVALID.value,
            "passed": False,
            "ogas_audit_required": ogas_audit_required,
            "first_law_violation": first_law_violation,
            "audit_log": audit_log,
            "invalid_reasons": invalid_reasons + (
                ["расхождение на стыке ОГАС сверх допуска (строка сохранена в журнале L3)"] if ogas_audit_required else []
            ),
        }

    return {
        "status": LayerStatus.PASS.value,
        "passed": True,
        "ogas_audit_required": False,
        "first_law_violation": False,
        "audit_log": audit_log,
        "invalid_reasons": [],
    }


def compute_endogenous_energy_maint_norm(
    capacity_series_kwh_cycle: Sequence[float],
    annual_depreciation_rate: float = 0.04,
    capex_productivity_ratio: float = 0.35,
    cycles_per_year: int = 13,
    min_physical_dep_annual: float = 0.01,
) -> Tuple[bool, float, str]:
    """
    Эндогенный расчёт обязательной энергии на поддержание энергобазы (2-й закон):
      E_maint(t) = K(t) * delta_cycle / (capex_productivity_ratio / cycles_per_year)
    Исключает подмену знаменателя произвольным E_maint_req = 0.01 из отчёта!
    """
    caps = list(capacity_series_kwh_cycle)
    if not caps:
        return False, float("nan"), "пустой ряд мощностей capacity_series"
    ok_d, dep_yr = _strict_float(annual_depreciation_rate)
    ok_p, prod = _strict_float(capex_productivity_ratio)
    ok_m, min_d = _strict_float(min_physical_dep_annual)
    if (not ok_d) or (not ok_p) or (not ok_m) or isinstance(cycles_per_year, bool) or cycles_per_year <= 0:
        return False, float("nan"), "некорректные параметры физического износа"
    if dep_yr < min_d or dep_yr >= 1.0:
        return False, float("nan"), f"нарушение 2-го закона: annual_depreciation_rate={dep_yr} < физического пола {min_d}"
    if prod <= 0.0:
        return False, float("nan"), "capex_productivity_ratio должен быть > 0"

    dep_cycle = 1.0 - ((1.0 - dep_yr) ** (1.0 / float(cycles_per_year)))
    eff_per_kwh = prod / float(cycles_per_year)
    total_maint_kwh = 0.0
    for k_raw in caps:
        ok_k, k_val = _strict_float(k_raw)
        if (not ok_k) or k_val <= 0.0:
            return False, float("nan"), f"некорректная мощность в ряду: {k_raw}"
        total_maint_kwh += (k_val * dep_cycle) / eff_per_kwh
    return True, total_maint_kwh, "ok"


def audit_energy_reproduction_v32(
    e_gross_inflow: float,
    e_self_needs: float,
    e_losses: float,
    e_c1_required: float,
    e_useful_delivered: float,
    e_reinv_actual: float,
    e_maint_required_endog: float,
    e_ext_leak: float = 0.0,
    buffer_draw_used: float = 0.0,
) -> Dict[str, Any]:
    """
    Неподверженный Закону Гудхарта аудит энергетического воспроизводства S-3 🌐 (v3.2):
      - Запрещает bool, отрицательные значения и нулевой износ (e_maint_required_endog <= 0 -> INVALID);
      - Проверяет 1-й закон: e_useful_delivered + e_reinv_actual + e_ext_leak <= e_net + buffer_draw_used;
      - Требует ОДНОВРЕМЕННО:
          1) e_useful_delivered >= e_c1_required (энергия реально дошла до Контура I);
          2) R_E_maint = e_reinv_actual / e_maint_required_endog >= 1.0 (фактический ремонт >= нормы);
          3) R_E_tech = e_net / (e_self_needs + e_losses + e_maint_required_endog) > 1.0;
          4) buffer_draw_used == 0.0 (иначе DEFICIT с флагом buffer_draw=True).
      - ΔE_phys выводится как диагностика, но сама по себе не выдаёт PASS (у долга ΔE > 0 при R_maint = 0.688!).
    """
    raw_vals = (
        e_gross_inflow, e_self_needs, e_losses, e_c1_required,
        e_useful_delivered, e_reinv_actual, e_maint_required_endog, e_ext_leak, buffer_draw_used,
    )
    parsed = []
    for v in raw_vals:
        ok, fv = _strict_float(v)
        if not ok:
            return {
                "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
                "R_E_maint": 0.0, "R_E_tech": 0.0, "delta_E_phys": float("nan"),
                "buffer_draw": False, "reasons": ["некорректные или булевы числовые входы (INVALID)"],
            }
        parsed.append(fv)

    eg, es, el, ec1, euse, ereinv, emaint, eleak, bdraw = parsed
    invalid_reasons: List[str] = []
    if eg <= 0.0 or ec1 <= 0.0:
        invalid_reasons.append("e_gross_inflow и e_c1_required должны быть строго > 0")
    if any(x < 0.0 for x in (es, el, euse, ereinv, eleak, bdraw)):
        invalid_reasons.append("отрицательные физические потоки энергии недопустимы")
    if es <= 0.0:
        invalid_reasons.append("нарушение 2-го закона: e_self_needs <= 0 при e_gross > 0")
    if emaint <= 0.0:
        invalid_reasons.append("нарушение 2-го закона: эндогенная норма ремонта e_maint_required_endog <= 0")

    e_net = eg - es - el
    if (not invalid_reasons) and (euse + ereinv + eleak) > (e_net + bdraw + 1e-3):
        invalid_reasons.append("нарушение 1-го закона: распределено больше чистой энергии, чем доступно")

    if invalid_reasons:
        return {
            "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
            "R_E_maint": 0.0, "R_E_tech": 0.0, "delta_E_phys": float("nan"),
            "buffer_draw": bdraw > 0.0, "reasons": invalid_reasons,
        }

    if e_net <= 0.0:
        return {
            "status": LayerStatus.DEFICIT.value, "sustainable": False, "passed": False,
            "R_E_maint": 0.0, "R_E_tech": 0.0, "delta_E_phys": round(e_net - ec1 - emaint - eleak, 2),
            "buffer_draw": bdraw > 0.0, "reasons": ["энергетическая воронка (e_net <= 0)"],
        }

    r_maint = ereinv / emaint
    r_tech = e_net / (es + el + emaint)
    delta_e = e_net - ec1 - emaint - eleak

    deficit_reasons: List[str] = []
    if euse < ec1 - 1e-3:
        deficit_reasons.append(f"contour_I: полезная энергия людям ({euse:.1f}) < нормы Контура I ({ec1:.1f})")
    if r_maint < 1.0 - EPS:
        deficit_reasons.append(f"недоремонт энергобазы: R_E_maint={r_maint:.3f} < 1.000")
    if r_tech <= 1.0 + EPS:
        deficit_reasons.append(f"технологический порог не пройден: R_E_tech={r_tech:.3f} <= 1.000")
    if bdraw > 1e-9:
        deficit_reasons.append(f"проедание резервного запаса (buffer_draw={bdraw:.2f})")

    ok = len(deficit_reasons) == 0
    return {
        "status": (LayerStatus.PASS if ok else LayerStatus.DEFICIT).value,
        "sustainable": ok,
        "passed": ok,
        "e_net_available": round(e_net, 2),
        "R_E_maint": round(r_maint, 4),
        "R_E_tech": round(r_tech, 4),
        "delta_E_phys": round(delta_e, 2),
        "buffer_draw": bdraw > 1e-9,
        "reasons": deficit_reasons if deficit_reasons else ["энергетическое воспроизводство и Контур I обеспечены"],
    }


def audit_capital_reproduction_v32(
    k_start: float,
    k_end: float,
    k_added: float,
    k_restored_paid: float,
    k_wear_written_off: float,
    k_retired: float = 0.0,
    k_wear_scheduled: float = 0.0,
    warehouse_delta_mod: float = 0.0,
    warehouse_delta_rot: float = 0.0,
    balance_tol: float = 1e-2,
) -> Dict[str, Any]:
    """
    Честный аудит воспроизводства основных фондов S-3 🌐 (без двойного счёта ремонт_деньгами):
      k_wear_total = k_wear_written_off + k_restored_paid + k_wear_scheduled
      Тождество «запас — поток»:
        (k_added + k_restored_paid - k_wear_total - k_retired) == (k_end - k_start)
      Запрещает нулевой износ при k_start > 0 (-> INVALID) и отделяет складскую энтропию δ_mod/δ_rot.
    """
    raw = (k_start, k_end, k_added, k_restored_paid, k_wear_written_off, k_retired, k_wear_scheduled, warehouse_delta_mod, warehouse_delta_rot)
    parsed = []
    for v in raw:
        ok, fv = _strict_float(v)
        if (not ok) or fv < 0.0:
            return {
                "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
                "delta_K": float("nan"), "reproduction_ratio_K": 0.0,
                "reasons": ["некорректные, булевы или отрицательные параметры фондов"],
            }
        parsed.append(fv)

    ks, ke, ka, kr, kw_off, kret, kw_sch, dmod, drot = parsed
    k_wear_total = kw_off + kr + kw_sch
    k_in = ka + kr
    k_out = k_wear_total + kret

    if ks > 0.0 and k_out <= 0.0:
        return {
            "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
            "delta_K": round(ke - ks, 2), "reproduction_ratio_K": 0.0,
            "reasons": ["нарушение 2-го закона: нулевой износ при ненулевых работающих фондах (k_start > 0)"],
        }

    delta_k_flow = k_in - k_out
    delta_k_stock = ke - ks
    identity_err = abs(delta_k_flow - delta_k_stock)
    if identity_err > balance_tol:
        return {
            "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
            "delta_K": round(delta_k_stock, 2), "reproduction_ratio_K": 0.0,
            "identity_err": round(identity_err, 4),
            "reasons": [f"нарушено тождество «запас — поток» (ошибка={identity_err:.4f}, возможен двойной счёт ремонта!)"],
        }

    rk = k_in / k_out if k_out > 0.0 else 0.0
    ok = (delta_k_stock >= -1e-6) and (rk >= 1.0 - EPS)
    return {
        "status": (LayerStatus.PASS if ok else LayerStatus.DEFICIT).value,
        "sustainable": ok,
        "passed": ok,
        "delta_K": round(delta_k_stock, 2),
        "k_wear_total": round(k_wear_total, 4),
        "reproduction_ratio_K": round(rk, 3),
        "identity_err": round(identity_err, 6),
        "warehouse_entropy_mod": round(dmod, 2),
        "warehouse_entropy_rot": round(drot, 2),
        "reasons": ["фонды воспроизводятся (ΔK >= 0, R_K >= 1)"] if ok else [f"проедание основных фондов (ΔK={delta_k_stock:+.2f}, R_K={rk:.3f})"],
    }


def audit_fisher_chain_drift_v32(
    p_hist: Mapping[str, Sequence[float]],
    q_hist: Mapping[str, Sequence[float]],
    chained_i_r: float,
    drift_warning_tol: float = 0.02,
) -> Dict[str, Any]:
    """Внешний ежегодный датчик сверки цепного I_r ядра с прямым индексом Фишера 0 -> T."""
    ok_i, ir_val = _strict_float(chained_i_r)
    if (not ok_i) or ir_val <= 0.0 or not p_hist or not q_hist:
        return {"valid": False, "direct_fisher": float("nan"), "rel_drift": float("nan"), "fisher_drift_warning": True}
    nL = dL = nP = dP = 0.0
    for c in p_hist:
        if len(p_hist[c]) < 2 or len(q_hist[c]) < 2:
            return {"valid": False, "direct_fisher": float("nan"), "rel_drift": float("nan"), "fisher_drift_warning": True}
        p0, pT = float(p_hist[c][0]), float(p_hist[c][-1])
        q0, qT = float(q_hist[c][0]), float(q_hist[c][-1])
        nL += pT * q0; dL += p0 * q0; nP += pT * qT; dP += p0 * qT
    if dL <= 0.0 or dP <= 0.0:
        return {"valid": False, "direct_fisher": float("nan"), "rel_drift": float("nan"), "fisher_drift_warning": True}
    i_direct = math.sqrt((nL / dL) * (nP / dP))
    rel_drift = (ir_val / i_direct) - 1.0
    return {
        "valid": True,
        "chained_i_r": round(ir_val, 6),
        "direct_fisher": round(i_direct, 6),
        "rel_drift_pct": round(rel_drift * 100.0, 4),
        "fisher_drift_warning": abs(rel_drift) > drift_warning_tol,
    }


def evaluate_s3_physical_layer_v32(
    core_lock_ok: bool,
    ogas_res: Dict[str, Any],
    energy_res: Dict[str, Any],
    capital_res: Dict[str, Any],
    fisher_res: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Сводная оценка слоя S-3 🌐: объединяет замок ядра, ОГАС, ΔE/R_maint и ΔK/R_K."""
    sub_statuses = [
        LayerStatus.PASS.value if core_lock_ok is True else LayerStatus.INVALID.value,
        str(ogas_res.get("status", LayerStatus.INVALID.value)),
        str(energy_res.get("status", LayerStatus.INVALID.value)),
        str(capital_res.get("status", LayerStatus.INVALID.value)),
    ]
    if any(s == LayerStatus.INVALID.value or s not in {x.value for x in LayerStatus} for s in sub_statuses):
        st = LayerStatus.INVALID.value
    elif any(s == LayerStatus.INCOMPLETE.value for s in sub_statuses):
        st = LayerStatus.INCOMPLETE.value
    elif any(s == LayerStatus.DEFICIT.value for s in sub_statuses):
        st = LayerStatus.DEFICIT.value
    else:
        st = LayerStatus.PASS.value

    passed = (st == LayerStatus.PASS.value)
    return {
        "layer": "S-3 🌐",
        "status": st,
        "passed": passed,
        "sustainable": passed,
        "core_lock_ok": bool(core_lock_ok is True),
        "ogas_audit_required": bool(ogas_res.get("ogas_audit_required", False)),
        "buffer_draw": bool(energy_res.get("buffer_draw", False)),
        "fisher_drift_warning": bool(fisher_res.get("fisher_drift_warning", False)) if fisher_res else False,
        "ogas": ogas_res,
        "energy": energy_res,
        "capital": capital_res,
    }


# =============================================================================
# 5. СЛОЙ S-2 🧠: НЕКОМПЕНСАТОРНЫЙ КОНТРОЛЬ СМЕН (TIER 1 + TIER 1.5, ALWAYS FAIL-CLOSED)
# =============================================================================

def compute_non_compensatory_psi_v32(
    node_names: Sequence[str],
    tiers: Sequence[float],
    c_machine: np.ndarray,
    shift_rows: Sequence[Dict[str, Any]],
    expected_periods: Optional[Iterable[str]] = None,
    tier15_survival_floor: float = 0.45,
    tier15_full_pass_floor: float = 0.99,
    overload_threshold: float = 1.15,
) -> Dict[str, Any]:
    """
    Боевой расчёт смен S-2 🧠 v3.2 (ВСЕГДА fail-closed, без выключателя):
      - Проверяет ASCII cell_id, строгое совпадение period_id и timestamp_utc, бан bool;
      - Запрещает дубли (cell_id, period_id, node_id), неизвестные узлы и подмену tier;
      - Контролирует И Tier 1 (>= 1.0), И Tier 1.5 (>= 0.45 выживание / >= 0.99 снятие кризиса);
      - Разделяет INCOMPLETE (нет узла/дня) и DEFICIT (измеренная нехватка смен);
      - Сохраняет реальную переработку (> 1.0) в psi_vec_raw + флаг overload_warning.
    """
    n = len(node_names)
    rows = list(shift_rows)
    idx_map = {name: i for i, name in enumerate(node_names)}
    invalid_reasons: List[str] = []
    dup_keys: List[str] = []

    exp_p_set: Optional[Set[str]] = None
    if expected_periods is not None:
        exp_p_list = [str(p).strip() for p in expected_periods]
        if not exp_p_list or any(not _ASCII_DATE_RE.fullmatch(p) for p in exp_p_list):
            invalid_reasons.append("некорректный expected_periods")
        exp_p_set = set(exp_p_list)

    if not rows:
        return {
            "layer": "S-2 🧠", "status": LayerStatus.INCOMPLETE.value, "passed": False,
            "psi_I_min_tier1": 0.0, "psi_I_min_tier15": 0.0, "tier15_survival_ok": False,
            "worst_node": "NONE", "missing_tier1_nodes": [node_names[i] for i, tr in enumerate(tiers) if abs(float(tr) - 1.0) < 1e-9],
            "missing_tier15_nodes": [node_names[i] for i, tr in enumerate(tiers) if abs(float(tr) - 1.5) < 1e-9],
            "missing_periods": sorted(exp_p_set) if exp_p_set else [],
            "overload_warning": False, "overloaded_nodes": [], "psi_vec_raw": np.zeros(n), "c_eff": np.zeros(n),
            "invalid_reasons": ["пустая таблица labor_shifts"],
        }

    slices: Dict[Tuple[str, str], Dict[str, float]] = {}
    seen_periods: Set[str] = set()

    for idx, r in enumerate(rows):
        cid = r.get("cell_id", "")
        pid = r.get("period_id", "")
        ts = r.get("timestamp_utc", "")
        nid = r.get("node_id", "")

        if not isinstance(cid, str) or not _ASCII_CELL_RE.fullmatch(cid):
            invalid_reasons.append(f"запись #{idx}: некорректный ASCII cell_id='{cid}'")
            continue
        ok_p, p_msg = _validate_daily_period_id(pid, ts)
        if not ok_p:
            invalid_reasons.append(f"запись #{idx}: {p_msg}")
            continue
        if not isinstance(nid, str) or _has_forbidden_chars(nid) or nid not in idx_map:
            invalid_reasons.append(f"запись #{idx}: неизвестный node_id='{nid}'")
            continue

        i_node = idx_map[nid]
        ok_t, r_tier = _strict_float(r.get("tier"))
        ok_pl, planned = _strict_float(r.get("planned_qualified_shifts"))
        ok_ac, actual = _strict_float(r.get("actual_qualified_shifts"))
        if (not ok_t) or (not ok_pl) or (not ok_ac):
            invalid_reasons.append(f"запись #{idx} ({nid}): нечисловые или булевы tier/shifts")
            continue
        if abs(r_tier - float(tiers[i_node])) > 1e-6:
            invalid_reasons.append(f"запись #{idx} ({nid}): подмена tier={r_tier} != {tiers[i_node]}")
            continue
        if planned <= 0.0 or actual < 0.0:
            invalid_reasons.append(f"запись #{idx} ({nid}): недопустимые смены {actual}/{planned}")
            continue

        skey = (cid, pid)
        by_node = slices.setdefault(skey, {})
        seen_periods.add(pid)
        ratio = actual / planned
        if nid in by_node:
            dup_str = f"{cid}|{pid}|{nid}"
            dup_keys.append(dup_str)
            invalid_reasons.append(f"дубль смены '{dup_str}' (FAIL-CLOSED)")
        else:
            by_node[nid] = ratio

    if invalid_reasons or dup_keys:
        return {
            "layer": "S-2 🧠", "status": LayerStatus.INVALID.value, "passed": False,
            "psi_I_min_tier1": 0.0, "psi_I_min_tier15": 0.0, "tier15_survival_ok": False,
            "worst_node": "INVALID", "missing_tier1_nodes": [], "missing_tier15_nodes": [],
            "missing_periods": [], "duplicate_keys": dup_keys,
            "overload_warning": False, "overloaded_nodes": [], "psi_vec_raw": np.zeros(n), "c_eff": np.zeros(n),
            "invalid_reasons": invalid_reasons,
        }

    t1_idx = [i for i, tr in enumerate(tiers) if abs(float(tr) - 1.0) < 1e-9]
    t15_idx = [i for i, tr in enumerate(tiers) if abs(float(tr) - 1.5) < 1e-9]

    missing_t1: Set[str] = set()
    missing_t15: Set[str] = set()
    missing_periods = sorted(exp_p_set - seen_periods) if exp_p_set is not None else []
    worst_t1 = float("inf")
    worst_t15 = float("inf")
    worst_node = ""
    psi_min_raw = np.full(n, np.inf, dtype=float)
    psi_max_raw = np.zeros(n, dtype=float)

    for (cid, pid), by_node in sorted(slices.items()):
        for i in range(n):
            nm = node_names[i]
            if nm in by_node:
                val = by_node[nm]
                psi_min_raw[i] = min(psi_min_raw[i], val)
                psi_max_raw[i] = max(psi_max_raw[i], val)
            else:
                psi_min_raw[i] = 0.0
                if i in t1_idx:
                    missing_t1.add(nm)
                elif i in t15_idx:
                    missing_t15.add(nm)
        for i in t1_idx:
            v_c = min(1.0, float(by_node.get(node_names[i], 0.0)))
            if v_c < worst_t1:
                worst_t1, worst_node = v_c, node_names[i]
        for i in t15_idx:
            v_c = min(1.0, float(by_node.get(node_names[i], 0.0)))
            if v_c < worst_t15:
                worst_t15 = v_c
                if worst_t15 < worst_t1:
                    worst_node = node_names[i]

    psi_min_raw = np.where(np.isfinite(psi_min_raw), psi_min_raw, 0.0)
    c_eff = np.minimum(c_machine, c_machine * np.minimum(1.0, psi_min_raw))
    overloaded = [node_names[i] for i in range(n) if psi_max_raw[i] > overload_threshold + EPS]

    if missing_t1 or missing_t15 or missing_periods:
        status = LayerStatus.INCOMPLETE
        if missing_t1 or missing_periods:
            worst_t1 = 0.0
        if missing_t15 or missing_periods:
            worst_t15 = 0.0
    elif (worst_t1 < 1.0 - EPS) or (worst_t15 < tier15_full_pass_floor - EPS):
        status = LayerStatus.DEFICIT
    else:
        status = LayerStatus.PASS

    passed = (status == LayerStatus.PASS)
    return {
        "layer": "S-2 🧠",
        "status": status.value,
        "passed": passed,
        "psi_I_min_tier1": round(worst_t1, 4),
        "psi_I_min_tier15": round(worst_t15, 4),
        "tier15_survival_ok": (worst_t15 >= tier15_survival_floor - EPS) and (not missing_t15) and (not missing_periods),
        "worst_node": worst_node,
        "missing_tier1_nodes": sorted(missing_t1),
        "missing_tier15_nodes": sorted(missing_t15),
        "missing_periods": missing_periods,
        "duplicate_keys": [],
        "overload_warning": len(overloaded) > 0,
        "overloaded_nodes": overloaded,
        "psi_vec_raw": psi_min_raw,
        "psi_vec_peak": psi_max_raw,
        "c_eff": c_eff,
        "invalid_reasons": [],
    }


# =============================================================================
# 6. СЛОЙ S-1 ❤️: НЕКОМПЕНСАТОРНЫЙ ДОСТАТОК ПО СУТОЧНЫМ ПОДОКНАМ И ЯЧЕЙКАМ (Phi_I v3.2)
# =============================================================================

def compute_non_compensatory_phi_v32(
    needs_rows: Iterable[Dict[str, Any]],
    expected_participants_by_cell: Optional[Mapping[str, Iterable[str]]] = None,
    expected_periods: Optional[Iterable[str]] = None,
    required_categories: Sequence[str] = CORE_MANDATORY_CATEGORIES_V32,
    canonical_units: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Боевой расчёт достатка человека S-1 ❤️ (v3.2):
      - Материализует итераторы один раз (поддержка одноразовых генераторов!);
      - Неснимаемое биологическое ядро IRREDUCIBLE_LIFE_CATEGORIES (пустой required_categories -> INVALID);
      - Суточное подокно period_id (строгое совпадение с датой UTC, без ±5 мин) -> лечит 1-сек сдвиг
        и блокирует маскировку 3-дневной засухи в 28-дневной сумме Хроноса;
      - Поячеечный реестр expected_participants_by_cell + запрет 1 человека в 2 ячейках в 1 день (INVALID);
      - Разделение статусов: PASS / DEFICIT / INCOMPLETE / INVALID;
      - Прямая проверка ASCII cell_id, ASCII P-XXXX, UTC, запрет bool, запрет 0 для воды/еды/тепла/жилья,
        подтверждённый no_need_confirmed для здоровых в медицине.
    """
    unit_map = canonical_units if canonical_units is not None else CANONICAL_UNIT_BY_CATEGORY_V32
    req_cats = tuple(required_categories)
    invalid_reasons: List[str] = []

    # Защита неснимаемого биологического ядра (нельзя отключить воду/еду/тепло/жильё аргументом!)
    missing_irred = [c for c in IRREDUCIBLE_LIFE_CATEGORIES if c not in req_cats]
    if missing_irred:
        invalid_reasons.append(f"попытка убрать неснимаемые биологические категории из required_categories: {missing_irred}")

    # Валидация поячеечного реестра участников (поддержка одноразовых генераторов)
    reg_by_cell: Dict[str, Set[str]] = {}
    if not isinstance(expected_participants_by_cell, Mapping) or len(expected_participants_by_cell) == 0:
        invalid_reasons.append("отсутствует поячеечный реестр expected_participants_by_cell (FAIL-CLOSED)")
    else:
        for cid_raw, plist in expected_participants_by_cell.items():
            cid = str(cid_raw)
            if not _ASCII_CELL_RE.fullmatch(cid):
                invalid_reasons.append(f"некорректный ASCII cell_id='{cid}' в реестре")
                continue
            mat = [str(u) for u in plist]
            if not mat:
                invalid_reasons.append(f"пустой список участников для ячейки '{cid}'")
                continue
            for u in mat:
                if not _ASCII_PARTICIPANT_RE.fullmatch(u):
                    invalid_reasons.append(f"некорректный ASCII псевдоним '{u}' в реестре ячейки '{cid}'")
            reg_by_cell[cid] = set(mat)

    exp_periods_set: Optional[Set[str]] = None
    if expected_periods is not None:
        ep_list = [str(p) for p in expected_periods]
        if not ep_list or any(not _ASCII_DATE_RE.fullmatch(p) for p in ep_list):
            invalid_reasons.append("некорректный список expected_periods (нужны ASCII YYYY-MM-DD)")
        else:
            exp_periods_set = set(ep_list)

    rows = list(needs_rows)
    if invalid_reasons:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_config", "duplicate_keys": [], "cross_cell_conflicts": [],
            "missing_participants": [], "missing_periods": [], "missing_category_records": [],
            "uncovered_records": [], "phi_by_category_min": {}, "naive_average_diagnostic": 0.0,
            "masked_deficit_trap": False, "invalid_reasons": invalid_reasons,
        }

    if not rows:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INCOMPLETE.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "NONE", "worst_participant": "ALL",
            "worst_category": "missing_data", "duplicate_keys": [], "cross_cell_conflicts": [],
            "missing_participants": sorted({u for s in reg_by_cell.values() for u in s}),
            "missing_periods": sorted(exp_periods_set) if exp_periods_set else [],
            "missing_category_records": [], "uncovered_records": [], "phi_by_category_min": {c: 0.0 for c in req_cats},
            "naive_average_diagnostic": 0.0, "masked_deficit_trap": False,
            "invalid_reasons": ["нет данных потребностей за период"],
        }

    # Группировка по (cell_id, period_id) + проверка всех стражей
    slices: Dict[Tuple[str, str], Dict[str, Dict[str, Tuple[float, float]]]] = {}
    person_cell_on_day: Dict[Tuple[str, str], str] = {}  # (participant, period_id) -> cell_id
    dup_keys: List[str] = []
    cross_cell_conflicts: List[str] = []
    raw_ratios: List[float] = []
    observed_periods_by_cell: Dict[str, Set[str]] = {cid: set() for cid in reg_by_cell}

    for idx, r in enumerate(rows):
        cid = r.get("cell_id", "")
        pid = r.get("period_id", "")
        ts = r.get("timestamp_utc", "")
        u = r.get("participant_pseudonym", "")
        cat = r.get("category", "")
        unit = r.get("unit", "")
        ns = str(r.get("need_status", "need_present"))

        if not isinstance(cid, str) or not _ASCII_CELL_RE.fullmatch(cid):
            invalid_reasons.append(f"запись #{idx}: некорректный ASCII cell_id='{cid}'")
            continue
        if cid not in reg_by_cell:
            invalid_reasons.append(f"запись #{idx}: ячейка '{cid}' отсутствует в реестре")
            continue
        ok_p, p_msg = _validate_daily_period_id(pid, ts)
        if not ok_p:
            invalid_reasons.append(f"запись #{idx}: {p_msg}")
            continue
        if not isinstance(u, str) or not _ASCII_PARTICIPANT_RE.fullmatch(u):
            invalid_reasons.append(f"запись #{idx}: некорректный ASCII псевдоним '{u}' (запрет PII / не-ASCII цифр)")
            continue
        if u not in reg_by_cell[cid]:
            # Проверяем, не конфликт ли это двух ячеек для одного участника в тот же день
            if (u, pid) in person_cell_on_day and person_cell_on_day[(u, pid)] != cid:
                c_str = f"{u}@{pid}:{person_cell_on_day[(u, pid)]}!={cid}"
                cross_cell_conflicts.append(c_str)
            invalid_reasons.append(f"запись #{idx}: участник '{u}' не входит в реестр ячейки '{cid}'")
            continue

        if (u, pid) in person_cell_on_day and person_cell_on_day[(u, pid)] != cid:
            c_str = f"{u}@{pid}:{person_cell_on_day[(u, pid)]}!={cid}"
            cross_cell_conflicts.append(c_str)
            invalid_reasons.append(f"кросс-ячеечный конфликт одного человека в один день: {c_str}")
            continue
        person_cell_on_day[(u, pid)] = cid

        if not isinstance(cat, str) or cat == "medical" or cat not in unit_map:
            invalid_reasons.append(f"запись #{idx} ({u}): недопустимая категория '{cat}'")
            continue
        if not isinstance(unit, str) or unit != unit_map[cat]:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): единица '{unit}' != '{unit_map[cat]}'")
            continue
        if ns not in VALID_NEED_STATUSES:
            invalid_reasons.append(f"запись #{idx} ({u}, {cat}): неизвестный need_status='{ns}'")
            continue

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

        skey = (cid, pid)
        by_p = slices.setdefault(skey, {})
        cats_u = by_p.setdefault(u, {})
        if cat in cats_u:
            dup_str = f"{cid}|{pid}|{u}|{cat}"
            dup_keys.append(dup_str)
            invalid_reasons.append(f"дубль записи '{dup_str}' (FAIL-CLOSED)")
            continue
        cats_u[cat] = (eff_ratio, raw_ratio)
        raw_ratios.append(raw_ratio)
        observed_periods_by_cell[cid].add(pid)

    if invalid_reasons or dup_keys or cross_cell_conflicts:
        return {
            "layer": "S-1 ❤️", "status": LayerStatus.INVALID.value, "passed": False,
            "phi_I_min": 0.0, "worst_slice": "INVALID", "worst_participant": "INVALID",
            "worst_category": "invalid_input", "duplicate_keys": dup_keys,
            "cross_cell_conflicts": cross_cell_conflicts, "missing_participants": [],
            "missing_periods": [], "missing_category_records": [], "uncovered_records": [],
            "phi_by_category_min": {c: 0.0 for c in req_cats},
            "naive_average_diagnostic": round(float(np.mean(raw_ratios)), 4) if raw_ratios else 0.0,
            "masked_deficit_trap": False, "invalid_reasons": invalid_reasons,
        }

    # Оцениваем полноту (INCOMPLETE) и измеренный дефицит (DEFICIT) по каждой ячейке и каждому дню
    missing_participants: Set[str] = set()
    missing_periods_out: List[str] = []
    missing_cat_records: List[Dict[str, Any]] = []
    uncovered_records: List[Dict[str, Any]] = []
    by_cat_all: Dict[str, List[float]] = {c: [] for c in req_cats}
    worst_phi = float("inf")
    worst_slice = ""
    worst_p = ""
    worst_cat = ""

    for cid, pset in sorted(reg_by_cell.items()):
        periods_for_cell = sorted(exp_periods_set) if exp_periods_set is not None else sorted(observed_periods_by_cell[cid])
        if not periods_for_cell:
            missing_periods_out.append(f"{cid}@ALL")
            missing_participants.update(pset)
            worst_phi, worst_slice, worst_p, worst_cat = 0.0, f"{cid}@NONE", sorted(pset)[0], "missing_period"
            continue
        for pid in periods_for_cell:
            sl_lbl = f"{cid}@{pid}"
            by_p = slices.get((cid, pid))
            if by_p is None:
                missing_periods_out.append(sl_lbl)
                missing_participants.update(pset)
                for u in sorted(pset):
                    for rc in req_cats:
                        by_cat_all.setdefault(rc, []).append(0.0)
                        missing_cat_records.append({"slice": sl_lbl, "participant": u, "category": rc})
                        if 0.0 < worst_phi:
                            worst_phi, worst_slice, worst_p, worst_cat = 0.0, sl_lbl, u, rc
                continue
            for u in sorted(pset):
                if u not in by_p:
                    missing_participants.add(u)
                    for rc in req_cats:
                        by_cat_all.setdefault(rc, []).append(0.0)
                        missing_cat_records.append({"slice": sl_lbl, "participant": u, "category": rc})
                        if 0.0 < worst_phi:
                            worst_phi, worst_slice, worst_p, worst_cat = 0.0, sl_lbl, u, rc
                    continue
                cats_u = by_p[u]
                cats_to_eval = list(req_cats) + [c for c in sorted(cats_u.keys()) if c not in req_cats]
                for c in cats_to_eval:
                    if c not in cats_u:
                        missing_cat_records.append({"slice": sl_lbl, "participant": u, "category": c})
                        by_cat_all.setdefault(c, []).append(0.0)
                        if 0.0 < worst_phi:
                            worst_phi, worst_slice, worst_p, worst_cat = 0.0, sl_lbl, u, c
                    else:
                        eff_r = cats_u[c][0]
                        by_cat_all.setdefault(c, []).append(eff_r)
                        if eff_r < 1.0 - EPS:
                            uncovered_records.append({"slice": sl_lbl, "participant": u, "category": c, "ratio": round(eff_r, 4)})
                        if eff_r < worst_phi:
                            worst_phi, worst_slice, worst_p, worst_cat = eff_r, sl_lbl, u, c

    naive_avg = float(np.mean(raw_ratios)) if raw_ratios else 0.0
    masked_trap = (naive_avg >= 1.0 - EPS) and (worst_phi < 1.0 - EPS)

    # Приоритет статусов: DEFICIT (достоверно измеренная нехватка) / INCOMPLETE (пропуск данных) / PASS
    has_measured_deficit = len(uncovered_records) > 0
    has_missing = (len(missing_participants) > 0) or (len(missing_periods_out) > 0) or (len(missing_cat_records) > 0)
    if has_measured_deficit and not has_missing:
        status = LayerStatus.DEFICIT
    elif has_missing and not has_measured_deficit:
        status = LayerStatus.INCOMPLETE
    elif has_measured_deficit and has_missing:
        status = LayerStatus.DEFICIT  # Подтверждённый голод/обезвоживание выше по срочности, missing тоже виден в полях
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
        "missing_participants": sorted(missing_participants),
        "missing_periods": sorted(missing_periods_out),
        "missing_category_records": missing_cat_records,
        "uncovered_records": uncovered_records,
        "phi_by_category_min": {c: round(min(v), 4) for c, v in by_cat_all.items() if v},
        "naive_average_diagnostic": round(naive_avg, 4),
        "masked_deficit_trap": masked_trap,
        "invalid_reasons": [],
    }


# =============================================================================
# 7. ЖЁСТКИЙ ТРЁХСЛОЙНЫЙ ВЕРДИКТ (БЕЗ ПОДМЕНЫ СЛОЁВ И БЕЗ ДОВЕРИЯ К СТРОКЕ status)
# =============================================================================

def evaluate_three_layer_verdict_v32(
    s3_physical: Mapping[str, Any],
    s2_production: Mapping[str, Any],
    s1_sufficiency: Mapping[str, Any],
) -> Dict[str, Any]:
    """
    Сводный вердикт трёх слоёв (v3.2):
      - Проверяет точный тег layer строго на своём месте: S-3 🌐, S-2 🧠, S-1 ❤️;
      - Сверяет внутренние булевы флаги (passed, sustainable, core_lock_ok, ogas_audit_required);
      - При любом противоречии или подмене слоёв -> INVALID;
      - Итоговый приоритет: INVALID > INCOMPLETE > DEFICIT > PASS;
      - development_unlocked = (overall_status == 'PASS').
    """
    expected_specs = [
        ("S-3 🌐", s3_physical),
        ("S-2 🧠", s2_production),
        ("S-1 ❤️", s1_sufficiency),
    ]
    valid_statuses = {x.value for x in LayerStatus}
    resolved: Dict[str, str] = {}
    inconsistencies: List[str] = []

    for exp_tag, payload in expected_specs:
        if not isinstance(payload, Mapping):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: ожидался словарь слоя")
            continue
        actual_tag = payload.get("layer")
        if actual_tag != exp_tag:
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"подмена слоя: на месте '{exp_tag}' получен тег '{actual_tag}'")
            continue
        st = payload.get("status")
        if st not in valid_statuses:
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: неизвестный статус '{st}'")
            continue
        passed_flag = payload.get("passed")
        if not isinstance(passed_flag, bool):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: отсутствует булев флаг passed")
            continue
        if (st == LayerStatus.PASS.value) != passed_flag:
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: противоречие status='{st}' и passed={passed_flag}")
            continue
        if exp_tag == "S-3 🌐":
            if st == LayerStatus.PASS.value:
                if payload.get("sustainable") is not True or payload.get("core_lock_ok") is not True or payload.get("ogas_audit_required") is True:
                    resolved[exp_tag] = LayerStatus.INVALID.value
                    inconsistencies.append("S-3 🌐: status='PASS' противоречит sustainable/core_lock_ok/ogas_audit_required")
                    continue
        resolved[exp_tag] = st

    if any(v == LayerStatus.INVALID.value for v in resolved.values()):
        overall = LayerStatus.INVALID.value
    elif any(v == LayerStatus.INCOMPLETE.value for v in resolved.values()):
        overall = LayerStatus.INCOMPLETE.value
    elif any(v == LayerStatus.DEFICIT.value for v in resolved.values()):
        overall = LayerStatus.DEFICIT.value
    else:
        overall = LayerStatus.PASS.value

    unlocked = (overall == LayerStatus.PASS.value)
    return {
        "overall_status": overall,
        "overall_passed": unlocked,
        "development_unlocked": unlocked,
        "layers": resolved,
        "inconsistencies": inconsistencies,
    }


# =============================================================================
# 8. ЭТАЛОННЫЕ CSV-ШАБЛОНЫ v3.2
# =============================================================================

def make_clean_v32_needs_template_csv() -> str:
    return "\n".join([
        "source_record_id,period_id,timestamp_utc,cell_id,participant_pseudonym,category,need_status,need_qty,delivered_qty,unit,record_kind",
        "ND-2026-0001,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,water,need_present,20.0,22.0,L,period_snapshot",
        "ND-2026-0002,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,food,need_present,2500.0,2600.0,kcal,period_snapshot",
        "ND-2026-0003,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,energy_heat,need_present,15.0,16.0,kWh,period_snapshot",
        "ND-2026-0004,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0005,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,medical_consultation,need_present,1.0,1.0,visit_eq,period_snapshot",
        "ND-2026-0006,2026-12-18,2026-12-18T10:00:00Z,CELL-FL-01,P-001,medical_medication,need_present,2.0,2.0,dose_unit,period_snapshot",
        "ND-2026-0007,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,water,need_present,20.0,20.0,L,period_snapshot",
        "ND-2026-0008,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,food,need_present,2500.0,2550.0,kcal,period_snapshot",
        "ND-2026-0009,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,energy_heat,need_present,15.0,15.0,kWh,period_snapshot",
        "ND-2026-0010,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,housing,need_present,18.0,18.0,m2_day,period_snapshot",
        "ND-2026-0011,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,medical_consultation,no_need_confirmed,0.0,0.0,visit_eq,period_snapshot",
        "ND-2026-0012,2026-12-18,2026-12-18T10:00:01Z,CELL-FL-01,P-002,medical_medication,no_need_confirmed,0.0,0.0,dose_unit,period_snapshot",
    ]) + "\n"


def make_clean_v32_labor_template_csv() -> str:
    rows = [
        ("LB-2026-0001", "Электростанция_1", 1.0, 10.0, 10.0),
        ("LB-2026-0002", "Электростанция_2", 1.0, 8.0, 8.0),
        ("LB-2026-0003", "Ферма_Зерно_Молоко", 1.0, 12.0, 12.0),
        ("LB-2026-0004", "Ферма_Овощи_Фрукты", 1.0, 10.0, 10.0),
        ("LB-2026-0005", "Пекарня_Центр", 1.0, 10.0, 13.0),
        ("LB-2026-0006", "Пекарня_Район", 1.0, 8.0, 8.0),
        ("LB-2026-0007", "Продуктовый_рынок", 1.0, 10.0, 10.0),
        ("LB-2026-0008", "Хозяйственный_рынок", 1.5, 8.0, 8.0),
        ("LB-2026-0009", "Грузовой_автопарк", 1.0, 12.0, 12.0),
        ("LB-2026-0010", "Автомастерская", 1.5, 6.0, 6.0),
        ("LB-2026-0011", "Модульная_мастерская", 1.0, 10.0, 10.0),
        ("LB-2026-0012", "Больница", 1.0, 10.0, 10.0),
        ("LB-2026-0013", "Центр_здоровья", 1.0, 8.0, 8.0),
        ("LB-2026-0014", "Школа", 1.0, 10.0, 10.0),
        ("LB-2026-0015", "Детский_сад", 1.0, 8.0, 8.0),
        ("LB-2026-0016", "НИИ", 1.0, 8.0, 8.0),
        ("LB-2026-0017", "Парикмахерская", 2.0, 6.0, 6.0),
        ("LB-2026-0018", "Косметическая_студия", 2.0, 6.0, 6.0),
        ("LB-2026-0019", "Бытовой_ремонт", 1.5, 8.0, 8.0),
        ("LB-2026-0020", "Прачечная_Сервис", 2.0, 6.0, 6.0),
    ]
    lines = ["source_record_id,period_id,timestamp_utc,cell_id,node_id,tier,planned_qualified_shifts,actual_qualified_shifts,unit,record_kind"]
    for idx, (rid, nid, tr, pl, ac) in enumerate(rows):
        sec = idx % 60
        lines.append(f"{rid},2026-12-18,2026-12-18T10:00:{sec:02d}Z,CELL-FL-01,{nid},{tr},{pl},{ac},shift_eq,measurement")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ok_lock, sha = verify_immutable_core_lock()
    assert ok_lock, f"Нарушен SHA-256 ядра: {sha}"
    rep, rows = validate_csv_strict_v32("needs_profiles", make_clean_v32_needs_template_csv(), build_needs_profiles_schema_v32())
    assert rep.ok, f"Шаблон v3.2 не прошёл проверку: {rep.errors}"
    phi = compute_non_compensatory_phi_v32(
        rows,
        expected_participants_by_cell={"CELL-FL-01": ("P-001", "P-002")},
        expected_periods=("2026-12-18",),
    )
    assert phi["passed"] and phi["phi_I_min"] == 1.0 and phi["status"] == "PASS"
    print(f"VALIDATOR v3.2 SMOKE PASS | phi_I_min={phi['phi_I_min']} | Core SHA-256={sha} [LOCKED]")
