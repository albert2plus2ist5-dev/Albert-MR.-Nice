"""
qbit_s3_and_contour_v34.py
Сводный агрегатор слоя S-3 (v3.4 hardened, pure ASCII теги "S-3", "S-2", "S-1")
и финальный трёхслойный гейт `evaluate_three_layer_verdict_v34`.
"""

from typing import Any, Dict, List, Mapping, Optional

from statements_core_v1 import Vector8Witness
import qbit_s123_pilot_validator_v3_2 as v32
from qbit_s123_pilot_validator_v3_2 import LayerStatus, _strict_float


def audit_energy_reproduction_v34(
    e_gross_inflow: float,
    e_self_needs: float,
    e_losses: float,
    e_c1_required: float,
    e_useful_delivered: float,
    e_reinv_actual: float,
    e_maint_required_endog: float,
    e_ext_leak: float = 0.0,
    buffer_draw_used: float = 0.0,
    e_storage_charge: float = 0.0,
    balance_tol_rel: float = 1e-3,
    *,
    seasonal_buffer_window: bool = False,
    buffer_start_kwh: float = 0.0,
    buffer_end_kwh: float = 0.0,
    buffer_decay_kwh: float = 0.0,
    min_phi_i: Optional[float] = None,
    e_c1_delivered: Optional[float] = None,
) -> Dict[str, Any]:
    def _invalid(reason: str) -> Dict[str, Any]:
        return {
            "status": LayerStatus.INVALID.value, "sustainable": False, "passed": False,
            "e_gross_inflow": float("nan"), "e_net_available": 0.0,
            "R_E_maint": 0.0, "R_E_tech": 0.0, "delta_E_phys": float("nan"),
            "buffer_draw": False, "unaccounted_energy_kwh": float("nan"),
            "reasons": [reason],
        }

    if not isinstance(seasonal_buffer_window, bool):
        return _invalid("параметр seasonal_buffer_window должен иметь строгий тип bool")

    ok_sc, sc = _strict_float(e_storage_charge)
    ok_eg, eg = _strict_float(e_gross_inflow)
    ok_es, es = _strict_float(e_self_needs)
    ok_el, el = _strict_float(e_losses)
    ok_eu, eu = _strict_float(e_useful_delivered)
    ok_er, er = _strict_float(e_reinv_actual)
    ok_ek, ek = _strict_float(e_ext_leak)
    ok_bd, bd = _strict_float(buffer_draw_used)
    ok_bs, bs = _strict_float(buffer_start_kwh)
    ok_be, be = _strict_float(buffer_end_kwh)
    ok_bl, bl = _strict_float(buffer_decay_kwh)
    ok_tol, btol = _strict_float(balance_tol_rel)

    c1d: Optional[float] = None
    if seasonal_buffer_window:
        if min_phi_i is None:
            return _invalid("в сезонном окне (seasonal_buffer_window=True) обязателен параметр min_phi_i")
        ok_mp, mp = _strict_float(min_phi_i)
        if not ok_mp or mp < 0.0 or mp > 1.0 + 1e-12:
            return _invalid("некорректный параметр min_phi_i (ожидается конечное число в [0, 1])")
        if e_c1_delivered is not None:
            ok_c1d, c1d_val = _strict_float(e_c1_delivered)
            if not ok_c1d or c1d_val < 0.0:
                return _invalid("некорректный параметр e_c1_delivered (ожидается конечное число >= 0)")
            c1d = c1d_val
    else:
        if min_phi_i is not None or e_c1_delivered is not None:
            return _invalid("параметры min_phi_i / e_c1_delivered переданы при seasonal_buffer_window=False")
        mp = 1.0

    if (
        not all((ok_sc, ok_eg, ok_es, ok_el, ok_eu, ok_er, ok_ek, ok_bd, ok_bs, ok_be, ok_bl, ok_tol))
        or sc < 0.0 or bd < 0.0 or bs < 0.0 or be < 0.0 or bl < 0.0 or btol < 0.0 or btol > 0.1
    ):
        return _invalid("некорректные, булевы или отрицательные параметры энергетического баланса")

    if (not seasonal_buffer_window) and (bs > 0.0 or be > 0.0 or bl > 0.0):
        return _invalid("параметры сезонного буфера (start/end/decay) переданы при seasonal_buffer_window=False")

    # В однотактовом режиме любой buffer_draw > 0 -> DEFICIT, а одновременные draw и charge -> INVALID.
    # В сезонном окне (seasonal_buffer_window=True):
    #   - проеданием считается только чистое истощение запаса (B_end < B_start);
    #   - потери хранения buffer_decay_kwh включаются в реальные физические потери (e_losses + buffer_decay_kwh),
    #     поэтому e_net_available, R_E_tech и delta_E_phys честно учитывают 2-й закон хранения.
    if seasonal_buffer_window:
        net_depletion = max(0.0, bs - be)
        v32_bd = net_depletion
        v32_losses = el + bl
    else:
        net_depletion = bd
        v32_bd = bd
        v32_losses = el

    base = v32.audit_energy_reproduction_v32(
        e_gross_inflow=eg, e_self_needs=es, e_losses=v32_losses,
        e_c1_required=e_c1_required, e_useful_delivered=eu,
        e_reinv_actual=er, e_maint_required_endog=e_maint_required_endog,
        e_ext_leak=ek, buffer_draw_used=v32_bd,
    )
    base["e_gross_inflow"] = round(eg, 4)
    base["e_losses"] = round(el, 4)
    base["e_net_before_losses"] = round(eg - es, 4)
    base["e_storage_charge"] = round(sc, 4)

    if (not seasonal_buffer_window) and bd > 1e-9 and sc > 1e-9:
        base["status"] = LayerStatus.INVALID.value
        base["sustainable"] = False
        base["passed"] = False
        base["unaccounted_energy_kwh"] = 0.0
        base["reasons"] = ["недопустимо одновременное проедание (buffer_draw > 0) и заряд (e_storage_charge > 0) одного буфера"]
        return base

    if base["status"] == LayerStatus.INVALID.value:
        base["unaccounted_energy_kwh"] = float("nan")
        return base

    e_net = eg - es - el
    tol = max(1e-2, abs(e_net) * btol)

    if seasonal_buffer_window:
        base["seasonal_buffer_window"] = True
        base["buffer_start_kwh"] = round(bs, 4)
        base["buffer_end_kwh"] = round(be, 4)
        base["buffer_decay_kwh"] = round(bl, 4)
        base["e_losses_with_storage_decay"] = round(el + bl, 4)
        base["buffer_drawn_gross_kwh"] = round(bd, 4)
        base["net_buffer_depletion_kwh"] = round(net_depletion, 4)

        if max(bs, sc, bd) > 1e-9 and bl <= 0.0:
            base["status"] = LayerStatus.INVALID.value
            base["sustainable"] = False
            base["passed"] = False
            base["unaccounted_energy_kwh"] = 0.0
            base["reasons"] = [
                "нарушение 2-го закона хранения: при ненулевом запасе или обороте буфера потери buffer_decay_kwh должны быть > 0"
            ]
            return base

        buf_err = (bs + sc - bd - bl) - be
        buf_tol = max(1e-2, max(bs, be, sc, bd, 1.0) * btol)
        if abs(buf_err) > buf_tol:
            base["status"] = LayerStatus.INVALID.value
            base["sustainable"] = False
            base["passed"] = False
            base["unaccounted_energy_kwh"] = round(buf_err, 4)
            base["reasons"] = [
                f"нарушение баланса сезонного буфера: (B_start+charge-draw-decay)-B_end = {buf_err:+.2f} кВт·ч"
            ]
            return base

        # 1-й закон в сезонном окне: e_net + B_start == eu + er + ek + bl + B_end
        unacc = (e_net + bs) - (eu + er + ek + bl + be)
        base["unaccounted_energy_kwh"] = round(unacc, 4)
        if abs(unacc) > tol:
            base["status"] = LayerStatus.INVALID.value
            base["sustainable"] = False
            base["passed"] = False
            base["reasons"] = [
                f"нарушение двустороннего 1-го закона в сезонном окне: небаланс {unacc:+.2f} кВт·ч (допуск ±{tol:.2f})"
            ]
            return base

        extra_deficit_reasons: List[str] = []

        # Математическая согласованность e_c1_delivered и min_phi_i (строгий допуск 1e-3 кВт·ч как в v32)
        if c1d is not None:
            if c1d > eu + 1e-3 or c1d > e_c1_required + 1e-3:
                base["status"] = LayerStatus.INVALID.value
                base["sustainable"] = False
                base["passed"] = False
                base["reasons"] = [
                    f"противоречие e_c1_delivered={c1d:.2f}: должно быть <= e_useful ({eu:.2f}) и <= e_c1_required ({e_c1_required:.2f})"
                ]
                return base
            base["e_c1_delivered_kwh"] = round(c1d, 4)
            base["e_c1_shortfall_kwh"] = round(max(0.0, e_c1_required - c1d), 4)
            if mp * e_c1_required > c1d + 1e-3:
                base["status"] = LayerStatus.INVALID.value
                base["sustainable"] = False
                base["passed"] = False
                base["reasons"] = [
                    f"противоречие: min_phi_i={mp:.6f} превышает среднее покрытие Контура I e_c1_delivered/e_c1_required={c1d / e_c1_required:.6f}"
                ]
                return base
            if e_c1_required - c1d > 1e-3:
                extra_deficit_reasons.append(
                    f"накопленная недопоставка Контура I: {e_c1_required - c1d:.2f} кВт·ч"
                )
        elif mp * e_c1_required > eu + 1e-3:
            base["status"] = LayerStatus.INVALID.value
            base["sustainable"] = False
            base["passed"] = False
            base["reasons"] = [
                f"противоречие: min_phi_i={mp:.6f} превышает максимально возможное среднее покрытие e_useful/e_c1={eu / e_c1_required:.6f}"
            ]
            return base

        # Некомпенсаторный замок Либиха по худшему циклу (без замазывания летним избытком)
        if mp < 1.0 - 1e-9:
            extra_deficit_reasons.append(
                f"некомпенсаторный дефицит Контура I в худшем цикле: min_phi_i={mp:.3f} < 1.000"
            )

        if extra_deficit_reasons:
            if base["status"] == LayerStatus.PASS.value:
                base["status"] = LayerStatus.DEFICIT.value
                base["sustainable"] = False
                base["passed"] = False
                base["reasons"] = extra_deficit_reasons
            else:
                base["reasons"] = list(base.get("reasons", [])) + extra_deficit_reasons
        return base

    avail = e_net + bd
    allocated = eu + er + ek + sc
    unacc = avail - allocated
    base["unaccounted_energy_kwh"] = round(unacc, 4)

    if abs(unacc) > tol:
        base["status"] = LayerStatus.INVALID.value
        base["sustainable"] = False
        base["passed"] = False
        base["reasons"] = [
            f"нарушение двустороннего 1-го закона: неучтённый небаланс {unacc:+.2f} кВт·ч (допуск ±{tol:.2f})"
        ]
    return base

