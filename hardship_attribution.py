"""
hardship_attribution.py
Патч OPT-1: знаковая (односторонняя) лог-атрибуция Hardship 20 % и правило 50/50
для внешней оболочки QBit (v2 / v3).

Исправленные дефекты (OPT-1):
  [FIX-SIGNED-ATTRIBUTION]  Вклад стороны засчитывается ТОЛЬКО в направлении
                            неблагоприятного сдвига s = sign(ln(alpha)).
                            Если внешний EROI рухнул (d_ext > 0), а мастер
                            модернизировал оборудование (d_int < 0), его
                            улучшение НЕ штрафуется правилом 50/50!
  [FIX-EROI-COLLAPSE]       При физическом коллапсе (EROI <= 1.0, eta <= 0 или
                            lambda <= 0) функция не падает с math.log ValueError,
                            а корректно фиксирует 100 % внешний форс-мажор.
  [FIX-IEEE754]             Все граничные пороги (5 %, 20 %, 15 %, EROI <= 3.0)
                            защищены допуском EPS = 1e-12.

Зависимости: только стандартная библиотека Python 3.8+.
"""

from dataclasses import dataclass
import math
from typing import Dict

EPS = 1e-12


@dataclass(frozen=True)
class HardshipResult:
    alpha: float
    rel_shift: float
    d_ext_log: float
    d_int_log: float
    share_external: float
    share_internal: float
    mitigating_internal: bool
    mitigating_external: bool
    zone: str
    hardship_triggered: bool
    split_rule: str
    legal_mode: str
    eroi_low_warning: bool = False

    def to_dict(self) -> Dict:
        return {
            "alpha": self.alpha,
            "rel_shift": self.rel_shift,
            "d_ext_log": self.d_ext_log,
            "d_int_log": self.d_int_log,
            "share_external": self.share_external,
            "share_internal": self.share_internal,
            "mitigating_internal": self.mitigating_internal,
            "mitigating_external": self.mitigating_external,
            "zone": self.zone,
            "hardship_triggered": self.hardship_triggered,
            "split_rule": self.split_rule,
            "legal_mode": self.legal_mode,
            "eroi_low_warning": self.eroi_low_warning,
        }


def _strict_finite_num(val, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} должен быть конечным числом (не bool), получено: {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} должен быть конечным (не NaN/inf), получено: {val!r}")
    return f


def compute_unit_gross_energy(b_spec: float, lambda_q: float, eta_ex: float, eroi_op: float) -> float:
    """Первичная брутто-энергия на единицу выпуска: b_spec / (lambda_q * eta_ex * (1 - 1/EROI_op))."""
    b = _strict_finite_num(b_spec, "b_spec")
    lam = _strict_finite_num(lambda_q, "lambda_q")
    eta = _strict_finite_num(eta_ex, "eta_ex")
    eroi = _strict_finite_num(eroi_op, "eroi_op")
    if b <= EPS:
        raise ValueError("b_spec должен быть конечным и строго > 0")
    if eroi <= 1.0 + EPS or eta <= EPS or lam <= EPS:
        return float("inf")
    return b / (lam * eta * (1.0 - 1.0 / eroi))


