"""
bridge_fsm.py (v3.4 Hardened — единый модуль цепей и мостов)
Усиленный модуль двухуровневого адаптивного торгового моста (слой S-3 / OPT-2, v3.4)
поверх неизменяемого эталонного ядра QBit_v1_5_verified_RU.py (0 байт изменений).

Закрытые дефекты аудита цепей и мостов (поверх всех базовых фиксов OPT-2):
  [FIX-CLOSED-IMMUTABLE]     Запрет повторного открытия CLOSED bridge_id (M[4,4]=1,
                             уникальность канала для XMSS / SLH-DSA и изоляция долгов).
  [FIX-DOUBLE-CLOSE-GUARD]   Запрет повторного close_bridge() для уже CLOSED ID
                             (исключает дублирование записей в LegacyObligationsLedger)
                             и глобальный бан bool/NaN/отрицательных сумм.
  [FIX-LINE-LOSS-1ST-LAW]    Строгий 1-й закон термодинамики на линии:
                             sent_q == delivered_q + line_loss_q (потери больше не
                             испаряются; коридор и пропускная способность списывают sent_q).
  [FIX-BRIDGE-PARAM-GUARDS]  Fail-closed валидация параметров моста:
                             capacity_q > 0, corridor_limit_q > 0, 0 <= line_loss_rate < 1,
                             бан bool/NaN/inf во всех числовых аргументах.
  [FIX-TELEMETRY-NAN-BOOL]   Fail-closed валидация BridgeTelemetry:
                             запрет NaN/inf/bool и отрицательных физических величин
                             (NaN в dev или a1 больше не маскируется под stress=0 / OPEN!).
  [OPT-2-MULTILATERAL-NETTING] Многосторонний кольцевой неттинг A -> B -> ... -> A:
                             снимает одностороннее насыщение коридоров при точном
                             сохранении чистой позиции каждой ячейки (Delta net_i == 0).
"""
from dataclasses import dataclass
from enum import IntEnum
import math
from typing import Any, Dict, List, Sequence, Tuple
import numpy as np

EPS = 1e-12


def _require_finite_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} должен быть конечным числом (не bool), получено: {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} должен быть конечным (не NaN/inf), получено: {val!r}")
    return f


def _require_strict_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{name} должен быть строгим целым (не bool), получено: {val!r}")
    return val


def _require_nonempty_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{name} должен быть непустой строкой, получено: {val!r}")
    return val.strip()


class BridgeState(IntEnum):
    OPEN = 0
    LIMITED = 1
    SUSPENDED = 2
    RECOVERING = 3
    CLOSED = 4


@dataclass(frozen=True)
class BridgeTelemetry:
    """Телеметрия физического и системного состояния моста на такте t."""
    t: int
    cap_ratio: float
    reserve_ratio: float
    a1: float
    dev: float
    eroi_op: float
    force_majeure: bool = False
    core_in_crisis: bool = False
    legal_close: bool = False

    def validate(self) -> None:
        """[FIX-TELEMETRY-NAN-BOOL] Fail-closed проверка телеметрии до расчёта стресса."""
        _require_strict_int(self.t, "tel.t")
        cap = _require_finite_float(self.cap_ratio, "tel.cap_ratio")
        res = _require_finite_float(self.reserve_ratio, "tel.reserve_ratio")
        a1 = _require_finite_float(self.a1, "tel.a1")
        dev = _require_finite_float(self.dev, "tel.dev")
        eroi = _require_finite_float(self.eroi_op, "tel.eroi_op")
        if cap < -EPS or res < -EPS or dev < -EPS or eroi < -EPS:
            raise ValueError("Физические поля телеметрии (cap_ratio/reserve_ratio/dev/eroi_op) не могут быть < 0")
        if a1 < -EPS or a1 > 1.0 + EPS:
            raise ValueError(f"tel.a1 должен лежать в [0, 1], получено: {a1}")
        for bname in ("force_majeure", "core_in_crisis", "legal_close"):
            if not isinstance(getattr(self, bname), bool):
                raise ValueError(f"tel.{bname} должен быть bool")