def evaluate_s3_physical_layer_v34(
    *,
    core_lock_ok: bool,
    meters_res: Mapping[str, Any],
    ogas_res: Mapping[str, Any],
    kirchhoff_res: Mapping[str, Any],
    crypto_res: Mapping[str, Any],
    energy_res: Mapping[str, Any],
    capital_res: Mapping[str, Any],
    bernstein_res: Optional[Mapping[str, Any]] = None,
    hardship_res: Optional[Mapping[str, Any]] = None,
    fisher_res: Optional[Mapping[str, Any]] = None,
    cross_balance_tol: float = 0.05,
    enforce_cross_balance: bool = True,
) -> Dict[str, Any]:
    valid_st = {x.value for x in LayerStatus}
    sub_list = [
        LayerStatus.PASS.value if core_lock_ok is True else LayerStatus.INVALID.value,
        str(meters_res.get("status", LayerStatus.INVALID.value)),
        str(ogas_res.get("status", LayerStatus.INVALID.value)),
        str(kirchhoff_res.get("status", LayerStatus.INVALID.value)),
        str(crypto_res.get("status", LayerStatus.INVALID.value)),
        str(energy_res.get("status", LayerStatus.INVALID.value)),
        str(capital_res.get("status", LayerStatus.INVALID.value)),
    ]
    if bernstein_res is not None:
        sub_list.append(str(bernstein_res.get("status", LayerStatus.INVALID.value)))
    if hardship_res is not None:
        sub_list.append(str(hardship_res.get("status", LayerStatus.INVALID.value)))

    cross_errs: List[str] = []
    if enforce_cross_balance:
        m_net_ex = meters_res.get("total_primary_net_ex_kwh", meters_res.get("total_e_net_ex_kwh"))
        m_net_raw = meters_res.get("total_primary_net_kwh", meters_res.get("total_e_net_kwh"))
        k_bus_out = kirchhoff_res.get("sum_bus_out")
        e_net_aud = energy_res.get("e_net_before_losses", energy_res.get("e_net_available"))

        ok_mn, mn_raw = _strict_float(m_net_raw)
        ok_mx, mn_ex = _strict_float(m_net_ex)
        ok_kb, kb_out = _strict_float(k_bus_out)
        ok_en, en_aud = _strict_float(e_net_aud)

        m_gx_raw = meters_res.get("total_primary_gross_ex_kwh", meters_res.get("total_primary_gross_kwh"))
        e_g_raw = energy_res.get("e_gross_inflow")
        ok_mgx, mgx = _strict_float(m_gx_raw)
        ok_egx, egx = _strict_float(e_g_raw)

        if not all((ok_mn, ok_mx, ok_kb, ok_en)):
            cross_errs.append("отсутствуют обязательные числовые потоки (meters/kirchhoff/energy) для перекрёстной сверки S-3")
        else:
            if kb_out > mn_raw * (1.0 + cross_balance_tol) + 1.0:
                cross_errs.append(f"шина Кирхгофа ({kb_out:.1f}) > первичной нетто-генерации счётчиков ({mn_raw:.1f})")
            if en_aud > mn_ex * (1.0 + cross_balance_tol) + 1.0:
                cross_errs.append(f"energy_res e_net ({en_aud:.1f}) > первичной эксергии счётчиков ({mn_ex:.1f})")
            elif mn_ex > 1.0 and abs(en_aud - mn_ex) > max(1.0, cross_balance_tol * mn_ex):
                cross_errs.append(f"расхождение energy_res ({en_aud:.1f}) и счётчиков ({mn_ex:.1f}) > {cross_balance_tol:.0%}")

        if ok_mgx and ok_egx:
            if mgx > 1.0 and abs(egx - mgx) > max(1.0, cross_balance_tol * mgx):
                cross_errs.append(f"расхождение e_gross_inflow ({egx:.1f}) и брутто-эксергии счётчиков ({mgx:.1f}) > {cross_balance_tol:.0%}")
        elif (m_gx_raw is None) or (e_g_raw is None) or (not ok_mgx) or (not ok_egx):
            cross_errs.append("отсутствуют обязательные поля брутто-эксергии (total_primary_gross_ex_kwh / e_gross_inflow)")

    cross_balance_ok = (len(cross_errs) == 0)
    if not cross_balance_ok:
        sub_list.append(LayerStatus.INVALID.value)

    if any((s == LayerStatus.INVALID.value) or (s not in valid_st) for s in sub_list):
        st = LayerStatus.INVALID.value
    elif any(s == LayerStatus.INCOMPLETE.value for s in sub_list):
        st = LayerStatus.INCOMPLETE.value
    elif any(s == LayerStatus.DEFICIT.value for s in sub_list):
        st = LayerStatus.DEFICIT.value
    else:
        st = LayerStatus.PASS.value

    ogas_audit = bool(
        ogas_res.get("ogas_audit_required", False)
        or kirchhoff_res.get("ogas_audit_required", False)
        or (bernstein_res is not None and bernstein_res.get("ogas_audit_required", False))
    )
    buf_draw = bool(energy_res.get("buffer_draw", False))
    v8_req = bool(
        ogas_audit
        or buf_draw
        or (hardship_res is not None and hardship_res.get("vector8_required", False))
    )
    meters_ok = meters_res.get("status") == LayerStatus.PASS.value and meters_res.get("passed") is True
    kirch_ok = kirchhoff_res.get("status") == LayerStatus.PASS.value and kirchhoff_res.get("kirchhoff_ok") is True
    crypto_ok = crypto_res.get("status") == LayerStatus.PASS.value and crypto_res.get("crypto_ok") is True

    if (ogas_audit or not cross_balance_ok) and st == LayerStatus.PASS.value:
        st = LayerStatus.INVALID.value
    if (buf_draw or v8_req) and st == LayerStatus.PASS.value:
        st = LayerStatus.DEFICIT.value

    passed = (st == LayerStatus.PASS.value)
    return {
        "layer": "S-3",
        "status": st,
        "passed": passed,
        "sustainable": passed,
        "core_lock_ok": bool(core_lock_ok is True),
        "meters_verified": meters_ok,
        "kirchhoff_ok": kirch_ok,
        "crypto_ok": crypto_ok,
        "cross_balance_ok": cross_balance_ok,
        "cross_balance_errors": cross_errs,
        "ogas_audit_required": ogas_audit,
        "buffer_draw": buf_draw,
        "vector8_required": v8_req,
        "fisher_drift_warning": bool(fisher_res.get("fisher_drift_warning", False)) if fisher_res else False,
        "meters": dict(meters_res),
        "ogas": dict(ogas_res),
        "kirchhoff": dict(kirchhoff_res),
        "crypto": dict(crypto_res),
        "energy": dict(energy_res),
        "capital": dict(capital_res),
    }


