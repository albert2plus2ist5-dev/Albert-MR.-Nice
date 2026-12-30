"""
statements_core_v1.py
Отдельный замороженный реестр канонических утверждений (аксиом) ядра QBit v1.5
(принцип Lean / Mathlib: формулировка отделена от проверяющего кода).
Технические теги и идентификаторы строго без смайликов (pure ASCII).
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple
import hashlib
import math

EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
EPS_BALANCE = 1e-7
EPS_RATIO = 1e-9

FORBIDDEN_STATISTICAL_DOMAIN: Tuple[str, ...] = (
    "water",
    "food",
    "energy_heat",
    "housing",
    "medical_medication",
    "medical_emergency",
)


@dataclass(frozen=True)
class CanonStatement:
    code: str
    law_basis: str
    description: str


CORE_CANON_STATEMENTS: Tuple[CanonStatement, ...] = (
    CanonStatement("CORE.BOOK1_ZERO_SUM", "1-й закон / двойная запись", "Сумма всех счетов Книги I равна 0 в пределах 1e-7 Q"),
    CanonStatement("CORE.BOOK2_QNOM_ONE", "1-й закон / ALM", "Номинальное покрытие всех 4 суббалансов Книги II равно 1.000000"),
    CanonStatement("CORE.HH_NON_NEGATIVE", "Инвариант достатка", "Остаток семей HH_B1 никогда не уходит в минус (HH_B1 >= 0.00 Q)"),
    CanonStatement("CORE.CRISIS_NO_R_TO_T", "Защита резерва", "В кризисе запрещён перевод резервов R -> трасты развития T (0.00 Q)"),
    CanonStatement("CORE.OPT6_ZERO_DIAG", "1-й закон в A_ij", "Диагональ Z_eff_shares строго 0 (нет самопродажи и бесплатного тока при блэкауте)"),
    CanonStatement("CORE.STD_A_REVERSIBLE", "Стандарт A", "Тождество передачи Q = phys * I_r и phys = Q / I_r обратимо с точностью 1e-9"),
)


@dataclass(frozen=True)
class Vector8Witness:
    witness_id: str
    human_understood: bool
    vector8_required: bool
    note: str = ""
    role: str = "vector8_reviewer"

    def allows_release(self, forbidden_operator_id: str = "") -> bool:
        if not self.vector8_required:
            return True
        if (not isinstance(self.human_understood, bool)) or (not self.human_understood):
            return False
        wid = self.witness_id.strip() if isinstance(self.witness_id, str) else ""
        if not wid:
            return False
        if forbidden_operator_id and wid == forbidden_operator_id:
            return False
        return True


def verify_core_statements(metrics: Dict[str, float]) -> Tuple[bool, List[str]]:
    fails: List[str] = []
    req_keys = ("sum_b1", "q_nom", "min_hh_b1", "r_to_t_crisis", "max_diag_zeff", "core_sha256")
    for k in req_keys:
        if k not in metrics:
            fails.append(f"missing metric '{k}'")
    if fails:
        return False, fails
    if str(metrics["core_sha256"]) != EXPECTED_CORE_SHA256:
        fails.append("CORE.SHA256_LOCK violated")
    for k in ("sum_b1", "q_nom", "min_hh_b1", "r_to_t_crisis", "max_diag_zeff"):
        if isinstance(metrics[k], bool) or not isinstance(metrics[k], (int, float)) or not math.isfinite(metrics[k]):
            fails.append(f"invalid/bool metric '{k}'")
    if fails:
        return False, fails
    if abs(metrics["sum_b1"]) > EPS_BALANCE:
        fails.append(f"CORE.BOOK1_ZERO_SUM violated: sum_b1={metrics['sum_b1']}")
    if abs(metrics["q_nom"] - 1.0) > EPS_RATIO:
        fails.append(f"CORE.BOOK2_QNOM_ONE violated: q_nom={metrics['q_nom']}")
    if metrics["min_hh_b1"] < -EPS_RATIO:
        fails.append(f"CORE.HH_NON_NEGATIVE violated: min_hh_b1={metrics['min_hh_b1']}")
    if abs(metrics["r_to_t_crisis"]) > EPS_RATIO:
        fails.append(f"CORE.CRISIS_NO_R_TO_T violated: r_to_t_crisis={metrics['r_to_t_crisis']}")
    if abs(metrics["max_diag_zeff"]) > 1e-12:
        fails.append(f"CORE.OPT6_ZERO_DIAG violated: max_diag_zeff={metrics['max_diag_zeff']}")
    return (len(fails) == 0), fails


def self_sha256() -> str:
    return hashlib.sha256(open(__file__, "rb").read()).hexdigest()


if __name__ == "__main__":
    ok, errs = verify_core_statements({
        "sum_b1": 0.0, "q_nom": 1.0, "min_hh_b1": 0.0,
        "r_to_t_crisis": 0.0, "max_diag_zeff": 0.0,
        "core_sha256": EXPECTED_CORE_SHA256,
    })
    assert ok and not errs
    assert not Vector8Witness("", False, True).allows_release()
    assert not Vector8Witness("OP-1", True, True).allows_release(forbidden_operator_id="OP-1")
    assert Vector8Witness("W-01", True, True, "очная проверка").allows_release(forbidden_operator_id="OP-1")
    print(f"STATEMENTS CORE V1 PASS | {len(CORE_CANON_STATEMENTS)} axioms | SHA-256={self_sha256()[:16]}...")
