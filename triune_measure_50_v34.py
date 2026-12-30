"""
triune_measure_50_v34.py
Тонкая чистая read-only проекция «Прибор 3 x 50» (Материя / Информация / Мера)
поверх замкнутых слоёв QBit v3.4 Unified (0 байт изменений в эталонном ядре v1.5).

Закрытые инварианты (#97–#111, совместный аудит Gemini + Grok):
  1. Три независимые шкалы (0..50):
     - M_50 (Материя / kWh / Мастер):     50 * phi_I_min * I[kirchhoff_ok and not blackout]
     - I_50 (Информация / Эксергия / Инженер): 50 * min(1, eta_ex_t / eta_ex_0) * I[second_law_ok]
     - R_50 (Мера / EROI / Архитектор):   50 * min(1, r_e_maint, r_k, max(0, (eroi_op-1)/(eroi_target-1)))
  2. Анти-Гудхарт и закрытие «ложного покоя 40/50» [#109]:
     - Шкалы НИКОГДА не складываются в сумму 150: health_min_50 = min(M_50, I_50, R_50).
     - Любой дефицит S-1 (phi_i_min < 1.0), недоремонт S-3 (r_e_maint < 1.0), проедание
       фондов (r_k < 1.0) или критический EROI (eroi_op <= 3.0) даёт минимум DEFICIT и
       ставит Контур II на паузу (contour2_allowed = False), даже если шкала >= 40/50.
  3. Мульти-ролевое оповещение [#111]:
     - Поле active_alerts_roles содержит ВСЕ просевшие роли одновременно (MASTER / ENGINEER / ARCHITECT),
       исключая маскировку двойной или тройной аварии.
  4. Живые данные адаптера [#107, #110]:
     - project_adapter_tick_to_3x50() извлекает eta_ex_t и eroi_op напрямую из s3["meters"]
       (без фиктивных дефолтов) и fail-closed реагирует на missing/INCOMPLETE/INVALID.
  5. Кластер-трилистник Данбара (3 x 50 = 150) [#106]:
     - Сверка всех вершин cycle_edges с cell_populations;
     - Контроль пробоя коридора (> 150 Q) ДО и ПОСЛЕ неттинга (нельзя спрятать пробой неттингом!);
     - Пояс ARCHITECT_ZONE (100..150 Q) переводит кластер в DEFICIT (contour2_allowed = False).
"""

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import bridge_fsm as bf

EPS = 1e-12
EROI_CRITICAL_FLOOR = 3.0
DEFAULT_ETA_EX_0 = 0.50


def _req_num(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} должен быть конечным числом (не bool), получено: {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} должен быть конечным (не NaN/inf), получено: {val!r}")
    return f


def _req_bool(val: Any, name: str) -> bool:
    if not isinstance(val, bool):
        raise ValueError(f"{name} должен быть строгим bool, получено: {val!r}")
    return val


def classify_bridge_belt_50(balance_q: float, corridor_limit_q: float = 150.0) -> Dict[str, Any]:
    bal = _req_num(balance_q, "balance_q")
    lim = _req_num(corridor_limit_q, "corridor_limit_q")
    if lim <= EPS:
        raise ValueError("corridor_limit_q должен быть > 0")
    ab = abs(bal)
    t1, t2 = lim / 3.0, 2.0 * lim / 3.0
    if ab > lim + 1e-6:
        return {"status": "INVALID", "belt": "CORRIDOR_BREACH", "role": "ARCHITECT", "contour1_protected": True, "contour2_queued": True, "abs_balance_q": round(ab, 4), "limit_q": round(lim, 4)}
    if ab <= t1 + EPS:
        return {"status": "PASS", "belt": "MASTER_ZONE", "role": "MASTER", "contour1_protected": True, "contour2_queued": False, "abs_balance_q": round(ab, 4), "limit_q": round(lim, 4)}
    if ab <= t2 + EPS:
        return {"status": "PASS", "belt": "ENGINEER_ZONE", "role": "ENGINEER", "contour1_protected": True, "contour2_queued": False, "abs_balance_q": round(ab, 4), "limit_q": round(lim, 4)}
    return {"status": "DEFICIT", "belt": "ARCHITECT_ZONE", "role": "ARCHITECT", "contour1_protected": True, "contour2_queued": True, "abs_balance_q": round(ab, 4), "limit_q": round(lim, 4)}


