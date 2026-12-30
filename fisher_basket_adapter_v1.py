"""
fisher_basket_adapter_v1.py
Подключаемый read-only адаптер корзин данных для индекса Фишера I_r(t)
с временным 3·MAD + 3-тактовым CUSUM-сбросом режима [FIX S-4] и MoM
(поверх неизменяемого ядра QBit_v1_5_verified_RU.py, 0 байт изменений).
"""

from collections import deque
from dataclasses import dataclass
import json
import math
from typing import Deque, Dict, List, Mapping, Sequence, Tuple
import numpy as np

from statements_core_v1 import FORBIDDEN_STATISTICAL_DOMAIN

EPS = 1e-12


def _strict_num_fb(v, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} должен быть конечным числом (не bool), получено: {v!r}")
    f = float(v)
    if not math.isfinite(f):
        raise ValueError(f"{name} должен быть конечным (не NaN/inf), получено: {v!r}")
    return f


def filter_3mad_median(values: Sequence[float], domain_tag: str = "s3_sector_cost") -> Tuple[float, int]:
    if domain_tag in FORBIDDEN_STATISTICAL_DOMAIN:
        raise ValueError(f"ЗАПРЕТ: фильтр 3·MAD нельзя применять к жизненной категории S-1 '{domain_tag}'")
    parsed = [_strict_num_fb(v, "3mad_value") for v in values]
    if not parsed:
        raise ValueError("Пустой ряд для 3·MAD")
    arr = np.asarray(parsed, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med))) + 1e-6
    mask = np.abs(arr - med) <= 3.0 * mad
    rejected = int(np.sum(~mask))
    val = float(np.median(arr[mask])) if np.any(mask) else med
    return val, rejected


def median_of_means(values: Sequence[float], n_blocks: int = 5, domain_tag: str = "s3_sector_cost") -> float:
    if domain_tag in FORBIDDEN_STATISTICAL_DOMAIN:
        raise ValueError(f"ЗАПРЕТ: Median-of-Means нельзя применять к жизненной категории S-1 '{domain_tag}'")
    parsed = [_strict_num_fb(v, "mom_value") for v in values]
    if not parsed:
        raise ValueError("Пустой ряд для MoM")
    if isinstance(n_blocks, bool) or not isinstance(n_blocks, int) or n_blocks < 1:
        raise ValueError("n_blocks должен быть целым >= 1 (не bool)")
    arr = np.asarray(parsed, dtype=float)
    k = max(1, min(n_blocks, arr.size))
    blocks = np.array_split(arr, k)
    block_means = [float(np.mean(b)) for b in blocks if b.size > 0]
    return float(np.median(block_means))


@dataclass(frozen=True)
class BasketPresetEntry:
    node_id: str
    sector: str
    native_unit: str
    e_spec_kwh_per_unit: float
    eta_ex_prior: float
    labor_h_per_unit: float


