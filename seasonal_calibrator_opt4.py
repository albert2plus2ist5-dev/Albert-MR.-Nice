"""
seasonal_calibrator_opt4.py
Автономный модуль внешней оболочки QBit (патч OPT-4):
  1. Двойная календарная матрица времени:
       - Транспортный слой: UTC ISO-8601 (Гринвич 12-60 / 24-7, совместимость с приборами и v3);
       - Аналитический слой: Естественный Хронос (13 циклов × 28 суток = 364 дня + 1–2 дня
         выравнивания к орбите Земли / 24-7) + 4 астрономических сезона (S1..S4) с учётом
         полушария (северное / южное / экваториальное / полярное).
  2. Трёхпараметрический сезонный калибратор 20 узлов (e_spec, eta_ex, labor_h):
       - 4 сезонных профиля × 20 узлов × 3 параметра;
       - Жёсткий замок ОГАС (неподтверждённые замеры получают вес 0 -> защита от отравления);
       - Ограниченная очищенная история (память O(1) на горизонте 10+ лет) + 3·MAD демпфирование;
       - CUSUM-детектор устойчивого сдвига (3 подряд подтверждённых ОГАС-такта одного знака).
  3. Математический компаратор ссудного процента за 10 лет по моделям времени:
       - QBit (r = 0), Григорианский 12м, Хронос 13×28 (та же годовая ставка r),
         непрерывный предел e^(rT), банковский ACT/360 («вавилонские 360 дней» в году
         из 365.2425 реальных суток, ежемес. и ежедневн.) и фиксированная ставка за цикл r/12 × 13.
  4. 10-летняя биофизическая симуляция (130 циклов × 28 суток + 4 сезона + строгий 1-й закон):
       - Сопоставление устойчивого накопления мощностей, энергообъёма, общественного достатка
         Контура I (Phi_I) и личного развития Контура II в режимах r > 0 (ACT/360) vs QBit (r = 0).

Принцип 1_0~: неизменяемое ядро QBit v1.5 НЕ затрагивается.
Зависимости: Python 3.8+, numpy.
"""

from dataclasses import dataclass
from datetime import datetime, date, timezone, timedelta
from enum import IntEnum
import json
import math
from typing import Any, Collection, Dict, List, Optional, Tuple, Union
import numpy as np

EPS = 1e-12
SOLAR_YEAR_DAYS = 365.2425
BANKER_YEAR_DAYS = 360.0


# =============================================================================
# 1. ДВОЙНАЯ КАЛЕНДАРНАЯ МАТРИЦА: UTC (12-60 / 24-7) <-> ХРОНОС (13×28 / 24-7)
# =============================================================================

class Season(IntEnum):
    S1_Q1 = 0  # Зима (Сев. полушарие: ~21 дек — 20 мар) / Лето (Южн.)
    S2_Q2 = 1  # Весна (Сев.: ~21 мар — 20 июн) / Осень (Южн.)
    S3_Q3 = 2  # Лето (Сев.: ~21 июн — 21 сен) / Зима (Южн.)
    S4_Q4 = 3  # Осень (Сев.: ~22 сен — 20 дек) / Весна (Южн.)


@dataclass(frozen=True)
class ChronosStamp:
    """Проекция UTC-метки на матрицу Естественного Хроноса (13×28 / 24-7 + 4 сезона)."""
    utc_iso: str
    solar_year: int
    day_of_solar_year: int      # 1..365 (или 366 в високосный цикл)
    cycle_13: int               # 1..13 (или 0 для дня выравнивания вне 13×28)
    week_of_cycle: int          # 1..4 (или 0 для дня выравнивания)
    day_of_week: int            # 1..7 (или 0 для дня выравнивания)
    hour_24: int                # 0..23
    is_intercalary: bool        # True для 365-го (и 366-го) дня выравнивания к орбите Земли
    season: Season              # Астрономическая четверть орбиты с учётом полушария
    orbital_phase: float        # 0.0 .. 1.0 (фаза годовой орбиты от якоря солнцестояния)
    minute_60: int = 0          # 0..59 (точная биекция до секунды)
    second_60: int = 0          # 0..59 (точная биекция до секунды)