def compute_triune_measure_50(
    *,
    phi_i_min: float,
    kirchhoff_ok: bool,
    blackout_detected: bool,
    eta_ex_t: float,
    eta_ex_0: float,
    second_law_ok: bool,
    r_e_maint: float,
    r_k: float,
    eroi_op: float,
    eroi_target: float = 10.0,
    bridge_balance_q: float = 0.0,
    corridor_limit_q: float = 150.0,
) -> Dict[str, Any]:
    phi = _req_num(phi_i_min, "phi_i_min")
    k_ok = _req_bool(kirchhoff_ok, "kirchhoff_ok")
    blk = _req_bool(blackout_detected, "blackout_detected")
    eta_t = _req_num(eta_ex_t, "eta_ex_t")
    eta_0 = _req_num(eta_ex_0, "eta_ex_0")
    s2_ok = _req_bool(second_law_ok, "second_law_ok")
    rem = _req_num(r_e_maint, "r_e_maint")
    rk_v = _req_num(r_k, "r_k")
    eroi = _req_num(eroi_op, "eroi_op")
    e_tgt = _req_num(eroi_target, "eroi_target")
    if phi < -EPS or phi > 1.0 + EPS:
        raise ValueError("phi_i_min должен лежать в [0, 1]")
    if eta_t < -EPS or eta_0 <= EPS or rem < -EPS or rk_v < -EPS or eroi < -EPS or e_tgt <= 1.0 + EPS:
        raise ValueError("Недопустимые физические границы входных параметров 3x50")

    m50 = 50.0 * max(0.0, min(1.0, phi)) * (1.0 if (k_ok and not blk) else 0.0)
    i50 = 50.0 * min(1.0, max(0.0, eta_t / eta_0)) * (1.0 if s2_ok else 0.0)
    eroi_norm = max(0.0, (eroi - 1.0) / (e_tgt - 1.0))
    r50 = 50.0 * min(1.0, max(0.0, rem), max(0.0, rk_v), eroi_norm)

    belt = classify_bridge_belt_50(bridge_balance_q, corridor_limit_q)
    s1_deficit = (phi < 1.0 - EPS) or blk
    s3_repro_deficit = (rem < 1.0 - EPS) or (rk_v < 1.0 - EPS) or (eroi <= EROI_CRITICAL_FLOOR + EPS)
    hard_deficit_lock = s1_deficit or s3_repro_deficit or (belt["belt"] == "ARCHITECT_ZONE")

    active_roles: List[str] = []
    alert_reasons: List[str] = []
    if (not k_ok) or blk or (phi < 1.0 - EPS) or (m50 < 40.0 - EPS):
        active_roles.append("MASTER")
        if not k_ok:
            alert_reasons.append("Кирхгоф: нарушение баланса шины (INVALID)")
        if blk:
            alert_reasons.append("Материя: блэкаут первичной генерации")
        if phi < 1.0 - EPS:
            alert_reasons.append(f"S-1: дефицит жизненного минимума (phi_I_min={phi:.3f} < 1.0)")
    if (not s2_ok) or (i50 < 40.0 - EPS) or (belt["belt"] == "ENGINEER_ZONE"):
        active_roles.append("ENGINEER")
        if not s2_ok:
            alert_reasons.append("Информация: нарушение 2-го закона / невалидные счётчики")
        if i50 < 40.0 - EPS:
            alert_reasons.append(f"Эксергия: просадка КПД узла (I_50={i50:.1f} < 40.0)")
        if belt["belt"] == "ENGINEER_ZONE":
            alert_reasons.append(f"Мост в поясе Инженера ({belt['abs_balance_q']:.1f} Q): автонеттинг / кольцо")
    if s3_repro_deficit or (r50 < 40.0 - EPS) or (belt["belt"] in ("ARCHITECT_ZONE", "CORRIDOR_BREACH")):
        active_roles.append("ARCHITECT")
        if rem < 1.0 - EPS:
            alert_reasons.append(f"S-3: недоремонт энергобазы (R_E_maint={rem:.3f} < 1.0)")
        if rk_v < 1.0 - EPS:
            alert_reasons.append(f"S-3: проедание основных фондов (R_K={rk_v:.3f} < 1.0)")
        if eroi <= EROI_CRITICAL_FLOOR + EPS:
            alert_reasons.append(f"Мера: критический EROI ({eroi:.2f} <= {EROI_CRITICAL_FLOOR:.1f})")
        elif r50 < 40.0 - EPS:
            alert_reasons.append(f"Мера: просадка запаса EROI (R_50={r50:.1f} < 40.0)")
        if belt["belt"] == "CORRIDOR_BREACH":
            alert_reasons.append(f"Мост: пробой коридора ({belt['abs_balance_q']:.1f} > {belt['limit_q']:.1f} Q)")
        elif belt["belt"] == "ARCHITECT_ZONE":
            alert_reasons.append(f"Мост в поясе Архитектора ({belt['abs_balance_q']:.1f} Q): пауза C2 + Вектор 8")

    axes = [("MATTER_KWH", "MASTER", m50), ("INFO_EXERGY", "ENGINEER", i50), ("MEASURE_EROI", "ARCHITECT", r50)]
    axes.sort(key=lambda x: x[2])
    worst_axis, primary_role, h_min = axes[0]

    if belt["status"] == "INVALID" or (not k_ok) or (not s2_ok):
        status, zone = "INVALID", "RED"
        if belt["status"] == "INVALID" and h_min >= 40.0 - EPS:
            primary_role = "ARCHITECT"
        elif (not k_ok):
            primary_role = "MASTER"
        elif (not s2_ok) and m50 > 0.0:
            primary_role = "ENGINEER"
    elif (h_min >= 40.0 - EPS) and (not hard_deficit_lock):
        status, zone = "PASS", "GREEN"
        primary_role = "ALL_CALM" if belt["belt"] == "MASTER_ZONE" else belt["role"]
    elif h_min >= 25.0 - EPS:
        status, zone = "DEFICIT", "YELLOW"
        if hard_deficit_lock and h_min >= 40.0 - EPS:
            if s1_deficit:
                primary_role = "MASTER"
            elif s3_repro_deficit or belt["belt"] == "ARCHITECT_ZONE":
                primary_role = "ARCHITECT"
    else:
        status, zone = "DEFICIT", "RED"

    return {
        "M_50": round(m50, 2),
        "I_50": round(i50, 2),
        "R_50": round(r50, 2),
        "health_min_50": round(h_min, 2),
        "compensatory_sum_forbidden": True,
        "status": status,
        "zone": zone,
        "worst_axis": worst_axis,
        "addressed_role": primary_role,
        "active_alerts_roles": active_roles,
        "alert_reasons": alert_reasons,
        "bridge_belt": belt,
        "contour1_protected": True,
        "contour2_allowed": (status == "PASS") and (not belt["contour2_queued"]),
    }


