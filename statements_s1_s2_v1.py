"""
statements_s1_s2_v1.py
Независимый замороженный реестр канонических аксиом слоёв S-1 и S-2 (v3.4).
Технические теги строго pure ASCII ("S-1", "S-2"), без смайликов.
"""

from dataclasses import dataclass
from typing import Any, List, Mapping, Tuple
import hashlib


@dataclass(frozen=True)
class LayerAxiom:
    code: str
    layer: str
    predicate: str


S1_S2_CANON_AXIOMS: Tuple[LayerAxiom, ...] = (
    LayerAxiom("S1.PHI_LIEBIG_MIN", "S-1", "Phi_I = min(1.0, delivered / need) по всем участникам, категориям и окнам"),
    LayerAxiom("S1.MANDATORY_EXPECTED_PERIODS", "S-1", "expected_periods обязателен; потеря целого дня не даёт PASS"),
    LayerAxiom("S1.IRREDUCIBLE_LIFE_CORE", "S-1", "water/food/energy_heat/housing неснимаемы и требуют need_qty > 0"),
    LayerAxiom("S1.BILATERAL_TRANSFER_SEPARATION", "S-1", "transfer_event требует 2 подписи разных лиц, без заднего числа и без стирания дефицитов"),
    LayerAxiom("S2.TIER1_AND_TIER15_FLOOR", "S-2", "Tier 1 >= 1.0 и Tier 1.5 >= 0.45 (выживание) / >= 0.99 (PASS); fail-closed"),
    LayerAxiom("S2.PLS_ACCESS_NOT_DEBT", "S-2", "Транши/cooldown/Остром ограничивают только пул Контура II; Контур I и HH_B1 >= 0 неприкосновенны"),
    LayerAxiom("S1S2.NO_LAYER_SUBSTITUTION", "S-1/S-2", "Контур II открыт только при честном PASS без подмены слоёв"),
)


def verify_s1_s2_statements(s1_res: Mapping[str, Any], s2_res: Mapping[str, Any], combined: Mapping[str, Any]) -> Tuple[bool, List[str]]:
    fails: List[str] = []
    if s1_res.get("layer") != "S-1":
        fails.append("S1.TAG_MISMATCH")
    if s2_res.get("layer") != "S-2":
        fails.append("S2.TAG_MISMATCH")
    if s1_res.get("status") not in ("PASS", "DEFICIT", "INCOMPLETE", "INVALID"):
        fails.append("S1.UNKNOWN_STATUS")
    if s2_res.get("status") not in ("PASS", "DEFICIT", "INCOMPLETE", "INVALID"):
        fails.append("S2.UNKNOWN_STATUS")
    if (s1_res.get("status") == "PASS") != (s1_res.get("passed") is True):
        fails.append("S1.FLAG_CONTRADICTION")
    if (s2_res.get("status") == "PASS") != (s2_res.get("passed") is True):
        fails.append("S2.FLAG_CONTRADICTION")
    if combined.get("contour1_access") is not True:
        fails.append("S2.PLS_ACCESS_NOT_DEBT: contour1_access must remain True")
    if combined.get("hh_b1_debt", -1.0) != 0.0:
        fails.append("S2.PLS_ACCESS_NOT_DEBT: hh_b1_debt must be 0.0")
    both_pass = (s1_res.get("status") == "PASS") and (s2_res.get("status") == "PASS")
    if bool(combined.get("contour2_expansion_allowed")) != both_pass:
        fails.append("S1S2.NO_LAYER_SUBSTITUTION violated")
    if bool(combined.get("overall_passed")) != both_pass:
        fails.append("S1S2.OVERALL_PASSED_MISMATCH")
    return (len(fails) == 0), fails


def self_sha256() -> str:
    return hashlib.sha256(open(__file__, "rb").read()).hexdigest()


if __name__ == "__main__":
    ok, e = verify_s1_s2_statements(
        {"layer": "S-1", "status": "PASS", "passed": True},
        {"layer": "S-2", "status": "PASS", "passed": True},
        {"contour1_access": True, "hh_b1_debt": 0.0, "contour2_expansion_allowed": True, "overall_passed": True},
    )
    assert ok and not e
    print(f"STATEMENTS S1/S2 V1 PASS | {len(S1_S2_CANON_AXIOMS)} axioms | SHA-256={self_sha256()[:16]}...")