@dataclass
class LegacyObligation:
    """Запись исторического обязательства после закрытия моста (CLOSED)."""
    old_bridge_id: str
    outstanding_q0: float
    warranty_until_t: int
    force_majeure_flag: bool
    settled: bool = False
    collateral_or_arbitration_ok: bool = False


class BridgeRegistry:
    """
    Реестр мостов S-3:
    - [FIX-CLOSED-IMMUTABLE] Поглощающий статус CLOSED навсегда закреплён за ID моста:
      повторное открытие того же bridge_id строго запрещено (новый маршрут получает новый ID).
    - [FIX-DOUBLE-CLOSE-GUARD] Повторное закрытие уже CLOSED моста запрещено (нет дублей долга).
    """

    def __init__(self) -> None:
        self.bridges: Dict[str, BridgeState] = {}
        self.legacy_ledger: List[LegacyObligation] = []

    def close_bridge(
        self,
        bridge_id: str,
        outstanding_q0: float,
        warranty_until_t: int,
        force_majeure_flag: bool,
    ) -> LegacyObligation:
        bid = _require_nonempty_str(bridge_id, "bridge_id")
        out_q = _require_finite_float(outstanding_q0, "outstanding_q0")
        if out_q < -EPS:
            raise ValueError("outstanding_q0 должен быть >= 0")
        wt = _require_strict_int(warranty_until_t, "warranty_until_t")
        if wt < 0:
            raise ValueError("warranty_until_t должен быть >= 0")
        if not isinstance(force_majeure_flag, bool):
            raise ValueError("force_majeure_flag должен быть bool")
        if bid not in self.bridges:
            raise ValueError(f"ОТКАЗ: мост {bid} не зарегистрирован в BridgeRegistry — нельзя закрыть несуществующий ID")
        if self.bridges.get(bid) == BridgeState.CLOSED:
            raise ValueError(f"ОТКАЗ: мост {bid} уже закрыт (CLOSED) — повторная запись долга запрещена")
        self.bridges[bid] = BridgeState.CLOSED
        ob = LegacyObligation(
            old_bridge_id=bid,
            outstanding_q0=max(0.0, out_q),
            warranty_until_t=wt,
            force_majeure_flag=force_majeure_flag,
        )
        self.legacy_ledger.append(ob)
        return ob

    def open_bridge(
        self,
        bridge_id: str,
        new_contract_signed: bool,
        capacity_verified: bool,
        initial_state: BridgeState = BridgeState.RECOVERING,
    ) -> Tuple[bool, str]:
        bid = _require_nonempty_str(bridge_id, "bridge_id")
        if not isinstance(new_contract_signed, bool) or not isinstance(capacity_verified, bool):
            return False, "ОТКАЗ: флаги договора и проверки мощностей должны быть bool"
        if isinstance(initial_state, bool) or not isinstance(initial_state, BridgeState):
            return False, f"ОТКАЗ: initial_state должен быть BridgeState, получено: {initial_state!r}"
        if initial_state == BridgeState.CLOSED:
            return False, "ОТКАЗ: нельзя открыть новый мост сразу в состоянии CLOSED"
        # [FIX-CLOSED-IMMUTABLE]: запрещаем повторное использование ЛЮБОГО существующего ID, включая CLOSED!
        if bid in self.bridges:
            st = self.bridges[bid]
            if st == BridgeState.CLOSED:
                return (
                    False,
                    f"ОТКАЗ: мост {bid} находится в поглощающем состоянии CLOSED — "
                    "повторное открытие того же ID запрещено (используйте новый уникальный bridge_id)",
                )
            return False, f"ОТКАЗ: мост {bid} уже существует в состоянии {st.name}"
        if not (new_contract_signed and capacity_verified):
            return False, "ОТКАЗ: требуется подписанный договор и проверка физических мощностей"
        unhandled = [
            ob for ob in self.legacy_ledger
            if (not ob.settled) and (not ob.collateral_or_arbitration_ok)
        ]
        if unhandled:
            return (
                False,
                f"ОТКАЗ: есть неурегулированный остаток по {unhandled[0].old_bridge_id} "
                f"({unhandled[0].outstanding_q0:.2f} Q_0 без обеспечения/арбитража)",
            )
        self.bridges[bid] = initial_state
        return (
            True,
            f"ОТКРЫТ {bid} в режиме {initial_state.name} "
            "(исторические хвосты изолированы в LegacyObligationsLedger)",
        )