def evaluate_dunbar_triad_cluster(
    cell_populations: Mapping[str, int],
    cycle_edges: Sequence[Tuple[str, str, bf.AdaptiveHysteresisBridge]],
    max_per_cell: int = 50,
    max_cluster_total: int = 150,
    dry_run_netting: bool = True,
) -> Dict[str, Any]:
    if not isinstance(cell_populations, Mapping) or len(cell_populations) < 3:
        raise ValueError("Трилистник Данбара требует минимум 3 ячейки")
    if isinstance(max_per_cell, bool) or not isinstance(max_per_cell, int) or max_per_cell < 1:
        raise ValueError("max_per_cell должен быть целым >= 1")
    if isinstance(max_cluster_total, bool) or not isinstance(max_cluster_total, int) or max_cluster_total < max_per_cell:
        raise ValueError("max_cluster_total некорректен")
    if not isinstance(dry_run_netting, bool):
        raise ValueError("dry_run_netting должен быть bool")

    total_people = 0
    oversized: List[str] = []
    for cid, pop in cell_populations.items():
        if isinstance(pop, bool) or not isinstance(pop, int) or pop < 1:
            raise ValueError(f"Население ячейки '{cid}' должно быть целым >= 1")
        total_people += pop
        if pop > max_per_cell:
            oversized.append(cid)

    for u, v, _ in cycle_edges:
        if u not in cell_populations or v not in cell_populations:
            raise ValueError(f"Ребро кольца ({u} -> {v}) ссылается на ячейку вне cell_populations")

    pre_belts = {br.bridge_id: classify_bridge_belt_50(br.b1_balance_q, br.corridor_limit_q) for _, _, br in cycle_edges}
    pre_breach = any(b["status"] == "INVALID" for b in pre_belts.values())
    if pre_breach and (not dry_run_netting):
        net_res = bf.multilateral_cycle_netting(cycle_edges, commit=False)
    else:
        net_res = bf.multilateral_cycle_netting(cycle_edges, commit=(not dry_run_netting))

    belts = {br.bridge_id: classify_bridge_belt_50(br.b1_balance_q, br.corridor_limit_q) for _, _, br in cycle_edges}
    dunbar_ok = (len(oversized) == 0) and (total_people <= max_cluster_total)
    any_breach = pre_breach or any(b["status"] == "INVALID" for b in belts.values())
    any_belt_deficit = any(b["status"] == "DEFICIT" for b in belts.values())
    status = "INVALID" if any_breach else ("PASS" if (dunbar_ok and not any_belt_deficit) else "DEFICIT")
    return {
        "status": status,
        "total_participants": total_people,
        "dunbar_scale_ok": dunbar_ok,
        "oversized_cells": oversized,
        "pre_netting_breach": pre_breach,
        "bridge_belts": belts,
        "ring_netting": net_res,
        "contour2_allowed": (status == "PASS"),
    }