def evaluate_hardship_opt1(
    b_spec_0: float,
    lambda_0: float,
    eta_0: float,
    eroi_op_0: float,
    b_spec_t: float,
    lambda_t: float,
    eta_t: float,
    eroi_op_t: float,
    persistent_ticks: int,
    noise_tol: float = 0.05,
    hardship_tol: float = 0.20,
    hardship_min_ticks: int = 2,
    theta_mat: float = 0.15,
    eroi_min_critical: float = 3.0,
) -> HardshipResult:
    """
    Знаковая лог-аддитивная атрибуция сдвига физического якоря alpha = e_t / e_0:
      ln(alpha) = d_ext + d_int
      d_ext = ln((1 - 1/EROI_0)/(1 - 1/EROI_t)) + ln(lambda_0 / lambda_t)
      d_int = ln(eta_0 / eta_t) + ln(b_spec_t / b_spec_0)

    Ответственность распределяется строго по одностороннему вкладу в сторону
    фактического сдвига s = sign(ln(alpha)):
      a_ext = max(0, s * d_ext),   a_int = max(0, s * d_int)
    """
    if isinstance(persistent_ticks, bool) or not isinstance(persistent_ticks, int) or persistent_ticks < 0:
        raise ValueError("persistent_ticks должен быть строгим целым >= 0 (не bool)")
    e0 = compute_unit_gross_energy(b_spec_0, lambda_0, eta_0, eroi_op_0)
    et = compute_unit_gross_energy(b_spec_t, lambda_t, eta_t, eroi_op_t)

    if not math.isfinite(e0) or e0 <= EPS:
        raise ValueError("Базовая точка t_0 должна быть физически допустимой (EROI_0 > 1, eta_0 > 0, lambda_0 > 0)")

    # [FIX-EROI-COLLAPSE]: защита от math domain error при физическом обрыве
    if not math.isfinite(et):
        ext_failed = (eroi_op_t <= 1.0 + EPS) or (lambda_t <= EPS)
        int_failed = (eta_t <= EPS)
        if ext_failed and int_failed:
            s_ext, s_int = 0.5, 0.5
        elif ext_failed:
            s_ext, s_int = 1.0, 0.0
        else:
            s_ext, s_int = 0.0, 1.0
        alpha = float("inf")
        rel_shift = float("inf")
        abs_shift = float("inf")
        d_ext = float("inf") if ext_failed else 0.0
        d_int = float("inf") if int_failed else 0.0
        mit_int = False
        mit_ext = False
    else:
        alpha = et / e0
        rel_shift = alpha - 1.0
        abs_shift = abs(rel_shift)
        d_ext = math.log((1.0 - 1.0 / eroi_op_0) / (1.0 - 1.0 / eroi_op_t)) + math.log(lambda_0 / lambda_t)
        d_int = math.log(eta_0 / eta_t) + math.log(b_spec_t / b_spec_0)
        assert abs((d_ext + d_int) - math.log(alpha)) < 1e-11

        # Знаковая (односторонняя) атрибуция: компенсирующее улучшение не штрафуется!
        log_a = math.log(alpha)
        if abs(log_a) <= EPS:
            s_ext, s_int = 0.0, 0.0
            mit_int = mit_ext = False
        else:
            sign_shift = 1.0 if log_a > 0.0 else -1.0
            adv_ext = max(0.0, sign_shift * d_ext)
            adv_int = max(0.0, sign_shift * d_int)
            denom = adv_ext + adv_int
            s_ext = (adv_ext / denom) if denom > EPS else 0.0
            s_int = (adv_int / denom) if denom > EPS else 0.0
            mit_int = (sign_shift * d_int) < -EPS
            mit_ext = (sign_shift * d_ext) < -EPS

    eroi_low_warning = (eroi_op_t <= eroi_min_critical + EPS) or (not math.isfinite(et))

    # Трёхзонный фильтр с защитой IEEE-754 (EPS = 1e-12)
    if abs_shift < noise_tol - EPS:
        zone = "Зона 1 (<5%): Рабочий шум"
        hardship_triggered = False
        split_rule = "Не требуется (штатный цикл: Заказал -> Получил -> Пользуешься)"
        legal_mode = "0 бюрократии; договор по Q_0"
    elif abs_shift < hardship_tol - EPS:
        zone = "Зона 2 (5-20%): Наблюдаемый дрейф"
        hardship_triggered = False
        split_rule = "Не требуется (ниже порога Hardship 20%)"
        legal_mode = "Текущий договор строго по Q_0; телеметрия для будущих контрактов"
    else:
        instant_crit = (eroi_op_t <= eroi_min_critical + EPS) or (not math.isfinite(et))
        if persistent_ticks >= hardship_min_ticks or instant_crit:
            zone = "Зона 3 (>=20%): ПРОЦЕДУРА HARDSHIP"
            hardship_triggered = True
            if s_ext >= theta_mat - EPS and s_int >= theta_mat - EPS:
                split_rule = "СМЕШАННАЯ -> Договорное правило по умолчанию 50/50"
                legal_mode = "5-частное досье в Торговое право; 50/50 без споров за десятые доли %"
            elif s_ext >= theta_mat - EPS:
                note = " (внутреннее улучшение смягчило шок)" if mit_int else f" (внутренний вклад {s_int:.1%} < {theta_mat:.0%})"
                split_rule = f"ВНЕШНЯЯ ПРИЧИНА{note}"
                legal_mode = "Производитель не признаётся виновным; адаптация будущих условий по Торговому праву"
            else:
                note = " (внешнее улучшение смягчило сдвиг)" if mit_ext else f" (внешний вклад {s_ext:.1%} < {theta_mat:.0%})"
                split_rule = f"ВНУТРЕННЯЯ ПРИЧИНА{note}"
                legal_mode = "Техаудит оборудования; действующий договор по Q_0, Общий резерв не списывается"
        else:
            zone = "Зона 3 (ожидание подтверждения окна N_h)"
            hardship_triggered = False
            split_rule = f"Ожидание подтверждения ({persistent_ticks}/{hardship_min_ticks} такт) — защита от дребезга"
            legal_mode = "Зафиксировать в журнале без запуска процедуры"

    return HardshipResult(
        alpha=alpha,
        rel_shift=rel_shift,
        d_ext_log=d_ext,
        d_int_log=d_int,
        share_external=s_ext,
        share_internal=s_int,
        mitigating_internal=mit_int,
        mitigating_external=mit_ext,
        zone=zone,
        hardship_triggered=hardship_triggered,
        split_rule=split_rule,
        legal_mode=legal_mode,
        eroi_low_warning=eroi_low_warning,
    )