def load_statistical_basket(
    presets_20_path: str = "pilot_20nodes_m3_m4_presets.json",
    preset_key: str = "M3_MODERN_NORTH_DE_2026",
) -> Tuple[List[BasketPresetEntry], str]:
    with open(presets_20_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    status = str(raw.get("status", "unknown"))
    entries: List[BasketPresetEntry] = []
    for node in raw["nodes"]:
        p = node[preset_key]
        entries.append(BasketPresetEntry(
            node_id=str(node["node_id"]),
            sector=str(node["sector"]),
            native_unit=str(node["native_output_unit"]),
            e_spec_kwh_per_unit=float(p["e_spec_kwh_per_unit"]),
            eta_ex_prior=float(p["eta_ex_prior"]),
            labor_h_per_unit=float(p["labor_h_per_unit"]),
        ))
    return entries, status


class PluggableFisherBasketBridge:
    def __init__(
        self,
        entries: Sequence[BasketPresetEntry],
        labor_kwh_eq_per_h: float = 2.0,
        window_w: int = 5,
        hist_len: int = 12,
        filter_mode: str = "temporal_3mad",
        min_rel_mad_floor: float = 0.08,
        cusum_confirm_ticks: int = 3,
    ):
        if not entries:
            raise ValueError("Корзина не может быть пустой")
        if filter_mode not in ("temporal_3mad", "cross_3mad", "raw"):
            raise ValueError(f"Неизвестный filter_mode='{filter_mode}'")
        self.entries = list(entries)
        self.sectors = sorted({e.sector for e in self.entries})
        self.labor_kwh_eq_per_h = float(labor_kwh_eq_per_h)
        self.window_w = int(window_w)
        self.hist_len = int(hist_len)
        self.filter_mode = filter_mode
        self.min_rel_mad_floor = float(min_rel_mad_floor)
        self.cusum_confirm_ticks = max(2, int(cusum_confirm_ticks))
        self.I_r = 1.0
        self.p_hist: Dict[str, List[float]] = {s: [] for s in self.sectors}
        self.q_hist: Dict[str, List[float]] = {s: [] for s in self.sectors}
        self.node_hist: Dict[str, Deque[float]] = {e.node_id: deque(maxlen=self.hist_len) for e in self.entries}
        self._cusum_sign: Dict[str, int] = {e.node_id: 0 for e in self.entries}
        self._cusum_buf: Dict[str, List[float]] = {e.node_id: [] for e in self.entries}
        self.total_rejected_outliers = 0
        self.regime_shifts_confirmed = 0
        self.rejected_events: List[Tuple[int, str, float, float]] = []
        self.shift_events: List[Tuple[int, str, float, float]] = []
        self._tick = 0

    def _unit_exergy_cost(self, e: BasketPresetEntry, e_mult: float = 1.0, eta_mult: float = 1.0, labor_mult: float = 1.0) -> float:
        eta = min(0.99, max(0.05, e.eta_ex_prior * eta_mult))
        return (e.e_spec_kwh_per_unit * e_mult) / eta + self.labor_kwh_eq_per_h * (e.labor_h_per_unit * labor_mult)

    def _filter_node_temporal(self, node_id: str, val: float) -> float:
        hist = self.node_hist[node_id]
        if len(hist) >= 3:
            med = float(np.median(list(hist)))
            mad_raw = float(np.median(np.abs(np.asarray(list(hist)) - med)))
            mad_eff = max(mad_raw, self.min_rel_mad_floor * max(abs(med), 1e-6))
            diff = val - med
            if abs(diff) > 3.0 * mad_eff:
                sgn = 1 if diff > 0.0 else -1
                if self._cusum_sign[node_id] == sgn:
                    self._cusum_buf[node_id].append(val)
                else:
                    self._cusum_sign[node_id] = sgn
                    self._cusum_buf[node_id] = [val]
                if len(self._cusum_buf[node_id]) >= self.cusum_confirm_ticks:
                    new_med = float(np.median(self._cusum_buf[node_id]))
                    hist.clear()
                    for v_c in self._cusum_buf[node_id]:
                        hist.append(v_c)
                    self._cusum_sign[node_id] = 0
                    self._cusum_buf[node_id] = []
                    self.regime_shifts_confirmed += 1
                    self.shift_events.append((self._tick, node_id, round(med, 4), round(new_med, 4)))
                    return new_med
                self.total_rejected_outliers += 1
                self.rejected_events.append((self._tick, node_id, round(val, 4), round(med, 4)))
                return med
        self._cusum_sign[node_id] = 0
        self._cusum_buf[node_id] = []
        hist.append(val)
        return val

    def push_period(self, unit_costs_by_node: Mapping[str, float], quantities_by_node: Mapping[str, float]) -> float:
        self._tick += 1
        for s in self.sectors:
            s_nodes = [e.node_id for e in self.entries if e.sector == s]
            raw_costs = []
            qtys = []
            for n in s_nodes:
                c_val = _strict_num_fb(unit_costs_by_node[n], f"cost[{n}]")
                q_val = _strict_num_fb(quantities_by_node[n], f"qty[{n}]")
                if c_val <= 0.0:
                    raise ValueError(f"удельная стоимость '{n}' должна быть строго > 0, получено: {c_val}")
                if q_val < 0.0:
                    raise ValueError(f"объём '{n}' не может быть < 0, получено: {q_val}")
                raw_costs.append(c_val)
                qtys.append(q_val)
            if self.filter_mode == "temporal_3mad":
                clean_costs = [self._filter_node_temporal(n, c) for n, c in zip(s_nodes, raw_costs)]
                q_arr = np.asarray(qtys, dtype=float)
                p_s = float(np.sum(np.asarray(clean_costs) * q_arr) / max(float(np.sum(q_arr)), EPS))
            elif self.filter_mode == "cross_3mad":
                p_s, rej = filter_3mad_median(raw_costs, domain_tag="s3_sector_cost")
                self.total_rejected_outliers += rej
            else:
                p_s = float(np.mean(raw_costs))
            self.p_hist[s].append(p_s)
            self.q_hist[s].append(float(np.sum(qtys)))
        if len(self.q_hist[self.sectors[0]]) < 2:
            return self.I_r
        w = self.window_w
        nL = dL = nP = dP = 0.0
        for s in self.sectors:
            q_prev = float(np.mean(self.q_hist[s][-w - 1 : -1])) if len(self.q_hist[s]) > 2 else self.q_hist[s][-2]
            q_curr = float(np.mean(self.q_hist[s][-w:]))
            p_prev, p_curr = self.p_hist[s][-2], self.p_hist[s][-1]
            nL += p_curr * q_prev
            dL += p_prev * q_prev
            nP += p_curr * q_curr
            dP += p_prev * q_curr
        self.I_r *= math.sqrt((nL / (dL + 1e-12)) * (nP / (dP + 1e-12)))
        return self.I_r

    def direct_fisher_0_to_T(self) -> float:
        if len(self.q_hist[self.sectors[0]]) < 2:
            return 1.0
        nL = dL = nP = dP = 0.0
        for s in self.sectors:
            p0, pT = self.p_hist[s][0], self.p_hist[s][-1]
            q0, qT = self.q_hist[s][0], self.q_hist[s][-1]
            nL += pT * q0
            dL += p0 * q0
            nP += pT * qT
            dP += p0 * qT
        return math.sqrt((nL / (dL + 1e-12)) * (nP / (dP + 1e-12)))

    def drift_report(self, tol: float = 0.02) -> Dict[str, object]:
        i_dir = self.direct_fisher_0_to_T()
        rel = (self.I_r / max(i_dir, EPS)) - 1.0
        return {
            "chained_I_r": round(self.I_r, 6),
            "direct_I_0_to_T": round(i_dir, 6),
            "rel_drift_pct": round(rel * 100.0, 4),
            "drift_warning": abs(rel) > tol,
        }

    def phys_to_q(self, phys_units: float) -> float:
        pu = _strict_num_fb(phys_units, "phys_units")
        if pu < 0.0:
            raise ValueError("phys_units должен быть конечным и >= 0")
        return pu * self.I_r

    def q_to_phys(self, amount_q: float) -> float:
        aq = _strict_num_fb(amount_q, "amount_q")
        if aq < 0.0:
            raise ValueError("amount_q должен быть конечным и >= 0")
        return aq / self.I_r


def run_self_test(presets_20_path: str = "pilot_20nodes_m3_m4_presets.json") -> None:
    for cat in ("water", "food", "energy_heat", "housing", "medical_medication", "medical_emergency"):
        for fn in (lambda c=cat: filter_3mad_median([1, 2, 3], c), lambda c=cat: median_of_means([1, 2, 3], 2, c)):
            try:
                fn()
                raise AssertionError(f"Карантин не сработал на '{cat}'")
            except ValueError:
                pass
    rng = np.random.default_rng(2026)
    for preset_key in ("M3_MODERN_NORTH_DE_2026", "M4_LOW_INPUT_REGEN_2026"):
        entries, _ = load_statistical_basket(presets_20_path, preset_key)
        b_temp = PluggableFisherBasketBridge(entries, filter_mode="temporal_3mad")
        b_cross = PluggableFisherBasketBridge(entries, filter_mode="cross_3mad")
        p_t6_t = p_t6_c = 0.0
        for t in range(13):
            eff_prog = 1.0 - (0.015 * t / 12.0)
            season = 1.0 + 0.08 * math.sin(2.0 * math.pi * t / 13.0)
            costs, qtys = {}, {}
            for e in entries:
                c_m = b_temp._unit_exergy_cost(e, e_mult=eff_prog * season) * float(rng.normal(1.0, 0.01))
                if t in (6, 10) and e.node_id == "Электростанция_1":
                    c_m *= 4.50
                costs[e.node_id] = c_m
                qtys[e.node_id] = 100.0 * (1.0 + 0.008 * t)
            b_temp.push_period(costs, qtys)
            b_cross.push_period(costs, qtys)
            if t == 6:
                p_t6_t = b_temp.p_hist["энергия"][-1]
                p_t6_c = b_cross.p_hist["энергия"][-1]
        assert b_temp.total_rejected_outliers == 2 and b_temp.regime_shifts_confirmed == 0 and p_t6_t < p_t6_c * 0.50
        assert abs(b_temp.q_to_phys(b_temp.phys_to_q(100.0)) - 100.0) < 1e-9
        assert not b_temp.drift_report(tol=0.02)["drift_warning"]

    entries_m3, _ = load_statistical_basket(presets_20_path, "M3_MODERN_NORTH_DE_2026")
    b_shift = PluggableFisherBasketBridge(entries_m3, filter_mode="temporal_3mad", cusum_confirm_ticks=3)
    base_e1 = b_shift._unit_exergy_cost(entries_m3[0])
    base_e2 = b_shift._unit_exergy_cost(entries_m3[1])
    for t in range(12):
        mult = 1.50 if t >= 5 else 1.00
        costs = {e.node_id: b_shift._unit_exergy_cost(e) * (mult if e.node_id == "Электростанция_1" else 1.0) for e in entries_m3}
        b_shift.push_period(costs, {e.node_id: 100.0 for e in entries_m3})
    assert b_shift.regime_shifts_confirmed == 1 and b_shift.total_rejected_outliers == 2
    assert abs(b_shift.p_hist["энергия"][-1] - 0.5 * (1.50 * base_e1 + base_e2)) < 1e-6
    print("FISHER BASKET ADAPTER V1 PASS [temporal 3·MAD + 3-tick CUSUM shift OK, S-1 quarantine OK]")


if __name__ == "__main__":
    run_self_test()
