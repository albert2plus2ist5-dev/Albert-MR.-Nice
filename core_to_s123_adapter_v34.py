"""
core_to_s123_adapter_v34.py
Настоящий read-only адаптер сквозной интеграции:
извлекает реальные физические потоки, генерацию, фонды V_base, ремонт, списания,
выполнение Tier 1 / Tier 1.5 и индекс Фишера НАПРЯМУЮ из живого экземпляра ядра
`QBitСетьV15` (без правки ядра!) и прогоняет их через полный 3-слойный контур v3.4.
"""

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional
import numpy as np

import kirchhoff_crypto_v34 as kc
import qbit_s123_pilot_validator_v3_2 as v32
from qbit_s123_pilot_validator_v3_2 import EPS
import qbit_s12_layer_v3_4 as s12
import qbit_s3_and_contour_v34 as s3c
import qbit_s3_meters_v3_4 as s3m
from statements_core_v1 import Vector8Witness


@dataclass
class CoreTickSnapshot:
    t: int
    day: str
    v_base_prev: float
    v_base_curr: float
    c_paid_delta: float
    c_writ_delta: float
    demont_delta: float
    delta_mod_step: float
    delta_rot_step: float
    power_es1_phys: float
    power_es2_phys: float
    power_self_phys: float
    a1: float
    a15: float
    hh_b1: float
    i_r: float
    in_crisis: bool