def project_adapter_tick_to_3x50(
    adapter_res: Mapping[str, Any],
    *,
    eta_ex_t: Optional[float] = None,
    eta_ex_0: Optional[float] = None,
    eroi_op: Optional[float] = None,
    eroi_target: float = 10.0,
    bridge_balance_q: float = 0.0,
    corridor_limit_q: float = 150.0,
) -> Dict[str, Any]:
    s1 = adapter_res.get("s1", {}) if isinstance(adapter_res, Mapping) else {}
    s2 = adapter_res.get("s2", {}) if isinstance(adapter_res, Mapping) else {}
    s3 = adapter_res.get("s3", {}) if isinstance(adapter_res, Mapping) else {}
    verdict = adapter_res.get("verdict", {}) if isinstance(adapter_res, Mapping) else {}
    meters = s3.get("meters", {}) if isinstance(s3, Mapping) else {}
    m_st = meters.get("status") if isinstance(meters, Mapping) else None

    sec_ok = (m_st in ("PASS", "DEFICIT"))
    blk = bool(meters.get("blackout_detected", False)) if isinstance(meters, Mapping) else True

    if eta_ex_t is None:
        if isinstance(meters, Mapping):
            net_ex = float(meters.get("total_primary_net_ex_kwh", 0.0) or 0.0)
            use_ex = float(meters.get("total_primary_useful_ex_kwh", 0.0) or 0.0)
            eta_live = (use_ex / net_ex) if net_ex > EPS else 0.0
        else:
            eta_live = 0.0
    else:
        eta_live = eta_ex_t

    # Единая прозрачная база eta_ex_0 (устраняет расхождение 0.89 vs 0.50 перед полевым микрочеком):
    # приоритет: явный аргумент eta_ex_0 -> passport_eta_ex_0 из meters -> DEFAULT_ETA_EX_0 (0.50).
    if eta_ex_0 is not None:
        eta_base = eta_ex_0
    elif isinstance(meters, Mapping) and meters.get("passport_eta_ex_0") is not None:
        eta_base = meters["passport_eta_ex_0"]
    else:
        eta_base = DEFAULT_ETA_EX_0

    if eroi_op is None:
        if isinstance(meters, Mapping):
            eg = float(meters.get("total_primary_gross_kwh", 0.0) or 0.0)
            es = float(meters.get("total_primary_self_kwh", 0.0) or 0.0)
            eroi_live = (eg / es) if (eg > EPS and es > EPS) else 0.0
        else:
            eroi_live = 0.0
    else:
        eroi_live = eroi_op

    out = compute_triune_measure_50(
        phi_i_min=float(s1.get("phi_I_min", 0.0)) if isinstance(s1, Mapping) else 0.0,
        kirchhoff_ok=bool(s3.get("kirchhoff_ok", False)) if isinstance(s3, Mapping) else False,
        blackout_detected=blk,
        eta_ex_t=eta_live,
        eta_ex_0=eta_base,
        second_law_ok=sec_ok,
        r_e_maint=float(s3.get("energy", {}).get("R_E_maint", 0.0)) if isinstance(s3, Mapping) else 0.0,
        r_k=float(s3.get("capital", {}).get("reproduction_ratio_K", 0.0)) if isinstance(s3, Mapping) else 0.0,
        eroi_op=eroi_live,
        eroi_target=eroi_target,
        bridge_balance_q=bridge_balance_q,
        corridor_limit_q=corridor_limit_q,
    )
    out["derived_live_telemetry"] = {
        "eta_ex_t": round(eta_live, 4),
        "eta_ex_0": round(eta_base, 4),
        "eroi_op": round(eroi_live, 4),
        "from_meters": (eta_ex_t is None and eroi_op is None),
    }
    # Fail-closed сверка со статусами всех трёх слоёв (S-1 / S-2 / S-3) и сводным verdict:
    # Прибор 3x50 никогда не имеет права показать PASS / contour2_allowed=True при сбое
    # core_lock, crypto, ОГАС, смен S-2, vector8_required или INVALID/INCOMPLETE/DEFICIT любого слоя!
    rank = {"PASS": 0, "DEFICIT": 1, "INCOMPLETE": 2, "INVALID": 3}
    valid_st = set(rank.keys())
    s1_st = s1.get("status") if isinstance(s1, Mapping) else None
    s2_st = s2.get("status") if isinstance(s2, Mapping) else None
    s3_st = s3.get("status") if isinstance(s3, Mapping) else None
    v_st = verdict.get("overall_status") if isinstance(verdict, Mapping) else None

    def _add_alert(role: str, reason: str) -> None:
        if role not in out["active_alerts_roles"]:
            out["active_alerts_roles"].append(role)
        if reason not in out["alert_reasons"]:
            out["alert_reasons"].append(reason)

    ext_st = out["status"]
    if isinstance(s3, Mapping):
        if s3.get("core_lock_ok") is False:
            ext_st = "INVALID"
            _add_alert("ARCHITECT", "Ядро v1.5: нарушен SHA-256 замок эталонной Меры (INVALID)")
        if s3.get("crypto_ok") is False:
            ext_st = "INVALID"
            _add_alert("ENGINEER", "S-3: недействительная криптоподпись / MAC телеметрии (INVALID)")
        if s3.get("ogas_audit_required") is True:
            ext_st = "INVALID"
            _add_alert("MASTER", "S-3: требуется очный аудит ОГАС L3 (INVALID)")
        if s3.get("vector8_required") is True:
            if rank[ext_st] < rank["DEFICIT"]:
                ext_st = "DEFICIT"
            _add_alert("ENGINEER", "S-3: требуется независимый свидетель Вектора 8 (MAINTENANCE_MANDATE / Hardship)")

    for lbl, st_val, role_map in (
        ("S-1", s1_st, "MASTER"),
        ("S-2", s2_st, "ENGINEER"),
        ("S-3", s3_st, "ARCHITECT"),
        ("verdict", v_st, "ARCHITECT"),
    ):
        if st_val is None:
            continue
        if st_val not in valid_st:
            ext_st = "INVALID"
            _add_alert(role_map, f"{lbl}: неизвестный статус '{st_val}' (INVALID)")
        elif rank[st_val] > rank[ext_st]:
            ext_st = st_val
        if st_val != "PASS":
            _add_alert(role_map, f"{lbl}: статус контура {st_val}")

    if isinstance(verdict, Mapping) and verdict.get("development_unlocked") is False and ext_st == "PASS":
        ext_st = "DEFICIT"
        _add_alert("ARCHITECT", "verdict: development_unlocked=False блокирует Контур II")

    if ext_st != out["status"]:
        out["status"] = ext_st
        out["zone"] = "RED" if ext_st == "INVALID" else "YELLOW"
        out["contour2_allowed"] = False
        if out["addressed_role"] == "ALL_CALM" and out["active_alerts_roles"]:
            out["addressed_role"] = out["active_alerts_roles"][0]
    return out