class AdaptiveHysteresisBridge:
    """
    Двухуровневый адаптивный мост S-3 (FSM-маска + вероятностное ядро Маркова)
    со строгой fail-closed проверкой всех физических параметров и телеметрии.
    """

    def __init__(
        self,
        bridge_id: str,
        capacity_q: float = 150.0,
        corridor_limit_q: float = 150.0,
        line_loss_rate: float = 0.02,
        initial_state: BridgeState = BridgeState.OPEN,
        hardship_tol: float = 0.20,
        calm_stress_tol: float = 0.15,
        max_suspend_steps: int = 8,
        k_hyst_min: int = 2,
        k_hyst_max: int = 4,
        adaptive_hyst: bool = True,
        hyst_window: int = 10,
        hyst_switch_threshold: int = 3,
        quiet_cooldown: int = 12,
        seed: int = 42,
    ) -> None:
        self.bridge_id = _require_nonempty_str(bridge_id, "bridge_id")
        cap = _require_finite_float(capacity_q, "capacity_q")
        lim = _require_finite_float(corridor_limit_q, "corridor_limit_q")
        loss = _require_finite_float(line_loss_rate, "line_loss_rate")
        h_tol = _require_finite_float(hardship_tol, "hardship_tol")
        c_tol = _require_finite_float(calm_stress_tol, "calm_stress_tol")
        if cap <= EPS:
            raise ValueError(f"capacity_q должен быть строго > 0, получено: {cap}")
        if lim <= EPS:
            raise ValueError(f"corridor_limit_q должен быть строго > 0, получено: {lim}")
        if loss < 0.0 or loss >= 1.0 - EPS:
            raise ValueError(f"line_loss_rate должен лежать в [0, 1), получено: {loss}")
        if h_tol <= 0.0 or h_tol >= 1.0:
            raise ValueError(f"hardship_tol должен лежать в (0, 1), получено: {h_tol}")
        if c_tol < 0.0 or c_tol >= 1.0:
            raise ValueError(f"calm_stress_tol должен лежать в [0, 1), получено: {c_tol}")

        ms = _require_strict_int(max_suspend_steps, "max_suspend_steps")
        kh_min = _require_strict_int(k_hyst_min, "k_hyst_min")
        kh_max = _require_strict_int(k_hyst_max, "k_hyst_max")
        hw = _require_strict_int(hyst_window, "hyst_window")
        hst = _require_strict_int(hyst_switch_threshold, "hyst_switch_threshold")
        qc = _require_strict_int(quiet_cooldown, "quiet_cooldown")
        sd = _require_strict_int(seed, "seed")
        if ms < 1 or kh_min < 1 or kh_max < kh_min or hw < 1 or hst < 1 or qc < 1:
            raise ValueError("Некорректные целочисленные параметры гистерезиса/таймаута")
        if not isinstance(adaptive_hyst, bool):
            raise ValueError("adaptive_hyst должен быть bool")

        self.capacity_q = cap
        self.corridor_limit_q = lim
        self.line_loss_rate = loss
        if isinstance(initial_state, bool) or not isinstance(initial_state, BridgeState):
            raise ValueError(f"initial_state должен быть BridgeState (не bool/int/str), получено: {initial_state!r}")
        self.state = initial_state
        self.hardship_tol = h_tol
        self.calm_stress_tol = c_tol
        self.max_suspend_steps = ms
        self.k_hyst_min = kh_min
        self.k_hyst_max = kh_max
        self.adaptive_hyst = adaptive_hyst
        self.hyst_window = hw
        self.hyst_switch_threshold = hst
        self.quiet_cooldown = qc
        self.rng = np.random.default_rng(sd)

        self.k_hyst: int = self.k_hyst_min
        self.breach_dur: int = 0
        self.rec_streak: int = 0
        self.quiet_streak: int = 0
        self.switch_ticks: List[int] = []
        self.b1_balance_q: float = 0.0
        self._last_t: int = -10**9

    @staticmethod
    def _compute_stress(tel: BridgeTelemetry) -> float:
        tel.validate()
        return min(
            1.0,
            0.35 * min(1.0, max(0.0, tel.dev) / 0.35)
            + 0.30 * max(0.0, 1.0 - min(1.0, max(0.0, tel.cap_ratio)))
            + 0.20 * max(0.0, 1.0 - min(1.0, max(0.0, tel.reserve_ratio) / 0.35))
            + 0.15 * max(0.0, 1.0 - min(1.0, max(0.0, tel.a1)))
            + (0.15 if tel.core_in_crisis else 0.0),
        )

    def _classify_telemetry(self, tel: BridgeTelemetry) -> Tuple[bool, bool, bool]:
        tel.validate()
        phys_ok = (tel.cap_ratio > 0.05 + EPS) and (tel.eroi_op > 1.0 + EPS) and (not tel.force_majeure)
        crisis_block = (
            tel.core_in_crisis
            or (tel.a1 < 0.99 - EPS)
            or (tel.dev >= self.hardship_tol - EPS)
            or (not phys_ok)
        )
        severe_stop = (
            (not phys_ok)
            or (tel.cap_ratio < 0.25 - EPS)
            or (tel.a1 < 0.85 - EPS)
            or (tel.dev >= 0.30 - EPS)
        )
        return phys_ok, crisis_block, severe_stop

    def build_admissibility_mask(self, tel: BridgeTelemetry) -> Tuple[np.ndarray, bool, bool, float]:
        tel.validate()
        M = np.zeros((5, 5), dtype=int)
        stress = self._compute_stress(tel)
        if self.state == BridgeState.CLOSED or tel.legal_close:
            M[:, int(BridgeState.CLOSED)] = 1
            return M, True, True, stress

        phys_ok, crisis_block, severe_stop = self._classify_telemetry(tel)
        full_open_ok = (not crisis_block) and (tel.cap_ratio >= 0.85 - EPS) and (tel.reserve_ratio >= 0.15 - EPS)
        limited_ok = not severe_stop
        rec_ok = (not crisis_block) and (tel.cap_ratio >= 0.70 - EPS) and (tel.reserve_ratio >= 0.15 - EPS)
        can_auto_close = self.breach_dur >= self.max_suspend_steps
        calm_zone = full_open_ok and (stress <= self.calm_stress_tol + EPS)

        if calm_zone:
            M[0, 0] = 1
        elif full_open_ok:
            M[0, 0] = M[0, 1] = M[0, 2] = 1
        elif severe_stop:
            M[0, 2] = 1
        else:
            M[0, 1] = M[0, 2] = 1

        lim_return_req = 1 if self.k_hyst <= self.k_hyst_min else self.k_hyst
        if calm_zone and self.rec_streak >= lim_return_req:
            M[1, 0] = 1
        else:
            if full_open_ok and self.rec_streak >= lim_return_req:
                M[1, 0] = 1
            if limited_ok:
                M[1, 1] = 1
            M[1, 2] = 1

        if can_auto_close:
            M[2, 4] = 1
        else:
            M[2, 2] = 1
            if rec_ok:
                M[2, 3] = 1

        if calm_zone and self.rec_streak >= self.k_hyst:
            M[3, 0] = 1
        else:
            if full_open_ok and self.rec_streak >= self.k_hyst:
                M[3, 0] = 1
            if limited_ok:
                M[3, 1] = 1
            if rec_ok:
                M[3, 3] = 1
            M[3, 2] = 1

        M[4, 4] = 1
        return M, crisis_block, severe_stop, stress

    def compute_transition_matrix(self, tel: BridgeTelemetry) -> Tuple[np.ndarray, np.ndarray, float]:
        M, crisis_block, _, stress = self.build_admissibility_mask(tel)
        health = 1.0 - stress
        close_pressure = min(1.0, self.breach_dur / max(1, self.max_suspend_steps))

        W = np.zeros((5, 5), dtype=float)
        W[0, 0] = 0.05 + 0.90 * (health ** 2)
        W[0, 1] = 0.03 + 0.70 * stress
        W[0, 2] = 0.005 + 0.65 * (stress ** 2)
        W[0, 4] = 1.0
        W[1, 0] = 0.05 + 0.80 * (health ** 2)
        W[1, 1] = 0.25 + 0.55 * (1.0 - abs(stress - 0.45))
        W[1, 2] = 0.02 + 0.75 * (stress ** 2)
        W[1, 4] = 1.0
        W[2, 2] = 0.10 + 0.85 * stress
        W[2, 3] = 0.05 + 0.85 * (health ** 2)
        W[2, 4] = 0.05 + 0.90 * close_pressure
        W[3, 0] = 0.10 + 0.85 * (health ** 2)
        W[3, 1] = 0.05 + 0.50 * stress
        W[3, 2] = 0.02 + 0.70 * (stress ** 2)
        W[3, 3] = 0.15 + 0.65 * health
        W[3, 4] = 1.0
        W[4, 4] = 1.0

        P_raw = W * M
        row_sums = np.sum(P_raw, axis=1, keepdims=True)
        assert np.all(row_sums > 0.0), f"Пустая строка в маске допустимости M:\n{M}"
        P = P_raw / row_sums

        assert np.all(P >= -1e-15), "Отрицательная вероятность в P"
        assert np.allclose(np.sum(P, axis=1), 1.0, atol=1e-12), "Сумма вероятностей строки != 1"
        assert np.all(P[M == 0] == 0.0), "Утечка вероятности в запрещённое состояние!"
        if crisis_block and not tel.legal_close and self.state != BridgeState.CLOSED:
            assert M[0, 0] == 0 and M[2, 3] == 0, "Нарушен [FIX-CRISIS-COUPLE]"
        if not tel.legal_close and self.state != BridgeState.CLOSED:
            assert M[1, 4] == 0 and M[3, 4] == 0, "Нарушен [FIX-NO-LIMITED-SUICIDE]"
        return M, P, stress

    def effective_capacity(self) -> float:
        if self.state == BridgeState.OPEN:
            return self.capacity_q
        if self.state == BridgeState.LIMITED:
            return self.capacity_q * 0.50
        if self.state == BridgeState.RECOVERING:
            return self.capacity_q * 0.35
        return 0.0

    def step(self, tel: BridgeTelemetry, mode: str = "deterministic_fsm") -> Dict[str, Any]:
        tel.validate()
        if self._last_t != -10**9 and tel.t < self._last_t:
            raise ValueError(f"Нарушена монотонность времени телеметрии моста {self.bridge_id}: t={tel.t} < prev_t={self._last_t}")
        self._last_t = tel.t
        prev_state = self.state
        _, crisis_now, severe_stop = self._classify_telemetry(tel)

        if prev_state == BridgeState.SUSPENDED and severe_stop:
            self.breach_dur += 1
            self.rec_streak = 0
        elif crisis_now:
            self.rec_streak = 0
            if not severe_stop:
                self.breach_dur = 0
        else:
            self.breach_dur = 0
            self.rec_streak += 1

        M, P, stress = self.compute_transition_matrix(tel)
        probs = P[int(prev_state)]
        if mode == "deterministic_fsm":
            nxt = BridgeState(int(np.argmax(probs)))
        elif mode == "stochastic_markov":
            nxt = BridgeState(int(self.rng.choice(5, p=probs)))
        else:
            raise ValueError(f"Неизвестный режим перехода: {mode}")

        assert M[int(prev_state), int(nxt)] == 1, f"Недопустимый переход {prev_state.name} -> {nxt.name}"

        if nxt == BridgeState.SUSPENDED and prev_state != BridgeState.SUSPENDED:
            self.breach_dur = 1 if severe_stop else 0
            self.rec_streak = 0
        elif nxt == BridgeState.RECOVERING and prev_state == BridgeState.SUSPENDED:
            self.breach_dur = 0
            self.rec_streak = 1

        switched = (nxt != prev_state)
        if switched:
            self.switch_ticks.append(tel.t)
            self.quiet_streak = 0
            if self.adaptive_hyst:
                recent_sw = sum(1 for st_t in self.switch_ticks if tel.t - st_t < self.hyst_window)
                if recent_sw >= self.hyst_switch_threshold and self.k_hyst < self.k_hyst_max:
                    self.k_hyst += 1
        else:
            self.quiet_streak += 1
            if self.adaptive_hyst and self.quiet_streak >= self.quiet_cooldown and self.k_hyst > self.k_hyst_min:
                self.k_hyst -= 1
                self.quiet_streak = 0

        self.state = nxt
        return {
            "bridge_id": self.bridge_id,
            "t": tel.t,
            "prev_state": prev_state,
            "state": self.state,
            "eff_cap_q": self.effective_capacity(),
            "stress": round(stress, 4),
            "k_hyst": self.k_hyst,
            "breach_dur": self.breach_dur,
            "rec_streak": self.rec_streak,
            "switched": switched,
        }