class CoreToS123AdapterV34:
    """Связывает неизменяемое ядро QBitСетьV15 с боевыми модулями S-3 / S-2 / S-1 v3.4."""

    def __init__(self, sim: Any, hmac_secret: bytes, cell_id: str = "CELL-FL-01"):
        self.sim = sim
        self.hmac_secret = hmac_secret
        self.cell_id = cell_id
        self.replay_guard = kc.MeterReplayGuard()
        self.merkle = kc.MerkleLogV34(hash_id="sha256")
        self._prev_v_base = float(np.sum(sim.V_base))
        self._prev_paid = float(sim.аудит["ремонт_деньгами"])
        self._prev_writ = float(sim.аудит["ремонт_списано"])
        self._prev_dem = float(sim.аудит["демонтаж_потери_узлов"])
        self._prev_dmod = float(sim.аудит["потери_delta_mod"])
        self._prev_drot = float(sim.аудит["потери_delta_rot"])
        self._passport = {
            "Электростанция_1": ("electricity",),
            "Электростанция_2": ("electricity",),
            "Холодильник_Больница": ("cooling",),
        }

    def capture_step(self, t: int, day: str, step_row: Mapping[str, Any]) -> CoreTickSnapshot:
        sim = self.sim
        v_curr = float(np.sum(sim.V_base))
        paid_now = float(sim.аудит["ремонт_деньгами"])
        writ_now = float(sim.аудит["ремонт_списано"])
        dem_now = float(sim.аудит["демонтаж_потери_узлов"])
        dmod_now = float(sim.аудит["потери_delta_mod"])
        drot_now = float(sim.аудит["потери_delta_rot"])

        es1 = float(sim._last_q_total_phys[0])
        es2 = float(sim._last_q_total_phys[1])
        z_sh = sim._last_Z_eff_shares
        self_int = float(z_sh[0, 1] * es2 + z_sh[1, 0] * es1) + 0.05 * (es1 + es2)

        snap = CoreTickSnapshot(
            t=t, day=day,
            v_base_prev=self._prev_v_base, v_base_curr=v_curr,
            c_paid_delta=max(0.0, paid_now - self._prev_paid),
            c_writ_delta=max(0.0, writ_now - self._prev_writ),
            demont_delta=max(0.0, dem_now - self._prev_dem),
            delta_mod_step=max(0.0, dmod_now - self._prev_dmod),
            delta_rot_step=max(0.0, drot_now - self._prev_drot),
            power_es1_phys=es1, power_es2_phys=es2,
            power_self_phys=min(es1 + es2, max(1.0, self_int)),
            a1=float(step_row["a1"]), a15=float(step_row["a15"]),
            hh_b1=float(step_row["HH_B1"]), i_r=float(step_row["I_r"]),
            in_crisis=bool(step_row["Кризис"]),
        )
        self._prev_v_base = v_curr
        self._prev_paid, self._prev_writ, self._prev_dem = paid_now, writ_now, dem_now
        self._prev_dmod, self._prev_drot = dmod_now, drot_now
        return snap

    def evaluate_tick(
        self,
        snap: CoreTickSnapshot,
        *,
        core_lock_ok: bool,
        t_ambient_c: float = 25.0,
        inject_bus_collusion: bool = False,
        hardship_res: Optional[Mapping[str, Any]] = None,
        witness: Optional[Vector8Witness] = None,
        annual_background_wear_rate: float = 0.04,
        bus_loss_rate: float = 0.03,
    ) -> Dict[str, Any]:
        day = snap.day
        ts = f"{day}T10:00:00Z"
        # [FIX #84]: Реальная генерация без фантомного пола max(10.0, ...)!
        es1_g = max(0.0, float(snap.power_es1_phys))
        es2_g = max(0.0, float(snap.power_es2_phys))
        tot_g = es1_g + es2_g
        if tot_g <= EPS:
            es1_s = 0.0
            es2_s = 0.0
        else:
            p_self_clamped = min(tot_g, max(0.0, float(snap.power_self_phys)))
            es1_s = round(p_self_clamped * (es1_g / tot_g), 4) if es1_g > EPS else 0.0
            es2_s = round(p_self_clamped - es1_s, 4) if es2_g > EPS else 0.0
            if es1_g > EPS and es1_s <= EPS:
                es1_s = round(min(es1_g, 0.01 * es1_g), 4)
            if es2_g > EPS and es2_s <= EPS:
                es2_s = round(min(es2_g, 0.01 * es2_g), 4)

        # Зимой (T0 <= 4°C) или при блэкауте холодильник больницы работает на пассивном естественном холоде (0/0, T=T0)
        fridge_active = (t_ambient_c > 4.0 + EPS) and (tot_g > EPS)
        m_rows = [
            {
                "source_record_id": f"EM-{snap.t:03d}1", "period_id": day, "timestamp_utc": ts,
                "cell_id": self.cell_id, "node_id": "Электростанция_1", "meter_id": "MTR-E01",
                "calibration_id": "CAL-E01", "meter_role": "primary_generation", "carrier_type": "electricity",
                "temp_c": "NA", "t_ambient_c": "NA", "e_gross_kwh": round(es1_g, 4), "e_self_kwh": es1_s,
                "input_exergy_kwh": "NA", "eta_ex_measured": 0.90, "unit": "kWh", "record_kind": "measurement",
            },
            {
                "source_record_id": f"EM-{snap.t:03d}2", "period_id": day, "timestamp_utc": ts,
                "cell_id": self.cell_id, "node_id": "Электростанция_2", "meter_id": "MTR-E02",
                "calibration_id": "CAL-E02", "meter_role": "primary_generation", "carrier_type": "electricity",
                "temp_c": "NA", "t_ambient_c": "NA", "e_gross_kwh": round(es2_g, 4), "e_self_kwh": es2_s,
                "input_exergy_kwh": "NA", "eta_ex_measured": 0.88, "unit": "kWh", "record_kind": "measurement",
            },
            {
                "source_record_id": f"EM-{snap.t:03d}3", "period_id": day, "timestamp_utc": ts,
                "cell_id": self.cell_id, "node_id": "Холодильник_Больница", "meter_id": "MTR-C01",
                "calibration_id": "CAL-C01", "meter_role": "secondary_conversion", "carrier_type": "cooling",
                "temp_c": (4.0 if fridge_active else t_ambient_c), "t_ambient_c": t_ambient_c,
                "e_gross_kwh": (200.0 if fridge_active else 0.0), "e_self_kwh": (20.0 if fridge_active else 0.0),
                "input_exergy_kwh": (60.0 if fridge_active else 0.0), "eta_ex_measured": 0.78, "unit": "kWh", "record_kind": "measurement",
            },
        ]
        m_res = s3m.evaluate_energy_meters_v34(
            m_rows, expected_periods=(day,),
            node_carrier_passport=self._passport,
            expected_ambient_c_by_period={day: t_ambient_c},
            require_all_passport_nodes=True,
        )

        p_net = m_res["total_primary_net_kwh"]
        bus_loss = round(p_net * bus_loss_rate, 4) if p_net > EPS else 0.0
        node_in_clean = round(p_net - bus_loss, 4) if p_net > EPS else 0.0
        k_res = kc.audit_bus_kirchhoff_v34(
            "BUS-MAIN", [p_net],
            [round(node_in_clean * 1.32, 4)] if (inject_bus_collusion and p_net > EPS) else ([round(node_in_clean * 0.70, 4), round(node_in_clean * 0.30, 4)] if p_net > EPS else [0.0]),
            reported_loss_kwh=bus_loss,
        )
        og_res = v32.evaluate_ogas_flows_v32([{
            "source_record_id": f"OG-{snap.t:03d}", "timestamp_utc": ts,
            "sender_id": "Электростанция_1", "receiver_id": "Пекарня_Центр",
            "sender_meter_id": "MTR-E01", "receiver_meter_id": "MTR-P04",
            "sent_value": round(p_net * 0.25, 4), "received_value": round(p_net * 0.25 * 0.97, 4),
            "nominal_loss_rate": 0.03,
        }])
        mac_p = {"meter_id": "MTR-E01", "period_id": day, "nonce": f"CORE-{snap.t}", "net_kwh": p_net}
        mac_hex = kc.sign_meter_hmac_v34(mac_p, self.hmac_secret)
        cr_res = kc.verify_meter_record_physics_and_mac_v34(mac_p, mac_hex, self.hmac_secret, k_res, replay_guard=self.replay_guard)
        self.merkle.append_record({"t": snap.t, "day": day, "p_net": p_net, "k_st": k_res["status"]})

        e_maint_req = round(max(1.0, p_net * 0.12), 4)
        e_c1_req = round(max(1.0, p_net * 0.55), 4)
        if snap.in_crisis and snap.a1 < 0.99:
            e_reinv = round(e_maint_req * 0.60, 4)
            e_use = round(e_c1_req * snap.a1, 4)
        else:
            e_reinv = round(e_maint_req * 1.15, 4)
            e_use = round(e_c1_req * 1.10, 4)
        e_stor = round(max(0.0, (p_net - bus_loss) - e_use - e_reinv), 4)
        e_res = s3c.audit_energy_reproduction_v34(
            e_gross_inflow=m_res["total_primary_gross_kwh"],
            e_self_needs=m_res["total_primary_self_kwh"],
            e_losses=bus_loss,
            e_c1_required=e_c1_req,
            e_useful_delivered=e_use,
            e_reinv_actual=e_reinv,
            e_maint_required_endog=e_maint_req,
            e_ext_leak=0.0,
            buffer_draw_used=0.0,
            e_storage_charge=e_stor,
        )

        daily_wear_rate = 1.0 - (1.0 - max(0.0, min(0.50, annual_background_wear_rate))) ** (1.0 / 365.2425)
        k_sch = round(snap.v_base_prev * daily_wear_rate, 4) if (snap.c_writ_delta + snap.c_paid_delta + snap.demont_delta) <= EPS else 0.0
        dv = snap.v_base_curr - snap.v_base_prev
        k_add = max(0.0, dv + snap.c_writ_delta + snap.demont_delta + k_sch)
        k_ret = snap.demont_delta + max(0.0, -(dv + snap.c_writ_delta + snap.demont_delta + k_sch))
        k_cap = v32.audit_capital_reproduction_v32(
            k_start=snap.v_base_prev, k_end=snap.v_base_curr,
            k_added=k_add, k_restored_paid=snap.c_paid_delta,
            k_wear_written_off=snap.c_writ_delta, k_retired=k_ret,
            k_wear_scheduled=k_sch,
            warehouse_delta_mod=snap.delta_mod_step,
            warehouse_delta_rot=snap.delta_rot_step,
        )

        f_res = v32.audit_fisher_chain_drift_v32(self.sim.p_hist, self.sim.Q_hist, self.sim.I_r) if len(self.sim.p_hist["энергия"]) >= 2 else None
        s3_t = s3c.evaluate_s3_physical_layer_v34(
            core_lock_ok=core_lock_ok, meters_res=m_res, ogas_res=og_res,
            kirchhoff_res=k_res, crypto_res=cr_res, energy_res=e_res,
            capital_res=k_cap, hardship_res=hardship_res, fisher_res=f_res,
            enforce_cross_balance=True,
        )

        l_rows = [
            {
                "cell_id": self.cell_id, "period_id": day, "timestamp_utc": ts,
                "node_id": self.sim.имена[i], "tier": float(self.sim.tier[i]),
                "planned_qualified_shifts": 10.0,
                "actual_qualified_shifts": round(10.0 * (snap.a1 if self.sim.tier[i] == 1.0 else (snap.a15 if self.sim.tier[i] == 1.5 else 1.0)), 4),
            }
            for i in range(self.sim.n)
        ]
        s2_t = s12.compute_non_compensatory_psi_s2_v34(self.sim.имена, self.sim.tier, self.sim.мощность, l_rows, (day,))

        s1_rows = [
            {"cell_id": self.cell_id, "period_id": day, "timestamp_utc": ts, "participant_pseudonym": "P-001", "category": c, "need_status": ns, "need_qty": nq, "delivered_qty": round(dq, 4), "unit": u}
            for c, ns, nq, dq, u in [
                ("water", "need_present", 20.0, 20.0 * snap.a1, "L"),
                ("food", "need_present", 2500.0, 2500.0 * snap.a1, "kcal"),
                ("energy_heat", "need_present", 15.0, 15.0 * snap.a1, "kWh"),
                ("housing", "need_present", 18.0, 18.0, "m2_day"),
                ("medical_medication", "no_need_confirmed", 0.0, 0.0, "dose_unit"),
            ]
        ] + [
            {"cell_id": self.cell_id, "period_id": s12._date_to_iso_week_id(day), "timestamp_utc": ts, "participant_pseudonym": "P-001", "category": "medical_consultation", "need_status": "no_need_confirmed", "need_qty": 0.0, "delivered_qty": 0.0, "unit": "visit_eq"}
        ]
        s1_t = s12.compute_non_compensatory_phi_s1_v34(s1_rows, {self.cell_id: ("P-001",)}, (day,))
        verdict = s3c.evaluate_three_layer_verdict_v34(s3_t, s2_t, s1_t, vector8_witness=witness)
        provenance = {
            "CORE_LIVE": [
                "power_es1_phys", "power_es2_phys", "power_self_phys",
                "v_base_prev", "v_base_curr", "c_paid_delta", "c_writ_delta",
                "demont_delta", "delta_mod_step", "delta_rot_step",
                "a1", "a15", "hh_b1", "i_r", "in_crisis", "fisher_chain_drift",
            ],
            "SYNTHETIC_FIXTURE": {
                "fridge_cooling_node": "Холодильник_Больница (200/20/60 kWh, 4.0 C при T0>4 C)",
                "bus_loss_rate": bus_loss_rate,
                "ogas_sample_edge": "Электростанция_1 -> Пекарня_Центр (25% p_net)",
                "background_wear_model": f"{annual_background_wear_rate:.1%}/год за 365.2425 сут. (k_sch={k_sch:.4f} Q)",
                "s1_household_profile": "агрегированный профиль P-001 (water/food/heat scaled by a1, housing=18m2)",
                "s2_node_shifts": "20 узлов ядра (planned=10, scaled by a1/a15)",
            },
        }
        return {"snap": snap, "s3": s3_t, "s2": s2_t, "s1": s1_t, "verdict": verdict, "provenance": provenance}