class SolarChronosCalendar:
    """
    Двухслойный небинарный адаптер времени:
      - Сохраняет 100% совместимость с UTC ISO-8601 (Гринвич) на входе/выходе счётчиков;
      - Проецирует любое время в равнодлинные 28-суточные циклы (13 × 28 = 364 + 1..2 дня
        выравнивания) с 4 глобальными астрономическими сезонами, привязанными к орбите Земли.
    Якорь начала солнечного года: зимнее солнцестояние (21 декабря, UTC).
    """

    def __init__(self, latitude_deg: float = 54.79, anchor_month: int = 12, anchor_day: int = 21) -> None:
        self.latitude_deg = float(latitude_deg)  # По умолчанию 54.79° N (Фленсбург)
        self.anchor_month = int(anchor_month)
        self.anchor_day = int(anchor_day)

    def _anchor_date(self, solar_year: int) -> date:
        return date(solar_year - 1, self.anchor_month, self.anchor_day)

    def utc_to_chronos(self, dt_or_iso: Any) -> ChronosStamp:
        if isinstance(dt_or_iso, str):
            s = dt_or_iso.strip()
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s).astimezone(timezone.utc)
        elif isinstance(dt_or_iso, datetime):
            dt = dt_or_iso.astimezone(timezone.utc) if dt_or_iso.tzinfo else dt_or_iso.replace(tzinfo=timezone.utc)
        else:
            raise TypeError("Ожидается datetime или ISO-8601 строка")

        d = dt.date()
        cand_anchor = date(d.year, self.anchor_month, self.anchor_day)
        if d >= cand_anchor:
            solar_year = d.year + 1
            start_d = cand_anchor
            next_start_d = date(d.year + 1, self.anchor_month, self.anchor_day)
        else:
            solar_year = d.year
            start_d = date(d.year - 1, self.anchor_month, self.anchor_day)
            next_start_d = cand_anchor

        days_in_this_solar_year = (next_start_d - start_d).days  # 365 или 366
        day_idx0 = (d - start_d).days
        day_of_year = day_idx0 + 1

        if day_idx0 < 364:
            cycle_13 = (day_idx0 // 28) + 1
            in_cycle = day_idx0 % 28
            week_of_cycle = (in_cycle // 7) + 1
            day_of_week = (in_cycle % 7) + 1
            is_intercalary = False
        else:
            cycle_13 = 0
            week_of_cycle = 0
            day_of_week = 0
            is_intercalary = True

        orbital_phase = (day_idx0 + (dt.hour + dt.minute / 60.0 + dt.second / 3600.0) / 24.0) / float(days_in_this_solar_year)
        raw_q = min(3, int(orbital_phase * 4.0))

        # Южное полушарие (< -10°): инверсия сезонов на полгода;
        # Экватор (-10°..+10°): 4 орбитальных квартала (реальную амплитуду задаёт локальная ОГАС-телеметрия).
        if self.latitude_deg < -10.0:
            season = Season((raw_q + 2) % 4)
        else:
            season = Season(raw_q)

        return ChronosStamp(
            utc_iso=dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            solar_year=solar_year,
            day_of_solar_year=day_of_year,
            cycle_13=cycle_13,
            week_of_cycle=week_of_cycle,
            day_of_week=day_of_week,
            hour_24=dt.hour,
            is_intercalary=is_intercalary,
            season=season,
            orbital_phase=round(orbital_phase, 6),
            minute_60=dt.minute,
            second_60=dt.second,
        )

    def chronos_to_utc(self, solar_year: int, day_of_solar_year: int, hour_24: int = 0, minute_60: int = 0, second_60: int = 0) -> datetime:
        """Обратное преобразование Хронос -> UTC (точная биекция до секунды)."""
        start_d = self._anchor_date(solar_year)
        next_start_d = self._anchor_date(solar_year + 1)
        max_days = (next_start_d - start_d).days
        if not (1 <= day_of_solar_year <= max_days):
            raise ValueError(f"day_of_solar_year={day_of_solar_year} вне диапазона 1..{max_days}")
        if not (0 <= hour_24 <= 23):
            raise ValueError(f"hour_24={hour_24} вне диапазона 0..23")
        if not (0 <= minute_60 <= 59) or not (0 <= second_60 <= 59):
            raise ValueError(f"minute_60={minute_60}, second_60={second_60} вне диапазона 0..59")
        target_d = start_d + timedelta(days=day_of_solar_year - 1)
        return datetime(target_d.year, target_d.month, target_d.day, hour_24, minute_60, second_60, tzinfo=timezone.utc)


# =============================================================================
# 2. ТРЁХПАРАМЕТРИЧЕСКИЙ СЕЗОННЫЙ КАЛИБРАТОР 20 УЗЛОВ + CUSUM + ЗАМОК ОГАС
# =============================================================================

DEFAULT_20_NODES: List[Dict[str, Any]] = [
    {"node_idx": 0, "node_id": "Электростанция_1", "e_spec": 1.11, "eta_ex": 0.90, "labor_h": 0.0004},
    {"node_idx": 1, "node_id": "Электростанция_2", "e_spec": 1.15, "eta_ex": 0.87, "labor_h": 0.0005},
    {"node_idx": 2, "node_id": "Ферма_Зерно_Молоко", "e_spec": 0.656, "eta_ex": 0.50, "labor_h": 0.0009},
    {"node_idx": 3, "node_id": "Ферма_Овощи_Фрукты", "e_spec": 0.42, "eta_ex": 0.48, "labor_h": 0.012},
    {"node_idx": 4, "node_id": "Пекарня_Центр", "e_spec": 1.35, "eta_ex": 0.46, "labor_h": 0.045},
    {"node_idx": 5, "node_id": "Пекарня_Район", "e_spec": 1.45, "eta_ex": 0.44, "labor_h": 0.055},
    {"node_idx": 6, "node_id": "Продуктовый_рынок", "e_spec": 0.85, "eta_ex": 0.55, "labor_h": 0.08},
    {"node_idx": 7, "node_id": "Хозяйственный_рынок", "e_spec": 0.52, "eta_ex": 0.60, "labor_h": 0.06},
    {"node_idx": 8, "node_id": "Грузовой_автопарк", "e_spec": 0.92, "eta_ex": 0.34, "labor_h": 0.035},
    {"node_idx": 9, "node_id": "Автомастерская", "e_spec": 4.20, "eta_ex": 0.52, "labor_h": 1.00},
    {"node_idx": 10, "node_id": "Модульная_мастерская", "e_spec": 14.5, "eta_ex": 0.55, "labor_h": 1.80},
    {"node_idx": 11, "node_id": "Больница", "e_spec": 18.0, "eta_ex": 0.50, "labor_h": 1.50},
    {"node_idx": 12, "node_id": "Центр_здоровья", "e_spec": 5.50, "eta_ex": 0.55, "labor_h": 0.75},
    {"node_idx": 13, "node_id": "Школа", "e_spec": 3.80, "eta_ex": 0.58, "labor_h": 0.35},
    {"node_idx": 14, "node_id": "Детский_сад", "e_spec": 4.10, "eta_ex": 0.58, "labor_h": 0.50},
    {"node_idx": 15, "node_id": "НИИ", "e_spec": 9.50, "eta_ex": 0.60, "labor_h": 2.20},
    {"node_idx": 16, "node_id": "Парикмахерская", "e_spec": 1.40, "eta_ex": 0.62, "labor_h": 0.60},
    {"node_idx": 17, "node_id": "Косметическая_студия", "e_spec": 1.80, "eta_ex": 0.60, "labor_h": 0.80},
    {"node_idx": 18, "node_id": "Бытовой_ремонт", "e_spec": 2.60, "eta_ex": 0.58, "labor_h": 1.00},
    {"node_idx": 19, "node_id": "Прачечная_Сервис", "e_spec": 1.10, "eta_ex": 0.48, "labor_h": 0.08},
]


class SeasonalNodeCalibratorOPT4:
    """
    Трёхпараметрический сезонный калибратор OPT-4:
      - Вектор состояния для каждого узла i и каждого из 4 сезонов s in {0, 1, 2, 3}:
          theta[s, i, :] = [e_spec_kwh_per_unit, eta_ex, labor_h_per_unit]
      - Замок ОГАС: если ogas_verified_mask[i] == False -> вес строго 0.
      - Робастное 3·MAD демпфирование разового шторма (окно ограничено max_hist=12).
      - CUSUM-детектор устойчивого сдвига (3 подтверждённых ОГАС-такта одного знака).
    """

    PARAM_NAMES = ("e_spec", "eta_ex", "labor_h")

    def __init__(
        self,
        presets_20_file: Optional[str] = None,
        preset_key: str = "M3_MODERN_NORTH_DE_2026",
        latitude_deg: float = 54.79,
        prior_strength_n0: float = 2.5,
        cusum_confirm_ticks: int = 3,
        shift_tol: float = 0.08,
        max_hist_len: int = 12,
    ) -> None:
        self.calendar = SolarChronosCalendar(latitude_deg=latitude_deg)
        self.n0 = float(prior_strength_n0)
        self.cusum_confirm_ticks = int(cusum_confirm_ticks)
        self.shift_tol = float(shift_tol)
        self.max_hist_len = int(max_hist_len)

        if presets_20_file is not None:
            with open(presets_20_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.node_ids = [nd["node_id"] for nd in raw["nodes"]]
            base_vec = np.array(
                [
                    [
                        nd[preset_key]["e_spec_kwh_per_unit"],
                        nd[preset_key]["eta_ex_prior"],
                        nd[preset_key]["labor_h_per_unit"],
                    ]
                    for nd in raw["nodes"]
                ],
                dtype=float,
            )
        else:
            self.node_ids = [nd["node_id"] for nd in DEFAULT_20_NODES]
            base_vec = np.array([[nd["e_spec"], nd["eta_ex"], nd["labor_h"]] for nd in DEFAULT_20_NODES], dtype=float)

        self.n_nodes = len(self.node_ids)
        self.prior = np.tile(base_vec[np.newaxis, :, :], (4, 1, 1))
        self.est = self.prior.copy()
        self.valid_counts = np.zeros((4, self.n_nodes, 3), dtype=int)

        self.clean_history: List[List[List[List[float]]]] = [
            [[[] for _ in range(3)] for _ in range(self.n_nodes)] for _ in range(4)
        ]

        self.cusum_sign = np.zeros((4, self.n_nodes, 3), dtype=int)
        self.cusum_streak = np.zeros((4, self.n_nodes, 3), dtype=int)
        self.cusum_buf: List[List[List[List[float]]]] = [
            [[[] for _ in range(3)] for _ in range(self.n_nodes)] for _ in range(4)
        ]

        self.rejected_ogas_count = 0
        self.damped_storm_count = 0
        self.regime_shift_resets = 0
        self.intercalary_ticks_seen = 0

    def _valid_param_bounds(self, p_idx: int, val: float) -> bool:
        if not math.isfinite(val) or val <= 0.0:
            return False
        if p_idx == 1 and val > 1.0 + EPS:  # 2-й закон термодинамики: eta_ex <= 1.0
            return False
        return True

    def update_tick(
        self,
        utc_timestamp: Any,
        measured_vec: np.ndarray,
        ogas_verified_mask: np.ndarray,
    ) -> Dict[str, Any]:
        """Обновляет сезонные оценки 20 узлов по 3 параметрам с привязкой к Хроносу."""
        stamp = self.calendar.utc_to_chronos(utc_timestamp)
        s = int(stamp.season)
        if stamp.is_intercalary:
            self.intercalary_ticks_seen += 1

        meas = np.asarray(measured_vec, dtype=float)
        assert meas.shape == (self.n_nodes, 3), f"Ожидалась матрица ({self.n_nodes}, 3), получено {meas.shape}"

        accepted_nodes = 0
        shifts_this_tick = 0

        for i in range(self.n_nodes):
            if not bool(ogas_verified_mask[i]):
                self.rejected_ogas_count += 1
                continue

            if not all(self._valid_param_bounds(p, float(meas[i, p])) for p in range(3)):
                self.rejected_ogas_count += 1
                continue

            node_ok = True
            for p in range(3):
                raw_val = float(meas[i, p])

                ref = self.est[s, i, p]
                rel_dev = (raw_val - ref) / max(ref, EPS)

                # 1) Обновляем CUSUM-счётчик устойчивого одностороннего сдвига
                if abs(rel_dev) > self.shift_tol:
                    sgn = 1 if rel_dev > 0.0 else -1
                    if self.cusum_sign[s, i, p] == sgn:
                        self.cusum_streak[s, i, p] += 1
                        self.cusum_buf[s][i][p].append(raw_val)
                    else:
                        self.cusum_sign[s, i, p] = sgn
                        self.cusum_streak[s, i, p] = 1
                        self.cusum_buf[s][i][p] = [raw_val]
                else:
                    self.cusum_sign[s, i, p] = 0
                    self.cusum_streak[s, i, p] = 0
                    self.cusum_buf[s][i][p] = []

                # 2) Подтверждённый структурный сдвиг (3 подряд ОГАС-такта одного знака)
                if self.cusum_streak[s, i, p] >= self.cusum_confirm_ticks:
                    new_level = float(np.median(self.cusum_buf[s][i][p][-self.cusum_confirm_ticks:]))
                    if p == 1:
                        new_level = min(1.0, max(1e-4, new_level))
                    self.est[s, i, p] = new_level
                    self.clean_history[s][i][p] = list(self.cusum_buf[s][i][p][-self.cusum_confirm_ticks:])
                    self.valid_counts[s, i, p] = self.cusum_confirm_ticks
                    self.cusum_sign[s, i, p] = 0
                    self.cusum_streak[s, i, p] = 0
                    self.cusum_buf[s][i][p] = []
                    self.regime_shift_resets += 1
                    shifts_this_tick += 1
                    continue

                # 3) Робастное 3·MAD демпфирование разового шторма
                hist = self.clean_history[s][i][p]
                if len(hist) >= 3:
                    med = float(np.median(hist[-6:]))
                    mad = float(np.median(np.abs(np.array(hist[-6:]) - med)))
                    band = max(3.0 * mad, 0.22 * med)
                    if abs(raw_val - med) > band:
                        clipped = med + math.copysign(band, raw_val - med)
                        self.damped_storm_count += 1
                    else:
                        clipped = raw_val
                else:
                    if abs(raw_val - ref) > 0.25 * ref:
                        clipped = ref + math.copysign(0.25 * ref, raw_val - ref)
                        self.damped_storm_count += 1
                    else:
                        clipped = raw_val

                if p == 1:
                    clipped = min(1.0, max(1e-4, clipped))

                self.valid_counts[s, i, p] += 1
                alpha_t = max(0.20, 1.0 / (self.n0 + self.valid_counts[s, i, p] * 0.45))
                self.est[s, i, p] = (1.0 - alpha_t) * self.est[s, i, p] + alpha_t * clipped
                self.clean_history[s][i][p].append(clipped)
                if len(self.clean_history[s][i][p]) > self.max_hist_len:
                    self.clean_history[s][i][p] = self.clean_history[s][i][p][-self.max_hist_len:]

            if node_ok:
                accepted_nodes += 1

        return {
            "chronos": stamp,
            "season": stamp.season.name,
            "accepted_nodes": accepted_nodes,
            "shifts_detected": shifts_this_tick,
            "rejected_ogas_total": self.rejected_ogas_count,
            "damped_storms_total": self.damped_storm_count,
            "regime_shifts_total": self.regime_shift_resets,
        }


# =============================================================================
# 3. МАТЕМАТИЧЕСКОЕ СРАВНЕНИЕ ССУДНОГО ПРОЦЕНТА ЗА 10 ЛЕТ ПО МОДЕЛЯМ ВРЕМЕНИ
# =============================================================================

def _require_finite_float(val: Any, name: str) -> float:
    """Строгая fail-closed проверка конечного числа с запретом bool."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite real number (not bool)")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"{name} must be finite")
    return fv


def compare_compound_interest_10y(
    principal: float = 1000.0,
    annual_rates: Tuple[float, ...] = (0.05, 0.08, 0.10, 0.20),
    years: int = 10,
) -> List[Dict[str, Any]]:
    """
    Точное математическое сравнение роста ссудного долга за `years` солнечных лет
    (3652.425 суток при years=10) в разных календарных конвенциях.
    """
    principal = _require_finite_float(principal, "principal")
    if principal <= 0.0:
        raise ValueError("principal must be > 0")
    if isinstance(years, bool) or not isinstance(years, int) or years < 1:
        raise ValueError("years must be a positive integer (>= 1)")
    if isinstance(annual_rates, (str, bytes)) or not isinstance(annual_rates, Collection):
        raise ValueError("annual_rates must be a non-string collection of finite rates")
    parsed_rates = []
    for r_raw in annual_rates:
        rv = _require_finite_float(r_raw, "annual_rates item")
        if rv < 0.0:
            raise ValueError("annual_rates items must be >= 0")
        parsed_rates.append(rv)
    annual_rates = tuple(parsed_rates)
    rows = []
    act_days_total = SOLAR_YEAR_DAYS * years
    act360_boost = SOLAR_YEAR_DAYS / BANKER_YEAR_DAYS  # 1.0145625 (+1.45625% скрытого ускорения)

    for r in annual_rates:
        qbit_r0 = principal
        try:
            greg_12m = principal * ((1.0 + r / 12.0) ** (12 * years))
            chronos_13c_same_r = principal * ((1.0 + r / 13.0) ** (13 * years))
            continuous_fair = principal * math.exp(r * years)
            banker_act360_monthly = principal * ((1.0 + (r * act360_boost) / 12.0) ** (12 * years))
            banker_act360_daily = principal * ((1.0 + r / BANKER_YEAR_DAYS) ** act_days_total)
            fixed_per_period_13 = principal * ((1.0 + r / 12.0) ** (13 * years))
            eff_check = ((1.0 + r / BANKER_YEAR_DAYS) ** SOLAR_YEAR_DAYS) - 1.0
        except OverflowError as exc:
            raise ValueError(f"rate={r} and years={years} overflow finite float") from exc
        if not all(math.isfinite(x) for x in (greg_12m, chronos_13c_same_r, continuous_fair, banker_act360_monthly, banker_act360_daily, fixed_per_period_13, eff_check)):
            raise ValueError(f"rate={r} and years={years} overflow finite float")

        rows.append({
            "annual_rate_pct": round(r * 100, 1),
            "years": years,
            "qbit_r0": round(qbit_r0, 2),
            "greg_12m": round(greg_12m, 2),
            "chronos_13c_same_r": round(chronos_13c_same_r, 2),
            "diff_13c_vs_12m_abs": round(chronos_13c_same_r - greg_12m, 2),
            "diff_13c_vs_12m_pct": round((chronos_13c_same_r / greg_12m - 1.0) * 100.0, 3),
            "continuous_fair": round(continuous_fair, 2),
            "banker_act360_monthly": round(banker_act360_monthly, 2),
            "banker_act360_daily": round(banker_act360_daily, 2),
            "act360_hidden_extra_vs_12m_abs": round(banker_act360_monthly - greg_12m, 2),
            "act360_hidden_extra_vs_12m_pct": round((banker_act360_monthly / greg_12m - 1.0) * 100.0, 2),
            "fixed_per_period_13": round(fixed_per_period_13, 2),
            "act360_effective_annual_pct": round((((1.0 + r / BANKER_YEAR_DAYS) ** SOLAR_YEAR_DAYS) - 1.0) * 100.0, 3),
        })
    return rows


# =============================================================================
# 4. 10-ЛЕТНЯЯ МОДЕЛЬ НАКОПЛЕНИЯ МОЩНОСТЕЙ, ЭНЕРГИИ И ДОСТАТКА (1-Й ЗАКОН СТРОГО)
# =============================================================================

def _evaluate_opt4_3x50(
    min_phi_i: float,
    r_e_maint: float,
    eroi_lca_avg: float,
) -> Dict[str, Any]:
    """Non-compensatory 3x50 verdict for one OPT-4 branch (no cross-cycle masking)."""
    phi_clamped = max(0.0, min(1.0, min_phi_i))
    try:
        import triune_measure_50_v34 as tm50
        t50 = tm50.compute_triune_measure_50(
            phi_i_min=phi_clamped,
            kirchhoff_ok=True,
            blackout_detected=False,
            eta_ex_t=0.50,
            eta_ex_0=0.50,
            second_law_ok=True,
            r_e_maint=max(0.0, r_e_maint),
            r_k=max(0.0, r_e_maint),
            eroi_op=eroi_lca_avg,
        )
        return {
            "status_3x50": t50["status"],
            "M_50": t50["M_50"],
            "I_50": t50["I_50"],
            "R_50": t50["R_50"],
            "health_min_50": t50["health_min_50"],
            "contour2_allowed_3x50": t50["contour2_allowed"],
            "active_alerts_roles_3x50": list(t50["active_alerts_roles"]),
        }
    except ImportError:
        status = "PASS" if (phi_clamped >= 1.0 - EPS and r_e_maint >= 1.0 - EPS and eroi_lca_avg > 3.0 + EPS) else "DEFICIT"
        m50 = round(50.0 * phi_clamped, 2)
        eroi_norm = max(0.0, (eroi_lca_avg - 1.0) / 9.0)
        r50 = round(50.0 * min(1.0, max(0.0, r_e_maint), eroi_norm), 2)
        return {
            "status_3x50": status,
            "M_50": m50,
            "I_50": 50.0,
            "R_50": r50,
            "health_min_50": min(m50, 50.0, r50),
            "contour2_allowed_3x50": status == "PASS",
            "active_alerts_roles_3x50": [] if status == "PASS" else (["MASTER"] if phi_clamped < 1.0 - EPS else ["ARCHITECT"]),
        }


def simulate_10y_sustainable_accumulation(
    years: int = 10,
    init_capacity_kwh_cycle: float = 100_000.0,
    basic_need_contour1_kwh_cycle: float = 60_000.0,
    debt_principal_init: float = 400_000.0,
    debt_rate_annual: float = 0.08,
    physical_depreciation_annual: float = 0.04,
    capex_productivity_ratio: float = 0.35,  # Эквивалент EPBT ~ 2.86 лет (ISO 14040)
    reinvest_share_surplus: float = 0.45,    # Потолок W_build (beta = 45% профицита в legacy-режиме)
    eroi_lca_avg: float = 8.5,
    winter_shock_year: Optional[Union[int, Collection[int]]] = 4,  # Год или набор лет суровой зимы (напр. 4 или (4, 7), -25% на 2 цикла)
    std_a_efficiency_annual: float = 0.015,  # Стандарт A: +1.5 %/год роста энергоэффективности
    *,
    time_base: str = "solar_aligned",        # "solar_aligned" (365.2425/360/13) | "exact_28d" (28/360 -> 13*28=364d)
    buffer_cap_kwh: float = 0.0,             # Физический сезонный буфер B_phys (0.0 = legacy-режим без буфера)
    buffer_charge_share: float = 0.25,       # Доля профицита на пополнение буфера до потолка
    buffer_decay_per_cycle: float = 0.008,   # Потери хранения по 2-му закону термодинамики (~10%/год)
    priority_maint_first: bool = False,      # True = Контур I -> Буфер (25%) -> VIF (25%) -> 100% износа -> рост -> Контур II
    catchup_maint_to_init: bool = False,     # True = догоняющий ремонт до max(cap, init_cap) без подмены долей роста
    growth_share_after_maint: float = 0.10,  # Доля чистого остатка после ремонта на расширение мощности
    local_retention_ratio: float = 1.0,      # Доля выплат участникам (50% vif-gage), остающаяся внутри ячейки
    vif_to_maint_share: float = 0.50,        # Доля возврата vif-gage в пул мощностей M_mod
    apply_std_a_all_branches: bool = False,  # True = симметричное снижение энергоёмкости во всех ветках (контроль для экономиста)
) -> Dict[str, Any]:
    """
    Сопоставляет 10 лет (130 равнодлинных циклов x 28 суток, 4 сезона) на одной физической базе
    со строгим соблюдением 1-го закона термодинамики на каждом такте (0 потерянных кВт*ч):
      - debt_model_ACT360: внешний долг (по умолчанию ACT/360 8%/год, равное погашение тела 10 лет).
      - debt_model_r0_same_schedule: тот же самый 10-летний график погашения тела при r = 0% (чистый вклад ставки).
      - external_r0_loan: внешний заём r = 0%, погашение 25% профицита (отток тела из ячейки).
      - qbit_r0_chronos13x28: беспроцентный контур QBit (живой залог vif-gage, раздельные потоки буфера и выплат).
      - qbit_r0_stdA_efficiency: тот же контур QBit + Стандарт A (снижение потребности на 1.5%/год).

    По умолчанию сохраняет совместимость с базовыми тестами legacy OPT-4 (buffer_cap_kwh=0.0,
    priority_maint_first=False, time_base="solar_aligned"), но ВСЕГДА вычисляет некомпенсаторный
    вердикт 3x50 по худшему циклу (без замазывания зимнего дефицита летним избытком) и возвращает
    полные некруглённые аккумуляторы для воспроизведения без хардкода.
    """
    if isinstance(years, bool) or not isinstance(years, int) or years < 1:
        raise ValueError("years must be a positive integer (>= 1)")
    init_capacity_kwh_cycle = _require_finite_float(init_capacity_kwh_cycle, "init_capacity_kwh_cycle")
    basic_need_contour1_kwh_cycle = _require_finite_float(basic_need_contour1_kwh_cycle, "basic_need_contour1_kwh_cycle")
    debt_principal_init = _require_finite_float(debt_principal_init, "debt_principal_init")
    debt_rate_annual = _require_finite_float(debt_rate_annual, "debt_rate_annual")
    physical_depreciation_annual = _require_finite_float(physical_depreciation_annual, "physical_depreciation_annual")
    capex_productivity_ratio = _require_finite_float(capex_productivity_ratio, "capex_productivity_ratio")
    reinvest_share_surplus = _require_finite_float(reinvest_share_surplus, "reinvest_share_surplus")
    eroi_lca_avg = _require_finite_float(eroi_lca_avg, "eroi_lca_avg")
    std_a_efficiency_annual = _require_finite_float(std_a_efficiency_annual, "std_a_efficiency_annual")
    buffer_cap_kwh = _require_finite_float(buffer_cap_kwh, "buffer_cap_kwh")
    buffer_charge_share = _require_finite_float(buffer_charge_share, "buffer_charge_share")
    buffer_decay_per_cycle = _require_finite_float(buffer_decay_per_cycle, "buffer_decay_per_cycle")
    growth_share_after_maint = _require_finite_float(growth_share_after_maint, "growth_share_after_maint")
    local_retention_ratio = _require_finite_float(local_retention_ratio, "local_retention_ratio")
    vif_to_maint_share = _require_finite_float(vif_to_maint_share, "vif_to_maint_share")

    if init_capacity_kwh_cycle <= 0.0:
        raise ValueError("init_capacity_kwh_cycle must be > 0")
    if basic_need_contour1_kwh_cycle <= 0.0:
        raise ValueError("basic_need_contour1_kwh_cycle must be > 0")
    if debt_principal_init < 0.0:
        raise ValueError("debt_principal_init must be >= 0")
    if debt_rate_annual < 0.0:
        raise ValueError("debt_rate_annual must be >= 0")
    if not (0.0 < physical_depreciation_annual < 1.0):
        raise ValueError("physical_depreciation_annual must lie in (0, 1) per 2nd Law")
    if capex_productivity_ratio <= 0.0:
        raise ValueError("capex_productivity_ratio must be > 0")
    if not (0.0 <= reinvest_share_surplus <= 1.0):
        raise ValueError("reinvest_share_surplus must lie in [0, 1]")
    if eroi_lca_avg <= 1.0:
        raise ValueError("eroi_lca_avg must be > 1.0")
    if not (0.0 <= std_a_efficiency_annual < 1.0):
        raise ValueError("std_a_efficiency_annual must lie in [0, 1)")
    if not isinstance(priority_maint_first, bool) or not isinstance(catchup_maint_to_init, bool) or not isinstance(apply_std_a_all_branches, bool):
        raise ValueError("priority_maint_first, catchup_maint_to_init, and apply_std_a_all_branches must be strict bool")
    if winter_shock_year is None:
        shock_years: frozenset = frozenset()
    elif isinstance(winter_shock_year, bool):
        raise ValueError("winter_shock_year cannot be bool")
    elif isinstance(winter_shock_year, int):
        if not (1 <= winter_shock_year <= years):
            raise ValueError(f"winter_shock_year={winter_shock_year} out of [1, {years}]")
        shock_years = frozenset((winter_shock_year,))
    elif isinstance(winter_shock_year, (list, tuple, set, frozenset)):
        parsed_sy: List[int] = []
        for sy in winter_shock_year:
            if isinstance(sy, bool) or not isinstance(sy, int) or not (1 <= sy <= years):
                raise ValueError(f"Invalid year {sy!r} in winter_shock_year (expected int in [1, {years}])")
            parsed_sy.append(sy)
        shock_years = frozenset(parsed_sy)
    else:
        raise ValueError(f"Unsupported winter_shock_year type: {type(winter_shock_year).__name__}")
    if time_base not in ("solar_aligned", "exact_28d"):
        raise ValueError(f"Unsupported time_base={time_base!r}; expected 'solar_aligned' or 'exact_28d'")
    if buffer_cap_kwh < 0.0:
        raise ValueError("buffer_cap_kwh must be >= 0")
    if not (0.0 <= buffer_charge_share <= 1.0) or not (0.0 <= buffer_decay_per_cycle < 1.0):
        raise ValueError("buffer shares/decay out of bounds")
    if buffer_cap_kwh > 0.0 and buffer_decay_per_cycle <= 0.0:
        raise ValueError("buffer_decay_per_cycle must be > 0 when buffer_cap_kwh > 0 per 2nd Law")
    if not (0.0 <= growth_share_after_maint <= 1.0) or not (0.0 <= local_retention_ratio <= 1.0) or not (0.0 <= vif_to_maint_share <= 1.0):
        raise ValueError("allocation ratios must lie in [0, 1]")

    cycles_per_year = 13
    total_cycles = years * cycles_per_year
    simulated_days = float(total_cycles * 28) if time_base == "exact_28d" else float(SOLAR_YEAR_DAYS * years)
    dep_cycle = 1.0 - ((1.0 - physical_depreciation_annual) ** (1.0 / cycles_per_year))
    eff_k = capex_productivity_ratio / cycles_per_year
    if time_base == "exact_28d":
        r_cycle_act360 = debt_rate_annual * (28.0 / BANKER_YEAR_DAYS)
        eff_annual_pct = (((1.0 + r_cycle_act360) ** cycles_per_year) - 1.0) * 100.0
    else:
        r_cycle_act360 = (debt_rate_annual * (SOLAR_YEAR_DAYS / BANKER_YEAR_DAYS)) / cycles_per_year
        eff_annual_pct = (((1.0 + debt_rate_annual / BANKER_YEAR_DAYS) ** SOLAR_YEAR_DAYS) - 1.0) * 100.0

    season_demand_mult = {0: 1.18, 1: 1.00, 2: 0.88, 3: 1.04}
    season_gen_mult = {0: 0.94, 1: 1.03, 2: 1.08, 3: 0.98}

    def _run_branch(mode: str) -> Dict[str, Any]:
        cap = init_capacity_kwh_cycle
        debt = debt_principal_init
        buf = 0.0
        r_cycle = r_cycle_act360 if mode == "debt_act360" else 0.0
        std_a = std_a_efficiency_annual if (mode == "qbit_stdA" or apply_std_a_all_branches) else 0.0

        cum_ne = cum_c1_req = cum_c1_del = cum_reinv = cum_c2 = 0.0
        cum_int_paid = cum_princ_paid = cum_cap_int = cum_ext_leak = 0.0
        cum_buf_loss = cum_buf_charged = cum_buf_drawn = cum_vif_payout_local = 0.0
        min_phi = 999.0
        deficit_cycles = 0
        freed_cycle: Optional[int] = None

        for c in range(1, total_cycles + 1):
            yr_idx = (c - 1) // cycles_per_year + 1
            in_yr_cycle = (c - 1) % cycles_per_year
            season_idx = min(3, int(in_yr_cycle * 4.0 / cycles_per_year))
            need_c1 = basic_need_contour1_kwh_cycle * season_demand_mult[season_idx]
            if std_a > 0.0:
                need_c1 *= (1.0 - std_a) ** (c / float(cycles_per_year))
            gen_m = season_gen_mult[season_idx]
            if yr_idx in shock_years and in_yr_cycle in (0, 1):
                gen_m *= 0.75

            buf_start = buf
            buf_loss = buf * buffer_decay_per_cycle if buffer_cap_kwh > 0.0 else 0.0
            buf -= buf_loss
            cum_buf_loss += buf_loss

            net_e = cap * gen_m * (1.0 - 1.0 / eroi_lca_avg)
            cum_ne += net_e
            cum_c1_req += need_c1

            paid_int = paid_princ = unpaid_int = ext_leak_c = vif_reinv = vif_hh_local = 0.0
            if mode in ("debt_act360", "debt_r0_same"):
                interest_due = debt * r_cycle
                princ_sched = min(debt, debt_principal_init / total_cycles)
                debt_service_req = interest_due + princ_sched

                if buffer_cap_kwh > 0.0:
                    max_extractable = max(0.0, (net_e + buf) - need_c1 * 0.85)
                    paid_to_bank = min(debt_service_req, max_extractable)
                    paid_int = min(interest_due, paid_to_bank)
                    paid_princ = max(0.0, paid_to_bank - paid_int)
                    unpaid_int = max(0.0, interest_due - paid_int)
                    debt = max(0.0, debt - paid_princ) + unpaid_int
                    ext_leak_c = paid_to_bank
                    rem_after_bank = net_e - paid_to_bank
                    if rem_after_bank >= need_c1:
                        c1_del = need_c1
                        surplus = rem_after_bank - need_c1
                    else:
                        draw = min(buf, need_c1 - rem_after_bank)
                        buf -= draw
                        cum_buf_drawn += draw
                        c1_del = rem_after_bank + draw
                        surplus = 0.0
                else:
                    avail_after_debt = net_e - debt_service_req
                    if avail_after_debt >= need_c1:
                        c1_del = need_c1
                        surplus = avail_after_debt - need_c1
                        paid_int = interest_due
                        paid_princ = princ_sched
                        debt = max(0.0, debt - paid_princ)
                    else:
                        max_extractable = max(0.0, net_e - need_c1 * 0.85)
                        paid_to_bank = min(debt_service_req, max_extractable)
                        paid_int = min(interest_due, paid_to_bank)
                        paid_princ = max(0.0, paid_to_bank - paid_int)
                        unpaid_int = max(0.0, interest_due - paid_int)
                        debt = max(0.0, debt - paid_princ) + unpaid_int
                        c1_del = net_e - paid_to_bank
                        surplus = 0.0
                    ext_leak_c = paid_int + paid_princ

                phi_c = max(0.0, c1_del / need_c1)
                if phi_c < 1.0 - EPS:
                    deficit_cycles += 1
            else:
                if net_e < need_c1 - EPS:
                    draw = min(buf, need_c1 - net_e) if buffer_cap_kwh > 0.0 else 0.0
                    buf -= draw
                    cum_buf_drawn += draw
                    c1_del = net_e + draw
                    surplus = 0.0
                else:
                    c1_del = need_c1
                    surplus = net_e - need_c1
                phi_c = max(0.0, c1_del / need_c1)
                if phi_c < 1.0 - EPS:
                    deficit_cycles += 1

            min_phi = min(min_phi, phi_c)

            buf_charge = 0.0
            if buffer_cap_kwh > 0.0 and surplus > EPS and buf < buffer_cap_kwh - EPS:
                buf_charge = min(surplus * buffer_charge_share, buffer_cap_kwh - buf)
                buf += buf_charge
                cum_buf_charged += buf_charge
                surplus -= buf_charge

            if mode == "external_r0_surplus" and debt > EPS and surplus > EPS:
                vp = min(debt, surplus * 0.25)
                debt -= vp
                paid_princ = vp
                ext_leak_c = vp
                surplus -= vp
                if freed_cycle is None and debt <= EPS:
                    freed_cycle = c
            elif mode in ("qbit_r0", "qbit_stdA") and debt > EPS and surplus > EPS:
                vp = min(debt, surplus * 0.25)
                debt -= vp
                surplus -= vp
                vif_reinv = vp * vif_to_maint_share
                vif_hh = vp * (1.0 - vif_to_maint_share)
                vif_hh_local = vif_hh * local_retention_ratio
                ext_leak_c += vif_hh * (1.0 - local_retention_ratio)
                if freed_cycle is None and debt <= EPS:
                    freed_cycle = c

            if priority_maint_first:
                target_cap = max(cap, init_capacity_kwh_cycle) if catchup_maint_to_init else cap
                maint_needed_c = (target_cap - cap * (1.0 - dep_cycle)) / eff_k
                if catchup_maint_to_init and growth_share_after_maint == 0.0:
                    vif_to_reinv_used = min(vif_reinv, maint_needed_c)
                    vif_reinv_overflow = vif_reinv - vif_to_reinv_used
                else:
                    vif_to_reinv_used = vif_reinv
                    vif_reinv_overflow = 0.0
                extra_maint_req = max(0.0, maint_needed_c - vif_to_reinv_used)
                reinv_maint = min(surplus, extra_maint_req)
                surplus_after_maint = surplus - reinv_maint
                reinv_growth = surplus_after_maint * growth_share_after_maint
                reinv = vif_to_reinv_used + reinv_maint + reinv_growth
                c2_local = (surplus_after_maint - reinv_growth) + vif_hh_local + vif_reinv_overflow
            else:
                reinv = surplus * reinvest_share_surplus + vif_reinv
                c2_local = surplus * (1.0 - reinvest_share_surplus) + vif_hh_local

            cum_vif_payout_local += vif_hh_local

            balance_err = abs((net_e + buf_start) - (c1_del + reinv + c2_local + ext_leak_c + buf_loss + buf))
            assert balance_err < 1e-6, f"1st Law violation in {mode} cycle {c}: {balance_err}"

            cum_c1_del += c1_del
            cum_reinv += reinv
            cum_c2 += c2_local
            cum_int_paid += paid_int
            cum_princ_paid += paid_princ
            cum_cap_int += unpaid_int
            cum_ext_leak += ext_leak_c
            cap = cap * (1.0 - dep_cycle) + reinv * eff_k

        buf_stock_err = abs((cum_buf_charged - cum_buf_drawn - cum_buf_loss) - buf)
        assert buf_stock_err < 1e-6, f'Buffer stock conservation violation in {mode}: {buf_stock_err}'
        em_endog = ((init_capacity_kwh_cycle + cum_reinv * eff_k) - cap) / eff_k
        r_e_maint = cum_reinv / em_endog if em_endog > EPS else 0.0
        delta_e_phys = cum_ne - cum_c1_req - em_endog - cum_ext_leak - cum_buf_loss
        t50 = _evaluate_opt4_3x50(min_phi, r_e_maint, eroi_lca_avg)

        out: Dict[str, Any] = {
            "final_capacity_kwh_cycle": round(cap, 1),
            "capacity_growth_pct": round((cap / init_capacity_kwh_cycle - 1.0) * 100.0, 2),
            "cum_net_energy_kwh": round(cum_ne, 1),
            "total_interest_extracted": 0.0 if mode in ("qbit_r0", "qbit_stdA") else round(cum_int_paid, 1),
            "min_phi_I": round(min_phi, 3),
            "deficit_cycles": deficit_cycles,
            "cum_reinv_kwh": round(cum_reinv, 1),
            "cum_contour2_personal_kwh": round(cum_c2, 1),
            "end_capacity_unrounded": cap,
            "end_debt_unrounded": debt,
            "net_energy_kwh_unrounded": cum_ne,
            "cum_c1_required": cum_c1_req,
            "cum_c1_delivered": cum_c1_del,
            "cum_c1_shortfall": cum_c1_req - cum_c1_del,
            "cum_interest_paid": cum_int_paid,
            "cum_principal_paid": cum_princ_paid,
            "cum_capitalized_interest": cum_cap_int,
            "cum_external_outflow": cum_ext_leak,
            "reinv_kwh_unrounded": cum_reinv,
            "contour2_kwh_unrounded": cum_c2,
            "e_maint_required_endog": em_endog,
            "r_e_maint": r_e_maint,
            "delta_e_phys": delta_e_phys,
            "min_phi_i_unrounded": min_phi,
            "buffer_start_kwh": 0.0,
            "buffer_end_kwh": buf,
            "buffer_charged_kwh": cum_buf_charged,
            "buffer_drawn_kwh": cum_buf_drawn,
            "buffer_decay_loss_kwh": cum_buf_loss,
            "cum_vif_payout_local_kwh": cum_vif_payout_local,
            **t50,
        }
        if mode in ("debt_act360", "debt_r0_same"):
            out["final_debt_remaining"] = round(debt, 1)
        else:
            out["vif_remaining"] = round(debt, 1)
            out["vif_freed_at_cycle"] = freed_cycle
        if mode == "qbit_stdA":
            out["std_a_efficiency_annual_pct"] = round(std_a_efficiency_annual * 100, 2)
        return out

    return {
        "horizon_years": years,
        "total_cycles_28d": total_cycles,
        "time_base": time_base,
        "simulated_days": round(simulated_days, 3),
        "debt_rate_annual_pct": round(debt_rate_annual * 100, 1),
        "effective_annual_rate_pct": round(eff_annual_pct, 3),
        "winter_shock_year": winter_shock_year,
        "winter_shock_years": sorted(shock_years),
        "buffer_cap_kwh": buffer_cap_kwh,
        "buffer_decay_per_cycle": buffer_decay_per_cycle,
        "priority_maint_first": priority_maint_first,
        "catchup_maint_to_init": catchup_maint_to_init,
        "apply_std_a_all_branches": apply_std_a_all_branches,
        "local_retention_ratio": local_retention_ratio,
        "debt_model_ACT360": _run_branch("debt_act360"),
        "debt_model_r0_same_schedule": _run_branch("debt_r0_same"),
        "qbit_r0_chronos13x28": _run_branch("qbit_r0"),
        "external_r0_loan": _run_branch("external_r0_surplus"),
        "qbit_r0_stdA_efficiency": _run_branch("qbit_stdA"),
    }