def main() -> None:
    ok_day = compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.10, r_k=1.05, eroi_op=10.0, bridge_balance_q=20.0)
    assert ok_day["status"] == "PASS" and ok_day["health_min_50"] == 50.0 and ok_day["addressed_role"] == "ALL_CALM" and ok_day["active_alerts_roles"] == []
    no_false_calm = compute_triune_measure_50(phi_i_min=0.85, kirchhoff_ok=True, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=True, r_e_maint=1.10, r_k=1.05, eroi_op=10.0)
    assert no_false_calm["status"] == "DEFICIT" and (not no_false_calm["contour2_allowed"]) and "MASTER" in no_false_calm["active_alerts_roles"]
    triple = compute_triune_measure_50(phi_i_min=1.0, kirchhoff_ok=False, blackout_detected=False, eta_ex_t=0.50, eta_ex_0=0.50, second_law_ok=False, r_e_maint=1.0, r_k=1.0, eroi_op=10.0, bridge_balance_q=160.0)
    assert triple["status"] == "INVALID" and set(triple["active_alerts_roles"]) == {"MASTER", "ENGINEER", "ARCHITECT"}
    print(f"[TRIUNE 3x50 HARDENED PASS] Calm=50|50|50 | FalseCalmLock(phi=0.85)->DEFICIT | TripleAlerts={triple['active_alerts_roles']}")


if __name__ == "__main__":
    main()
