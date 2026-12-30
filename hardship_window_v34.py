"""
hardship_window_v34.py
Двухконтурный оконный надзор Hardship (v3.4 hardened, без смайликов) поверх hardship_attribution.py (OPT-1).
Внутренний счётчик `_persistent_high_shift_ticks` защищён от внешней подмены persistent_ticks=1.
"""

from collections import deque
from dataclasses import dataclass, field
import math
from typing import Any, Deque, Dict, Optional

from hardship_attribution import compute_unit_gross_energy, evaluate_hardship_opt1
from statements_core_v1 import Vector8Witness
from qbit_s123_pilot_validator_v3_2 import EPS, LayerStatus


@dataclass
class NodeHardshipTrackerV34:
    node_id: str
    operator_id: str
    window_size: int = 10
    acute_ticks_limit: int = 2
    chronic_5050_ticks: int = 3
    zone2_chronic_ticks: int = 5
    zone2_floor: float = 0.10
    recovery_ceiling: float = 0.10
    history_5050_high_int: Deque[bool] = field(default_factory=lambda: deque(maxlen=10))
    history_zone2_int: Deque[bool] = field(default_factory=lambda: deque(maxlen=10))
    history_clean_under_5: Deque[bool] = field(default_factory=lambda: deque(maxlen=10))
    _persistent_high_shift_ticks: int = 0
    consecutive_5050_ticks: int = 0
    maintenance_mandate: bool = False
    vector8_required: bool = False
    mandate_reason: str = ""

    def __post_init__(self):
        self.history_5050_high_int = deque(maxlen=self.window_size)
        self.history_zone2_int = deque(maxlen=self.window_size)
        self.history_clean_under_5 = deque(maxlen=self.window_size)

    def step(
        self,
        b_spec_0: float, lambda_0: float, eta_0: float, eroi_op_0: float,
        b_spec_t: float, lambda_t: float, eta_t: float, eroi_op_t: float,
        persistent_ticks: Optional[int] = None,
        *,
        healthy_ext_eroi_floor: float = 5.0,
        witness: Optional[Vector8Witness] = None,
    ) -> Dict[str, Any]:
        try:
            for nm, val in (
                ("b_spec_0", b_spec_0), ("lambda_0", lambda_0), ("eta_0", eta_0), ("eroi_op_0", eroi_op_0),
                ("b_spec_t", b_spec_t), ("lambda_t", lambda_t), ("eta_t", eta_t), ("eroi_op_t", eroi_op_t),
                ("healthy_ext_eroi_floor", healthy_ext_eroi_floor),
            ):
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                    raise ValueError(f"некорректный/булев/NaN параметр {nm}={val!r}")
            e0 = compute_unit_gross_energy(b_spec_0, lambda_0, eta_0, eroi_op_0)
            et = compute_unit_gross_energy(b_spec_t, lambda_t, eta_t, eroi_op_t)
        except ValueError as exc:
            self.vector8_required = True
            return {
                "node_id": self.node_id,
                "status": LayerStatus.INVALID.value,
                "mode": "INVALID_TELEMETRY",
                "internal_persistent_ticks": self._persistent_high_shift_ticks,
                "internal_loss_rel": float("nan"),
                "hardship_zone": "INVALID",
                "split_rule": "INVALID (битая телеметрия Hardship)",
                "maintenance_mandate": self.maintenance_mandate,
                "vector8_required": True,
                "contour2_expansion_allowed": False,
                "contour1_access": True,
                "hh_b1_debt": 0.0,
                "efficiency_priority": False,
                "cleared_by_witness": False,
                "mandate_reason": str(exc),
            }
        raw_abs_shift = float("inf") if (not math.isfinite(et)) else abs((et / e0) - 1.0)
        if raw_abs_shift >= 0.20 - EPS:
            self._persistent_high_shift_ticks += 1
        else:
            self._persistent_high_shift_ticks = 0

        hs = evaluate_hardship_opt1(
            b_spec_0, lambda_0, eta_0, eroi_op_0,
            b_spec_t, lambda_t, eta_t, eroi_op_t,
            persistent_ticks=self._persistent_high_shift_ticks,
        )

        internal_alpha = (eta_0 / max(eta_t, EPS)) * (b_spec_t / max(b_spec_0, EPS)) - 1.0
        is_5050 = hs.hardship_triggered and ("50/50" in hs.split_rule)
        high_int_in_5050 = is_5050 and (hs.share_internal >= 0.15 - EPS)
        ext_healthy = (eroi_op_t >= healthy_ext_eroi_floor - EPS) and (lambda_t >= lambda_0 * 0.95 - EPS)
        zone2_neglect = ext_healthy and (self.zone2_floor - EPS <= internal_alpha < 0.20 - EPS)
        clean_eff = (internal_alpha < 0.05 - EPS) and (abs(hs.rel_shift) < 0.05 - EPS)

        self.consecutive_5050_ticks = (self.consecutive_5050_ticks + 1) if is_5050 else 0
        self.history_5050_high_int.append(high_int_in_5050)
        self.history_zone2_int.append(zone2_neglect)
        self.history_clean_under_5.append(clean_eff)

        if not self.maintenance_mandate:
            if self.consecutive_5050_ticks > self.acute_ticks_limit and sum(self.history_5050_high_int) >= self.chronic_5050_ticks:
                self.maintenance_mandate = True
                self.vector8_required = True
                self.mandate_reason = (
                    f"залипание 50/50 ({self.consecutive_5050_ticks} такт. > {self.acute_ticks_limit}) "
                    f"при внутреннем вкладе >=15% ({sum(self.history_5050_high_int)}/{len(self.history_5050_high_int)})"
                )
            elif sum(self.history_zone2_int) >= self.zone2_chronic_ticks:
                self.maintenance_mandate = True
                self.vector8_required = True
                self.mandate_reason = (
                    f"хроническая Зона 2 при здоровой сети ({sum(self.history_zone2_int)}/{len(self.history_zone2_int)} "
                    f"тактов внутренние потери 10-19.9%)"
                )

        cleared_by_witness = False
        if self.maintenance_mandate and internal_alpha < self.recovery_ceiling - EPS:
            if witness is not None and witness.allows_release(forbidden_operator_id=self.operator_id):
                self.maintenance_mandate = False
                self.vector8_required = False
                self.mandate_reason = ""
                self.history_5050_high_int.clear()
                self.history_zone2_int.clear()
                self.consecutive_5050_ticks = 0
                cleared_by_witness = True

        efficiency_priority = (
            (not self.maintenance_mandate)
            and len(self.history_clean_under_5) >= 3
            and all(self.history_clean_under_5)
        )

        if self.maintenance_mandate:
            mode = "MAINTENANCE_MANDATE"
            contour2_allowed = False
            status = LayerStatus.DEFICIT.value
        elif is_5050:
            mode = "SPLIT_50_50_ACUTE"
            contour2_allowed = True
            status = LayerStatus.DEFICIT.value
        else:
            mode = "NORMAL" if abs(hs.rel_shift) < 0.05 - EPS else "DRIFT_OBSERVED"
            contour2_allowed = True
            status = LayerStatus.PASS.value

        return {
            "node_id": self.node_id,
            "status": status,
            "mode": mode,
            "internal_persistent_ticks": self._persistent_high_shift_ticks,
            "internal_loss_rel": round(internal_alpha, 4),
            "hardship_zone": hs.zone,
            "split_rule": hs.split_rule if (is_5050 and not self.maintenance_mandate) else ("MAINTENANCE_MANDATE (50/50 снято)" if self.maintenance_mandate else hs.split_rule),
            "maintenance_mandate": self.maintenance_mandate,
            "vector8_required": self.vector8_required,
            "contour2_expansion_allowed": contour2_allowed,
            "contour1_access": True,
            "hh_b1_debt": 0.0,
            "efficiency_priority": efficiency_priority,
            "cleared_by_witness": cleared_by_witness,
            "mandate_reason": self.mandate_reason,
        }