def route_demand_balance_aware(
    demand_q: float,
    bridges: List[Tuple[AdaptiveHysteresisBridge, float]],
    direction: int = +1,
    rebalance_gain: float = 0.60,
    commit_balance: bool = False,
) -> Dict[str, Any]:
    """
    [OPT-2-AUTONETTING + FIX-LINE-LOSS-1ST-LAW]
    Баланс-ориентированный water-filling маршрутизатор S-3 со строгим 1-м законом на линии:
    - demand_q: целевой объём ДОСТАВКИ на стороне получателя (delivered_q).
    - Для доставки d_i через мост с потерями r_i отправитель отпускает s_i = d_i / (1 - r_i),
      при этом физические потери линии составляют l_i = s_i - d_i = s_i * r_i.
    - Пропускная способность моста и коридор +-corridor_limit_q ограничивают именно s_i (отпуск!),
      а тождество 1-го закона sent_q == delivered_q + line_loss_q проверяется с точностью 1e-9.
    """
    if isinstance(direction, bool) or direction not in (+1, -1):
        raise ValueError("direction должен быть +1 (экспорт) или -1 (импорт), не bool")
    dem = _require_finite_float(demand_q, "demand_q")
    if dem < -EPS:
        raise ValueError("demand_q должен быть >= 0")
    rg = _require_finite_float(rebalance_gain, "rebalance_gain")
    if rg < 0.0:
        raise ValueError("rebalance_gain должен быть >= 0")
    if not isinstance(commit_balance, bool):
        raise ValueError("commit_balance должен быть bool")

    dem = max(0.0, dem)
    if len({br.bridge_id for br, _ in bridges}) != len(bridges):
        raise ValueError("Обнаружен дубль bridge_id в списке мостов для маршрутизации")
    alloc_sent = {br.bridge_id: 0.0 for br, _ in bridges}
    alloc_deliv = {br.bridge_id: 0.0 for br, _ in bridges}
    alloc_loss = {br.bridge_id: 0.0 for br, _ in bridges}

    rem_deliv = dem
    for _ in range(max(1, len(bridges)) + 2):
        if rem_deliv <= 1e-9:
            break
        active = []
        for br, stress_raw in bridges:
            stress = _require_finite_float(stress_raw, f"stress[{br.bridge_id}]")
            if stress < -EPS:
                raise ValueError(f"stress для {br.bridge_id} не может быть < 0")
            if br.state not in (BridgeState.OPEN, BridgeState.LIMITED, BridgeState.RECOVERING):
                continue
            eff_cap = br.effective_capacity()
            cur_bal = br.b1_balance_q + direction * alloc_sent[br.bridge_id]
            corridor_headroom_sent = (
                (br.corridor_limit_q - cur_bal) if direction == +1 else (br.corridor_limit_q + cur_bal)
            )
            headroom_sent = min(eff_cap - alloc_sent[br.bridge_id], corridor_headroom_sent)
            if headroom_sent <= 1e-9:
                continue
            line_eff = 1.0 - br.line_loss_rate
            headroom_deliv = headroom_sent * line_eff
            imbalance_pull = max(0.0, -(direction * cur_bal) / max(br.corridor_limit_q, 1e-9))
            rebalance_mult = 1.0 + rg * imbalance_pull
            weight = (headroom_deliv * line_eff / (1.0 + 2.0 * (stress ** 2))) * rebalance_mult
            active.append((br, headroom_deliv, line_eff, weight))
        if not active:
            break
        w_sum = sum(w for _, _, _, w in active)
        pushed_deliv = 0.0
        for br, h_deliv, line_eff, w in active:
            take_deliv = min(h_deliv, rem_deliv * (w / w_sum))
            take_sent = take_deliv / line_eff
            take_loss = take_sent - take_deliv
            alloc_deliv[br.bridge_id] += take_deliv
            alloc_sent[br.bridge_id] += take_sent
            alloc_loss[br.bridge_id] += take_loss
            pushed_deliv += take_deliv
        rem_deliv -= pushed_deliv
        if pushed_deliv <= 1e-9:
            break

    if commit_balance:
        for br, _ in bridges:
            delta_sent = direction * alloc_sent[br.bridge_id]
            br.b1_balance_q += delta_sent
            assert abs(br.b1_balance_q) <= br.corridor_limit_q + 1e-6, (
                f"Пробой коридора моста {br.bridge_id}: {br.b1_balance_q}"
            )

    tot_deliv = sum(alloc_deliv.values())
    tot_sent = sum(alloc_sent.values())
    tot_loss = sum(alloc_loss.values())
    unmet = max(0.0, dem - tot_deliv)
    # Строгий 1-й закон термодинамики на линии: sent == delivered + loss
    assert abs(tot_sent - (tot_deliv + tot_loss)) < 1e-9, (
        f"Нарушен 1-й закон на линии: sent={tot_sent} != deliv={tot_deliv} + loss={tot_loss}"
    )

    return {
        "demand_q": round(dem, 4),
        "sent_q": round(tot_sent, 4),
        "delivered_q": round(tot_deliv, 4),
        "line_loss_q": round(tot_loss, 4),
        "unmet_q": round(unmet, 4),
        "continuity": round(tot_deliv / max(dem, 1e-9), 4) if dem > 0 else 1.0,
        "alloc": {k: round(v, 4) for k, v in alloc_deliv.items()},
        "alloc_sent": {k: round(v, 4) for k, v in alloc_sent.items()},
        "alloc_loss": {k: round(v, 4) for k, v in alloc_loss.items()},
    }


