"""
qbit_vif_gage_adaptive_v2.py
Прототип v2 QBit🌐Bank³ (делегирует Hardship в OPT-1 и мосты в OPT-2).
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Tuple
import numpy as np
from bridge_fsm import AdaptiveHysteresisBridge, BridgeRegistry, BridgeState, BridgeTelemetry, LegacyObligation
from hardship_attribution import compute_unit_gross_energy, evaluate_hardship_opt1

def simulate_vif_vs_mort_gage(principal_q0=1000.0, horizon=36, crisis_ticks=(10, 15), base_va_net=160.0, vif_share=0.25, vif_cap_factor=1.00, mort_rate_per_tick=0.025, mort_fixed_payment=55.0, idle_wear_rate=0.008, stagnation_limit=8, salvage_eta=0.70, abandoned=False) -> Dict:
    m_debt, m_paid, m_int, m_miss, m_fc, m_fct = principal_q0, 0.0, 0.0, 0, False, None
    v_cap, v_rep, v_ast, v_stag, v_st, v_ft, v_ret, v_wo = principal_q0 * vif_cap_factor, 0.0, principal_q0, 0, "активен", None, 0.0, 0.0
    for t in range(1, horizon + 1):
        in_c = crisis_ticks[0] <= t <= crisis_ticks[1]
        va_t, util_t = ((0.0 if t >= 4 else base_va_net * 0.2), (0.05 if t >= 4 else 0.20)) if abandoned else ((base_va_net * 0.15, 0.20) if in_c else (base_va_net, 0.80))
        if not m_fc and m_debt > 1e-9:
            i_t = m_debt * mort_rate_per_tick; m_debt += i_t; m_int += i_t
            due = min(m_debt, mort_fixed_payment); paid = min(due, va_t * 0.45); m_debt -= paid; m_paid += paid
            if paid < due - 1e-6:
                m_miss += 1
                if m_miss >= 3: m_fc, m_fct = True, t
            else: m_miss = 0
        if v_st == "активен":
            if util_t < 0.55 and not in_c:
                w = v_ast * idle_wear_rate * ((0.55 - util_t) / 0.55); v_ast = max(0.0, v_ast - w); v_wo += w
            if va_t > 1e-6:
                rp = min(v_cap - v_rep, va_t * vif_share); v_rep += rp
                v_stag = (v_stag + 1) if (rp < base_va_net * vif_share * 0.10 and not in_c) else 0
            elif not in_c: v_stag += 1
            if v_rep >= v_cap - 1e-6: v_st, v_ft = "освобождён (в личном пользовании без ренты)", t
            elif v_stag >= stagnation_limit: v_ret = v_ast * salvage_eta; v_wo += (v_ast - v_ret); v_ast, v_st = 0.0, "возврат модулей (застой)"
    return {"mort": {"foreclosed": m_fc, "foreclose_tick": m_fct, "remaining_debt": round(m_debt, 2), "paid_total": round(m_paid, 2), "interest_accrued": round(m_int, 2)}, "vif": {"status": v_st, "freed_tick": v_ft, "repaid_total": round(v_rep, 2), "asset_remaining": round(v_ast, 2), "returned_modules": round(v_ret, 2), "written_off": round(v_wo, 2), "family_debt": 0.0}}

@dataclass(frozen=True)
class TelemetryRecord:
    t: int; node_id: str; meter_id: str; calibration_hash: str; e_sent_kwh: float; e_received_kwh: float; nominal_line_loss_rate: float; tolerance_rate: float = 0.02

def verify_ogas_telemetry(rec: TelemetryRecord) -> Dict:
    exp = rec.e_sent_kwh * (1.0 - rec.nominal_line_loss_rate); disc = rec.e_received_kwh - exp; re_ = abs(disc) / max(exp, 1e-9)
    return {"verified": re_ <= rec.tolerance_rate, "expected_received_kwh": round(exp, 2), "discrepancy_kwh": round(disc, 2), "rel_err": re_, "level3_audit_required": re_ > rec.tolerance_rate}

@dataclass(frozen=True)
class EndogenStateV2:
    t: int; e_gross_kwh: float; eroi_op: float; eroi_lca: float; lambda_q: float; eta_ex: float; avail_cap_units: float; reserve_ratio: float
    def capital_gate_passed(self, min_eroi_lca: float = 3.0) -> Tuple[bool, str]:
        return (self.eroi_lca >= min_eroi_lca, f"EROI_lca={self.eroi_lca:.2f}")

def evaluate_hardship_and_split(b0, l0, e0, er0, bt, lt, et, ert, ticks, hardship_tol=0.20, hardship_min_ticks=2, theta_mat=0.15, eroi_min_critical=3.0) -> Dict:
    return evaluate_hardship_opt1(b0, l0, e0, er0, bt, lt, et, ert, persistent_ticks=ticks, hardship_tol=hardship_tol, hardship_min_ticks=hardship_min_ticks, theta_mat=theta_mat, eroi_min_critical=eroi_min_critical).to_dict()

class ContourType(str, Enum):
    CONTOUR_I_SUFFICIENCY = "Контур I ❤️"
    CONTOUR_II_PERSONAL = "Контур II 🧠"

class ReserveGround(str, Enum):
    FOOD_THREAT = "1. Угроза продовольствию"
    MEDICAL_THREAT = "2. Угроза медицине"
    ENERGY_WATER_THREAT = "3. Угроза энергии/воде"
    INFRASTRUCTURE_FAILURE = "4. Нарушение инфраструктуры"
    EMERGENCY_BASIC_NEEDS = "5. Чрезвычайные обстоятельства"

@dataclass
class CommonReserveGate:
    balance_q0: float; single_grant_cap_q0: float = 250.0; grant_log: List[Dict] = field(default_factory=list)
    def request_support(self, t, contour, ground, requested_q0, human_signed, law_ref, audit_doc) -> Tuple[bool, float, str]:
        if contour != ContourType.CONTOUR_I_SUFFICIENCY or ground not in set(ReserveGround) or not human_signed or not law_ref or not audit_doc:
            return False, 0.0, "ОТКАЗ"
        gr = min(requested_q0, self.single_grant_cap_q0, self.balance_q0)
        if gr <= 1e-6: return False, 0.0, "ОТКАЗ"
        self.balance_q0 -= gr; self.grant_log.append({"t": t, "granted_q0": gr})
        return True, gr, f"ОДОБРЕНО {gr:.1f}"

class AdaptiveBridgeV2:
    def __init__(self, state: BridgeState = BridgeState.OPEN, seed: int = 42, hardship_tol: float = 0.20):
        self._bridge = AdaptiveHysteresisBridge("BR-V2", initial_state=state, hardship_tol=hardship_tol, seed=seed); self._tick = 0
    @property
    def state(self) -> BridgeState: return self._bridge.state
    def step(self, cap_r, res_r, ful, dev, eroi_op, fm, breach_dur, rec_streak, mode="deterministic_fsm") -> BridgeState:
        self._tick += 1
        return self._bridge.step(BridgeTelemetry(self._tick, cap_r, res_r, (1.0 if ful >= 0.90 else ful), dev, eroi_op, fm, ful < 0.90), mode=mode)["state"]

def run_all_tests():
    ra, rb = simulate_vif_vs_mort_gage(abandoned=False), simulate_vif_vs_mort_gage(abandoned=True)
    assert ra["mort"]["foreclosed"] and ra["vif"]["freed_tick"] is not None and ra["vif"]["family_debt"] == 0.0 and rb["vif"]["returned_modules"] > 0.0
    assert EndogenStateV2(1, 1000.0, 30.0, 8.5, 1.0, 0.85, 100.0, 0.40).capital_gate_passed()[0] and not EndogenStateV2(1, 1000.0, 25.0, 0.9, 1.0, 0.85, 100.0, 0.40).capital_gate_passed()[0]
    assert verify_ogas_telemetry(TelemetryRecord(1, "Пекарня_Центр", "MTR-04", "c8a1f0", 1000.0, 955.0, 0.05))["verified"]
    assert verify_ogas_telemetry(TelemetryRecord(2, "Пекарня_Центр", "MTR-04", "c8a1f0", 1000.0, 1130.0, 0.05))["level3_audit_required"]
    for eta_t, eroi_t, ticks, exp_h in [(0.485, 10.0, 1, False), (0.465, 6.5, 3, False), (0.480, 4.0, 1, False), (0.495, 3.8, 2, True), (0.480, 4.0, 2, True), (0.400, 9.2, 2, True)]:
        assert evaluate_hardship_and_split(4.5, 1.0, 0.50, 10.0, 4.5, 1.0, eta_t, eroi_t, ticks)["hardship_triggered"] is exp_h
    res = CommonReserveGate(600.0, 250.0)
    assert not res.request_support(1, ContourType.CONTOUR_II_PERSONAL, ReserveGround.FOOD_THREAT, 100.0, True, "ТП-12", "A1")[0]
    assert not res.request_support(2, ContourType.CONTOUR_I_SUFFICIENCY, ReserveGround.FOOD_THREAT, 100.0, False, "ТП-12", "A2")[0]
    ok3, gr3, _ = res.request_support(3, ContourType.CONTOUR_I_SUFFICIENCY, ReserveGround.MEDICAL_THREAT, 300.0, True, "ТП-41", "A3")
    assert ok3 and gr3 == 250.0
    reg = BridgeRegistry(); reg.bridges["BRIDGE-001"] = BridgeState.SUSPENDED
    ob = reg.close_bridge("BRIDGE-001", 150.0, 25, True)
    assert not reg.open_bridge("BRIDGE-002", True, True)[0]
    ob.collateral_or_arbitration_ok = True; assert reg.open_bridge("BRIDGE-002", True, True)[0]
    for mn in ["deterministic_fsm", "stochastic_markov"]:
        rec_ok = 0
        for sd in range(50):
            br = AdaptiveBridgeV2(BridgeState.OPEN, seed=sd); rng = np.random.default_rng(sd + 2000)
            for t in range(1, 61):
                if 15 <= t <= 18: br.step(0.0, 0.25, 0.0, 1.0, 10.0, True, 0, 0, mode=mn)
                elif 19 <= t <= 30:
                    dev = float(np.clip(0.18 + rng.normal(0, 0.05), 0.0, 0.4))
                    br.step(float(np.clip(0.88 + rng.normal(0, 0.10), 0.3, 1.2)), 0.24, float(np.clip(0.93 - 0.25 * dev, 0.5, 1.0)), dev, 4.5, False, 0, 0, mode=mn)
                else: br.step(1.10, 0.35, 0.98, 0.02, 10.0, False, 0, 0, mode=mn)
            rec_ok += int(br.state == BridgeState.OPEN)
        assert rec_ok == 50
    print("V2 PASS [7/7 blocks via OPT-1 & OPT-2, 50/50 FSM & Markov]")

if __name__ == "__main__":
    run_all_tests()