def evaluate_three_layer_verdict_v34(
    s3_physical: Mapping[str, Any],
    s2_production: Mapping[str, Any],
    s1_sufficiency: Mapping[str, Any],
    *,
    vector8_witness: Optional[Vector8Witness] = None,
    forbidden_operator_id: str = "",
) -> Dict[str, Any]:
    valid_st = {x.value for x in LayerStatus}
    resolved: Dict[str, str] = {}
    inconsistencies = []

    for exp_tag, payload in (("S-3", s3_physical), ("S-2", s2_production), ("S-1", s1_sufficiency)):
        if not isinstance(payload, Mapping):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: ожидался словарь")
            continue
        if payload.get("layer") != exp_tag:
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"подмена слоя: на месте '{exp_tag}' получен '{payload.get('layer')}'")
            continue
        st = payload.get("status")
        pf = payload.get("passed")
        if st not in valid_st or not isinstance(pf, bool) or ((st == LayerStatus.PASS.value) != pf):
            resolved[exp_tag] = LayerStatus.INVALID.value
            inconsistencies.append(f"{exp_tag}: противоречие status='{st}' и passed={pf}")
            continue
        if exp_tag == "S-3" and st == LayerStatus.PASS.value:
            req_true = ("sustainable", "core_lock_ok", "meters_verified", "kirchhoff_ok", "crypto_ok", "cross_balance_ok")
            for k in req_true:
                if payload.get(k) is not True:
                    resolved[exp_tag] = LayerStatus.INVALID.value
                    inconsistencies.append(f"S-3: PASS противоречит {k}={payload.get(k)}")
                    break
            else:
                for k in ("ogas_audit_required", "buffer_draw", "vector8_required"):
                    if payload.get(k) is True:
                        resolved[exp_tag] = LayerStatus.INVALID.value
                        inconsistencies.append(f"S-3: PASS противоречит {k}=True")
                        break
            if exp_tag in resolved:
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

    v8_needed = bool(s3_physical.get("vector8_required", False)) if isinstance(s3_physical, Mapping) else True
    if v8_needed:
        v8_ok = (vector8_witness is not None) and vector8_witness.allows_release(forbidden_operator_id=forbidden_operator_id)
    else:
        v8_ok = True
        if vector8_witness is not None and not vector8_witness.allows_release(forbidden_operator_id=forbidden_operator_id):
            v8_ok = False

    unlocked = (overall == LayerStatus.PASS.value) and v8_ok
    return {
        "overall_status": overall,
        "overall_passed": (overall == LayerStatus.PASS.value),
        "vector8_required": v8_needed,
        "vector8_witness_ok": v8_ok,
        "development_unlocked": unlocked,
        "contour1_access": True,
        "hh_b1_debt": 0.0,
        "layers": resolved,
        "inconsistencies": inconsistencies,
    }