def multilateral_cycle_netting(
    cycle_edges: Sequence[Tuple[str, str, AdaptiveHysteresisBridge]],
    commit: bool = True,
    allow_suspended: bool = False,
) -> Dict[str, Any]:
    """
    [OPT-2-MULTILATERAL-NETTING]
    Многосторонний кольцевой неттинг по замкнутому циклу ячеек A -> B -> ... -> A:
      cycle_edges = [(from_cell, to_cell, bridge_obj), ...], где len >= 3,
      edge[i].to_cell == edge[(i+1) % k].from_cell,
      bridge_obj.b1_balance_q > 0 означает чистое требование from_cell к to_cell.

    Алгоритм находит минимальный общий поток delta = min(b1_balance_q вдоль цикла)
    (или отрицательный цикл в обратном направлении, если все b1_balance_q < 0),
    разгружает КАЖДЫЙ коридор на |delta| и математически сохраняет чистую позицию
    каждой ячейки: Delta(net_i) == 0 для всех i (0 Q создано или уничтожено!).
    """
    if not isinstance(commit, bool):
        raise ValueError("commit должен быть bool")
    if not isinstance(allow_suspended, bool):
        raise ValueError("allow_suspended должен быть bool")
    edges = list(cycle_edges)
    if len(edges) < 3:
        raise ValueError("Для многостороннего кольцевого неттинга требуется цикл минимум из 3 мостов")

    cells_in_order = []
    seen_bridges = set()
    for idx, (u, v, br) in enumerate(edges):
        u_s = _require_nonempty_str(u, f"edge[{idx}].from_cell")
        v_s = _require_nonempty_str(v, f"edge[{idx}].to_cell")
        if u_s == v_s:
            raise ValueError(f"Самопетля в цикле неттинга: {u_s} -> {v_s}")
        if br.bridge_id in seen_bridges:
            raise ValueError(f"Повтор моста {br.bridge_id} в цикле неттинга")
        seen_bridges.add(br.bridge_id)
        if br.state == BridgeState.CLOSED:
            raise ValueError(f"Мост {br.bridge_id} закрыт (CLOSED) и не участвует в оперативном неттинге")
        if (br.state == BridgeState.SUSPENDED) and (not allow_suspended):
            raise ValueError(f"Мост {br.bridge_id} приостановлен (SUSPENDED) и не участвует в автоматическом неттинге без allow_suspended=True")
        nxt_u = _require_nonempty_str(edges[(idx + 1) % len(edges)][0], "next.from_cell")
        if v_s != nxt_u:
            raise ValueError(f"Разрыв кольца неттинга: {u_s}->{v_s}, но следующий начинается с {nxt_u}")
        cells_in_order.append(u_s)

    if len(set(cells_in_order)) != len(edges):
        raise ValueError("Цикл неттинга должен быть простым (без самопересечений ячеек)")

    # Чистые позиции ячеек ДО неттинга: net[cell] = sum(outgoing b1) - sum(incoming b1)
    net_before: Dict[str, float] = {c: 0.0 for c in cells_in_order}
    for u, v, br in edges:
        net_before[u] += br.b1_balance_q
        net_before[v] -= br.b1_balance_q

    bals = [_require_finite_float(br.b1_balance_q, f"{br.bridge_id}.b1_balance_q") for _, _, br in edges]
    if all(b > EPS for b in bals):
        offset = min(bals)
        signed_shift = -offset
    elif all(b < -EPS for b in bals):
        offset = min(-b for b in bals)
        signed_shift = +offset
    else:
        offset = 0.0
        signed_shift = 0.0

    gross_before = sum(abs(b) for b in bals)
    projected_bals = []
    for b in bals:
        nb = b + signed_shift if offset > EPS else b
        if abs(nb) < 1e-12:
            nb = 0.0
        projected_bals.append(nb)

    if commit and offset > EPS:
        for (_, _, br), nb in zip(edges, projected_bals):
            br.b1_balance_q = nb

    net_after: Dict[str, float] = {c: 0.0 for c in cells_in_order}
    for (u, v, _), nb in zip(edges, projected_bals):
        net_after[u] += nb
        net_after[v] -= nb

    max_net_err = max(abs(net_after[c] - net_before[c]) for c in cells_in_order)
    assert max_net_err < 1e-9, f"Нарушен инвариант чистых позиций неттинга: max_err={max_net_err}"
    gross_after = sum(abs(nb) for nb in projected_bals)
    corridor_freed = gross_before - gross_after

    return {
        "cycle": cells_in_order + [cells_in_order[0]],
        "committed": commit,
        "offset_per_bridge_q": round(offset, 4),
        "total_corridor_load_freed_q": round(corridor_freed, 4),
        "gross_before_q": round(gross_before, 4),
        "gross_after_q": round(gross_after, 4),
        "max_net_position_delta_q": max_net_err,
        "net_positions_preserved": max_net_err < 1e-9,
        "balances_after": {br.bridge_id: round(nb, 4) for (_, _, br), nb in zip(edges, projected_bals)},
    }
