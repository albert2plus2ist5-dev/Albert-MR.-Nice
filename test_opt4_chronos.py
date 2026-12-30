"""
test_opt4_chronos.py
Трёхпроходная верификация модуля seasonal_calibrator_opt4.py:
  1. Биекция двойного календаря UTC (12-60 / 24-7, включая CET +01:00) <-> Хронос (13×28 / 24-7)
     для обычного (365 дн.) и високосного (366 дн.) солнечного года.
  2. Четыре глобальных астрономических сезона (Север, Юг, Экватор, Полюс).
  3. Трёхпараметрический сезонный калибратор (e_spec, eta_ex, labor_h) + ОГАС + 3·MAD + CUSUM
     + загрузка внешнего JSON-пресета + ограничение памяти окна.
  4. 10-летнее математическое сравнение ссудного процента (12м vs 13×28 vs ACT/360 vs e^rT).
  5. 10-летняя биофизическая симуляция (5%, 8%, 10%, 20% ACT/360 vs QBit r=0) со строгим
     1-м законом термодинамики и стресс-тестом суровой зимы в Году 4.

Запуск: python test_opt4_chronos.py  или  pytest test_opt4_chronos.py -v
"""

from datetime import datetime, timedelta, timezone
import json
import os
import tempfile
import numpy as np

from seasonal_calibrator_opt4 import (
    DEFAULT_20_NODES,
    Season,
    SolarChronosCalendar,
    SeasonalNodeCalibratorOPT4,
    compare_compound_interest_10y,
    simulate_10y_sustainable_accumulation,
)


def test_calendar_full_year_leap_and_cet_timezone():
    """Биекция UTC <-> Хронос на 365 и 366 днях + корректная конвертация локального CET (+01:00)."""
    cal = SolarChronosCalendar(latitude_deg=54.79)

    start_2027 = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
    cycles_seen = {}
    intercalary_2027 = 0
    for d in range(365):
        dt = start_2027 + timedelta(days=d)
        st = cal.utc_to_chronos(dt)
        assert st.solar_year == 2027 and st.day_of_solar_year == d + 1
        assert cal.chronos_to_utc(st.solar_year, st.day_of_solar_year, st.hour_24) == dt
        if st.is_intercalary:
            intercalary_2027 += 1
            assert st.cycle_13 == 0 and st.week_of_cycle == 0 and st.day_of_week == 0
        else:
            cycles_seen[st.cycle_13] = cycles_seen.get(st.cycle_13, 0) + 1
            assert 1 <= st.week_of_cycle <= 4 and 1 <= st.day_of_week <= 7

    assert intercalary_2027 == 1
    assert len(cycles_seen) == 13 and all(cnt == 28 for cnt in cycles_seen.values())

    # Високосный солнечный год 2028 (366 суток -> 2 дня выравнивания)
    start_2028 = datetime(2027, 12, 21, 0, 0, 0, tzinfo=timezone.utc)
    intercalary_2028 = sum(1 for d in range(366) if cal.utc_to_chronos(start_2028 + timedelta(days=d)).is_intercalary)
    assert intercalary_2028 == 2

    # Конвертация местного времени Фленсбурга (CET +01:00 -> UTC)
    cet_stamp = cal.utc_to_chronos("2026-12-21T00:30:00+01:00")
    assert cet_stamp.utc_iso == "2026-12-20T23:30:00Z"
    assert cet_stamp.is_intercalary is True and cet_stamp.solar_year == 2026
    dt_sec = datetime(2027, 3, 15, 14, 37, 45, tzinfo=timezone.utc)
    st_sec = cal.utc_to_chronos(dt_sec)
    assert cal.chronos_to_utc(st_sec.solar_year, st_sec.day_of_solar_year, st_sec.hour_24, st_sec.minute_60, st_sec.second_60) == dt_sec


def test_calendar_four_seasons_hemispheres():
    """Четыре глобальных сезона: Северное полушарие, Южное (инверсия), Экватор и Полюс."""
    cal_north = SolarChronosCalendar(latitude_deg=+54.79)
    cal_south = SolarChronosCalendar(latitude_deg=-33.86)
    cal_eq = SolarChronosCalendar(latitude_deg=0.0)
    cal_pole = SolarChronosCalendar(latitude_deg=+85.0)

    jan, jul = "2027-01-15T10:00:00Z", "2027-07-15T10:00:00Z"
    assert cal_north.utc_to_chronos(jan).season == Season.S1_Q1
    assert cal_north.utc_to_chronos(jul).season == Season.S3_Q3
    assert cal_south.utc_to_chronos(jan).season == Season.S3_Q3
    assert cal_south.utc_to_chronos(jul).season == Season.S1_Q1
    assert cal_eq.utc_to_chronos(jan).season == Season.S1_Q1
    assert cal_pole.utc_to_chronos(jul).season == Season.S3_Q3


def test_opt4_json_loader_and_1tick_storm_vs_3tick_cusum():
    """Проверка загрузки внешнего JSON-пресета, защиты от 1-тактового шторма и срабатывания CUSUM ровно на 3-м такте."""
    tmp_json = {
        "schema_version": "1.0",
        "nodes": [
            {
                "node_idx": nd["node_idx"],
                "node_id": nd["node_id"],
                "M3_MODERN_NORTH_DE_2026": {
                    "e_spec_kwh_per_unit": nd["e_spec"],
                    "eta_ex_prior": nd["eta_ex"],
                    "labor_h_per_unit": nd["labor_h"],
                },
            }
            for nd in DEFAULT_20_NODES
        ],
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(tmp_json, tf, ensure_ascii=False)
        tmp_path = tf.name

    try:
        cal = SeasonalNodeCalibratorOPT4(presets_20_file=tmp_path, max_hist_len=12)
        base = cal.prior[0].copy()
        ok_all = np.ones(20, dtype=bool)
        dt0 = datetime(2027, 1, 5, 12, 0, 0, tzinfo=timezone.utc)

        # 5 спокойных недель -> база стабилизирована
        for w in range(5):
            cal.update_tick(dt0 + timedelta(days=w * 7), base, ok_all)
        shifts_before = cal.regime_shift_resets

        # 1-тактовый шторм (+60% на узле 4): должен задемпфироваться 3·MAD, НЕ запускать CUSUM!
        storm = base.copy()
        storm[4, 0] *= 1.60
        res_storm = cal.update_tick(dt0 + timedelta(days=35), storm, ok_all)
        assert res_storm["shifts_detected"] == 0 and cal.regime_shift_resets == shifts_before
        assert cal.damped_storm_count >= 1
        assert cal.est[0, 4, 0] < base[4, 0] * 1.08  # Оценка почти не дрогнула

        # Возврат к норме сбрасывает cusum_streak
        cal.update_tick(dt0 + timedelta(days=42), base, ok_all)
        assert cal.cusum_streak[0, 4, 0] == 0

        # Устойчивая модернизация узла 4 (-30% e_spec на 3 тактах подряд) -> CUSUM ровно на 3-м такте!
        mod = base.copy()
        mod[4, 0] *= 0.70
        r1 = cal.update_tick(dt0 + timedelta(days=49), mod, ok_all)
        r2 = cal.update_tick(dt0 + timedelta(days=56), mod, ok_all)
        r3 = cal.update_tick(dt0 + timedelta(days=63), mod, ok_all)
        assert r1["shifts_detected"] == 0 and r2["shifts_detected"] == 0 and r3["shifts_detected"] == 1
        assert abs(cal.est[0, 4, 0] - mod[4, 0]) < 1e-6
        e6_before = cal.est[0, 6, 0]
        bad_pkg = base.copy(); bad_pkg[6, 0] *= 2.50; bad_pkg[6, 1] = 1.45
        cal.update_tick(dt0 + timedelta(days=70), bad_pkg, ok_all)
        assert abs(cal.est[0, 6, 0] - e6_before) < 1e-12
    finally:
        os.remove(tmp_path)


def test_opt4_seasonal_3param_ogas_and_cusum_2years():
    """2-летний прогон (104 недели, 4 сезона × 20 узлов × 3 параметра + ОГАС-атаки + 2-й закон + модернизация)."""
    rng = np.random.default_rng(42)
    cal = SeasonalNodeCalibratorOPT4(latitude_deg=54.79, prior_strength_n0=2.0, cusum_confirm_ticks=3, shift_tol=0.08, max_hist_len=12)

    season_mults = np.array([
        [1.22, 0.94, 1.08],
        [1.00, 1.00, 1.00],
        [0.84, 1.06, 0.94],
        [1.08, 0.98, 1.04],
    ])
    node_offset = rng.uniform(0.85, 1.15, size=(20, 3))
    true_profiles = np.zeros((4, 20, 3), dtype=float)
    for s in range(4):
        true_profiles[s] = cal.prior[s] * node_offset * season_mults[s]
        true_profiles[s, :, 1] = np.clip(true_profiles[s, :, 1], 0.15, 0.98)

    start_err = float(np.sqrt(np.mean(((cal.est - true_profiles) / true_profiles) ** 2)))
    start_dt = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)

    cusum_bakery = False
    for w in range(104):
        dt = start_dt + timedelta(days=w * 7)
        s = int(cal.calendar.utc_to_chronos(dt).season)

        if w == 53:
            true_profiles[0, 4, 0] *= 0.70
            true_profiles[0, 4, 1] = min(0.95, true_profiles[0, 4, 1] * 1.22)

        meas = true_profiles[s] * rng.normal(1.0, 0.015, size=(20, 3))
        meas[:, 1] = np.clip(meas[:, 1], 0.05, 0.99)
        ogas_ok = np.ones(20, dtype=bool)

        if w in (5, 31, 60):
            meas[[2, 8], 0] *= 1.55
        if w in (4, 18, 40, 70):
            meas[[0, 4, 10], 0] *= 1.95
            ogas_ok[[0, 4, 10]] = False
        if w == 25:
            meas[6, 1] = 1.45  # Нарушение 2-го закона (eta_ex > 1.0)

        res = cal.update_tick(dt, meas, ogas_ok)
        if w in (53, 54, 55, 56) and res["shifts_detected"] > 0:
            cusum_bakery = True

    end_err = float(np.sqrt(np.mean(((cal.est - true_profiles) / true_profiles) ** 2)))
    bakery_err = abs(cal.est[0, 4, 0] - true_profiles[0, 4, 0]) / true_profiles[0, 4, 0]
    max_hist = max(len(cal.clean_history[s][i][p]) for s in range(4) for i in range(20) for p in range(3))

    assert end_err < start_err * 0.25
    assert cusum_bakery is True and bakery_err < 0.04
    assert cal.rejected_ogas_count >= 13
    assert max_hist <= 12  # Память строго ограничена
    print(
        f"  [OPT-4 4 seasons x 20 nodes x 3 params] RMSE {start_err*100:.2f}% -> {end_err*100:.2f}% "
        f"| Bakery post-mod err={bakery_err*100:.2f}% | OGAS rejected={cal.rejected_ogas_count} | max_hist={max_hist}"
    )


def test_10y_interest_and_accumulation_multirate():
    """10-летний компаратор ссудного процента и 10-летняя модель устойчивого накопления (с шоком зимы Года 4)."""
    rows = compare_compound_interest_10y(principal=1000.0, annual_rates=(0.05, 0.08, 0.10, 0.20), years=10)
    print("\n  [10-YEAR COMPOUND INTEREST COMPARISON, Principal = 1000]")
    print(f"  {'Rate':>5} | {'QBit r=0':>8} | {'Greg 12m':>9} | {'13x28(r)':>9} | {'e^(rT)':>9} | {'ACT/360 m':>9} | {'ACT/360 d':>9} | {'13x(r/12)':>9}")
    print("  " + "-" * 88)
    for row in rows:
        assert row["qbit_r0"] < row["greg_12m"] < row["chronos_13c_same_r"] < row["continuous_fair"]
        assert row["continuous_fair"] < row["banker_act360_monthly"] < row["banker_act360_daily"] < row["fixed_per_period_13"]
        print(
            f"  {row['annual_rate_pct']:>4.0f}% | {row['qbit_r0']:>8.2f} | {row['greg_12m']:>9.2f} | "
            f"{row['chronos_13c_same_r']:>9.2f} | {row['continuous_fair']:>9.2f} | "
            f"{row['banker_act360_monthly']:>9.2f} | {row['banker_act360_daily']:>9.2f} | {row['fixed_per_period_13']:>9.2f}"
        )

    print("\n  [10-YEAR PHYSICAL ACCUMULATION (130 cycles x 28d, 4 seasons + Year-4 Winter Shock -25%, 1st Law Strict)]")
    print(f"  {'Scenario':<22} | {'End Cap':>9} {'ΔCap':>7} | {'Interest':>10} | {'End Debt':>9} | {'Min Φ_I':>7} {'Def':>3} | {'Contour II':>12}")
    print("  " + "-" * 94)

    qbit_ref = None
    for rate in (0.05, 0.08, 0.10, 0.20):
        sim = simulate_10y_sustainable_accumulation(years=10, debt_rate_annual=rate, winter_shock_year=4)
        a = sim["debt_model_ACT360"]
        b = sim["qbit_r0_chronos13x28"]
        if qbit_ref is None:
            qbit_ref = b
        assert b["total_interest_extracted"] == 0.0
        c = sim["external_r0_loan"]; d = sim["qbit_r0_stdA_efficiency"]
        assert d["final_capacity_kwh_cycle"] > b["final_capacity_kwh_cycle"] > c["final_capacity_kwh_cycle"] > a["final_capacity_kwh_cycle"]
        assert b["cum_contour2_personal_kwh"] > a["cum_contour2_personal_kwh"]
        assert b["deficit_cycles"] <= a["deficit_cycles"]
        print(
            f"  Debt ACT/360 ({rate*100:2.0f}%/yr) | {a['final_capacity_kwh_cycle']:>9,.1f} {a['capacity_growth_pct']:>+6.1f}% | "
            f"{a['total_interest_extracted']:>10,.1f} | {a['final_debt_remaining']:>9,.1f} | "
            f"{a['min_phi_I']:>7.3f} {a['deficit_cycles']:>3d} | {a['cum_contour2_personal_kwh']:>12,.1f}"
        )
    print(
        f"  QBit r=0 (13x28)       | {qbit_ref['final_capacity_kwh_cycle']:>9,.1f} {qbit_ref['capacity_growth_pct']:>+6.1f}% | "
        f"{0.0:>10,.1f} | {qbit_ref['vif_remaining']:>9,.1f} | "
        f"{qbit_ref['min_phi_I']:>7.3f} {qbit_ref['deficit_cycles']:>3d} | {qbit_ref['cum_contour2_personal_kwh']:>12,.1f}"
    )
    print(f"  -> QBit Vif Gage freed at cycle {qbit_ref['vif_freed_at_cycle']}/130 (Year {qbit_ref['vif_freed_at_cycle']/13:.1f}), 0 kWh interest leaked.")



def test_opt4_buffered_3x50_and_local_retention():
    """Проверка v3.5: единый сезонный буфер OPT-4 <-> S-3, 3x50, раздельные потоки выплат, exact_28d и ловушки."""
    import qbit_s3_and_contour_v34 as s3c

    rows = compare_compound_interest_10y(principal=1000.0, annual_rates=(0.08,), years=10)
    assert abs(rows[0]["act360_effective_annual_pct"] - 8.454) < 0.005

    legacy = simulate_10y_sustainable_accumulation(years=10, debt_rate_annual=0.08, winter_shock_year=4)
    assert legacy["qbit_r0_chronos13x28"]["status_3x50"] == "DEFICIT"
    assert legacy["qbit_r0_chronos13x28"]["deficit_cycles"] == 2
    assert legacy["debt_model_r0_same_schedule"]["capacity_growth_pct"] > legacy["debt_model_ACT360"]["capacity_growth_pct"]
    assert "participant_accum_balance_kwh" not in legacy["qbit_r0_chronos13x28"]

    fair = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, local_retention_ratio=1.0,
    )
    assert fair["simulated_days"] == 3640.0
    assert fair["debt_model_ACT360"]["status_3x50"] == "DEFICIT"
    assert fair["debt_model_r0_same_schedule"]["status_3x50"] == "PASS"
    assert fair["external_r0_loan"]["status_3x50"] == "PASS"
    qb = fair["qbit_r0_chronos13x28"]
    assert qb["status_3x50"] == "PASS" and qb["deficit_cycles"] == 0 and qb["min_phi_i_unrounded"] >= 1.0 - 1e-9
    assert qb["buffer_decay_loss_kwh"] > 0.0 and qb["buffer_drawn_kwh"] > 0.0
    assert abs((qb["buffer_charged_kwh"] - qb["buffer_drawn_kwh"] - qb["buffer_decay_loss_kwh"]) - qb["buffer_end_kwh"]) < 1e-6
    assert abs(qb["cum_vif_payout_local_kwh"] - 200_000.0) < 1e-6

    # Единый вердикт OPT-4 <-> S-3 (audit_energy_reproduction_v34) по ВСЕМ 5 веткам в обоих режимах
    branches = (
        "debt_model_ACT360",
        "debt_model_r0_same_schedule",
        "external_r0_loan",
        "qbit_r0_chronos13x28",
        "qbit_r0_stdA_efficiency",
    )
    for mode_name, dataset in (("legacy", legacy), ("buffered_28d", fair)):
        for bk in branches:
            b = dataset[bk]
            s3_res = s3c.audit_energy_reproduction_v34(
                e_gross_inflow=b["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
                e_self_needs=b["net_energy_kwh_unrounded"] / 7.5,
                e_losses=0.0,
                e_c1_required=b["cum_c1_required"],
                e_useful_delivered=b["cum_c1_delivered"] + b["contour2_kwh_unrounded"],
                e_reinv_actual=b["reinv_kwh_unrounded"],
                e_maint_required_endog=b["e_maint_required_endog"],
                e_ext_leak=b["cum_external_outflow"],
                buffer_draw_used=b["buffer_drawn_kwh"],
                e_storage_charge=b["buffer_charged_kwh"],
                seasonal_buffer_window=True,
                buffer_start_kwh=b["buffer_start_kwh"],
                buffer_end_kwh=b["buffer_end_kwh"],
                buffer_decay_kwh=b["buffer_decay_loss_kwh"],
                min_phi_i=b["min_phi_i_unrounded"],
                e_c1_delivered=b["cum_c1_delivered"],
            )
            assert s3_res["status"] == b["status_3x50"], (
                f"OPT-4 vs S-3 mismatch ({mode_name}/{bk}): S3={s3_res['status']} vs 3x50={b['status_3x50']}"
            )
            assert abs(s3_res["unaccounted_energy_kwh"]) < 1e-2
            assert abs(s3_res["delta_E_phys"] - b["delta_e_phys"]) < 0.05, (
                f"delta_E_phys mismatch ({mode_name}/{bk}): S3={s3_res['delta_E_phys']} vs OPT4={b['delta_e_phys']}"
            )

    # Ловушка S-3 (a): истинное проедание буфера (B_end = 85 < B_start = 100) -> DEFICIT
    depl = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1000.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=710.0, e_reinv_actual=200.0, e_maint_required_endog=150.0,
        buffer_draw_used=50.0, e_storage_charge=40.0,
        seasonal_buffer_window=True, buffer_start_kwh=100.0, buffer_end_kwh=85.0, buffer_decay_kwh=5.0,
        min_phi_i=1.0,
    )
    assert depl["status"] == "DEFICIT" and depl["buffer_draw"] is True and abs(depl["net_buffer_depletion_kwh"] - 15.0) < 1e-6

    # Ловушка S-3 (b): подделка баланса буфера -> INVALID
    fraud = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1000.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=700.0, e_reinv_actual=200.0, e_maint_required_endog=150.0,
        buffer_draw_used=50.0, e_storage_charge=40.0,
        seasonal_buffer_window=True, buffer_start_kwh=100.0, buffer_end_kwh=100.0, buffer_decay_kwh=5.0,
        min_phi_i=1.0,
    )
    assert fraud["status"] == "INVALID"

    # Ловушка S-3 (c): отрицательный расход буфера (buffer_draw_used < 0) в сезонном режиме -> INVALID
    neg_bd = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1000.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=600.0, e_reinv_actual=200.0, e_maint_required_endog=150.0,
        buffer_draw_used=-50.0, e_storage_charge=50.0,
        seasonal_buffer_window=True, buffer_start_kwh=0.0, buffer_end_kwh=100.0, buffer_decay_kwh=0.0,
        min_phi_i=1.0,
    )
    assert neg_bd["status"] == "INVALID"

    # Ловушка S-3 (d): пропуск min_phi_i в сезонном режиме -> INVALID (не тихий PASS на legacy QBit!)
    leg_qb = legacy["qbit_r0_chronos13x28"]
    no_phi = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=leg_qb["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
        e_self_needs=leg_qb["net_energy_kwh_unrounded"] / 7.5,
        e_losses=0.0,
        e_c1_required=leg_qb["cum_c1_required"],
        e_useful_delivered=leg_qb["cum_c1_delivered"] + leg_qb["contour2_kwh_unrounded"],
        e_reinv_actual=leg_qb["reinv_kwh_unrounded"],
        e_maint_required_endog=leg_qb["e_maint_required_endog"],
        e_ext_leak=leg_qb["cum_external_outflow"],
        buffer_draw_used=leg_qb["buffer_drawn_kwh"],
        e_storage_charge=leg_qb["buffer_charged_kwh"],
        seasonal_buffer_window=True,
        buffer_start_kwh=leg_qb["buffer_start_kwh"],
        buffer_end_kwh=leg_qb["buffer_end_kwh"],
        buffer_decay_kwh=leg_qb["buffer_decay_loss_kwh"],
    )
    assert no_phi["status"] == "INVALID"

    # Ловушка S-3 (e): не-bool seasonal_buffer_window, битый balance_tol_rel или сезонные поля при False -> INVALID
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0, seasonal_buffer_window="no",
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0, balance_tol_rel=float("inf"),
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0,
        seasonal_buffer_window=False, buffer_start_kwh=100.0, buffer_end_kwh=50.0,
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0,
        seasonal_buffer_window=False, min_phi_i=0.5,
    )["status"] == "INVALID"

    # Ловушка S-3 (f): потери хранения buffer_decay_kwh честно вычитаются из delta_E_phys и e_net_available
    decay_zero = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1000.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=600.0, e_reinv_actual=200.0, e_maint_required_endog=200.0,
        buffer_draw_used=0.0, e_storage_charge=100.0,
        seasonal_buffer_window=True, buffer_start_kwh=0.0, buffer_end_kwh=0.0, buffer_decay_kwh=100.0,
        min_phi_i=1.0,
    )
    assert decay_zero["status"] == "PASS"
    assert abs(decay_zero["delta_E_phys"] - 0.0) < 1e-6
    assert abs(decay_zero["e_net_available"] - 800.0) < 1e-6

    # Ловушка S-3 (g): проедание бака не маскирует отрицательный баланс delta_E_phys, а противоречивый min_phi_i > eu/ec1 -> INVALID
    # e_gross=855, e_self=100, decay=5 -> e_net_eff=750, c1=600, maint=200 -> истинный баланс -50, покрыт баком (B: 100 -> 50, draw=45, decay=5)
    depl_def = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=855.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=600.0, e_reinv_actual=200.0, e_maint_required_endog=200.0,
        buffer_draw_used=45.0, e_storage_charge=0.0,
        seasonal_buffer_window=True, buffer_start_kwh=100.0, buffer_end_kwh=50.0, buffer_decay_kwh=5.0,
        min_phi_i=1.0,
    )
    assert depl_def["status"] == "DEFICIT" and abs(depl_def["delta_E_phys"] - (-50.0)) < 1e-6

    # Ловушка S-3 (g2): 2-й закон хранения — «мойка» буфера с decay=0 (charge=1e9, draw=1e9) -> INVALID;
    # и единый порог 1e-3 по c1d <= eu (c1d=50000 > eu=49990) и min_phi_i <= 1.0 (1.0+5e-10) -> INVALID!
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0,
        buffer_draw_used=1e9, e_storage_charge=1e9,
        seasonal_buffer_window=True, buffer_start_kwh=0.0, buffer_end_kwh=0.0, buffer_decay_kwh=0.0,
        min_phi_i=1.0,
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        100_000.0, 15_000.0, 0.0, 50_000.0, 49_990.0, 35_010.0, 10_000.0,
        seasonal_buffer_window=True, min_phi_i=0.99, e_c1_delivered=50_000.0,
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 500.0, 700.0, 200.0, 150.0,
        seasonal_buffer_window=True, min_phi_i=1.0, e_c1_delivered=500.005,
    )["status"] == "INVALID"
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 500.0, 700.0, 200.0, 150.0,
        seasonal_buffer_window=True, min_phi_i=1.0 + 5e-10, e_c1_delivered=500.0,
    )["status"] == "INVALID"

    contra_phi = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=1000.0, e_self_needs=100.0, e_losses=0.0,
        e_c1_required=600.0, e_useful_delivered=540.0, e_reinv_actual=360.0, e_maint_required_endog=150.0,
        buffer_draw_used=0.0, e_storage_charge=0.0,
        seasonal_buffer_window=True, buffer_start_kwh=0.0, buffer_end_kwh=0.0, buffer_decay_kwh=0.0,
        min_phi_i=1.0,
    )
    assert contra_phi["status"] == "INVALID"

    # Проверка чистого стационарного воспроизводства с догоняющим ремонтом (catchup_maint_to_init=True, growth_share=0%)
    steady = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, catchup_maint_to_init=True, growth_share_after_maint=0.0,
    )
    for bk in branches:
        b = steady[bk]
        assert abs(b["final_capacity_kwh_cycle"] - 100_000.0) < 0.2
        assert abs(b["r_e_maint"] - 1.0) < 1e-3
        s3_st = s3c.audit_energy_reproduction_v34(
            e_gross_inflow=b["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
            e_self_needs=b["net_energy_kwh_unrounded"] / 7.5,
            e_losses=0.0,
            e_c1_required=b["cum_c1_required"],
            e_useful_delivered=b["cum_c1_delivered"] + b["contour2_kwh_unrounded"],
            e_reinv_actual=b["reinv_kwh_unrounded"],
            e_maint_required_endog=b["e_maint_required_endog"],
            e_ext_leak=b["cum_external_outflow"],
            buffer_draw_used=b["buffer_drawn_kwh"],
            e_storage_charge=b["buffer_charged_kwh"],
            seasonal_buffer_window=True,
            buffer_start_kwh=b["buffer_start_kwh"],
            buffer_end_kwh=b["buffer_end_kwh"],
            buffer_decay_kwh=b["buffer_decay_loss_kwh"],
            min_phi_i=b["min_phi_i_unrounded"],
            e_c1_delivered=b["cum_c1_delivered"],
        )
        assert s3_st["status"] == b["status_3x50"]
        assert abs(s3_st["delta_E_phys"] - b["delta_e_phys"]) < 0.05
    assert steady["debt_model_ACT360"]["status_3x50"] == "DEFICIT"
    assert steady["debt_model_r0_same_schedule"]["status_3x50"] == "PASS"
    assert steady["qbit_r0_chronos13x28"]["status_3x50"] == "PASS"
    assert steady["qbit_r0_chronos13x28"]["cum_contour2_personal_kwh"] > qb["cum_contour2_personal_kwh"] + 25_000.0

    # Проверка, что догоняющий ремонт НЕ мешает росту при growth_share_after_maint=10%
    grow_cu = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, catchup_maint_to_init=True, growth_share_after_maint=0.10,
    )
    assert grow_cu["qbit_r0_chronos13x28"]["final_capacity_kwh_cycle"] > 103_500.0

    # Ловушка S-3 (h): подделка min_phi_i=1.0 на живой долговой ветке с реальным Контуром II (eu/c1=1.152 > 1.0)
    # ловится через e_c1_delivered (недопоставка 2 293.5 кВт*ч -> max_avg_phi=0.999716 < 1.0 -> INVALID)!
    st_debt = steady["debt_model_ACT360"]
    forged_debt = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=st_debt["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
        e_self_needs=st_debt["net_energy_kwh_unrounded"] / 7.5,
        e_losses=0.0,
        e_c1_required=st_debt["cum_c1_required"],
        e_useful_delivered=st_debt["cum_c1_delivered"] + st_debt["contour2_kwh_unrounded"],
        e_reinv_actual=st_debt["reinv_kwh_unrounded"],
        e_maint_required_endog=st_debt["e_maint_required_endog"],
        e_ext_leak=st_debt["cum_external_outflow"],
        buffer_draw_used=st_debt["buffer_drawn_kwh"],
        e_storage_charge=st_debt["buffer_charged_kwh"],
        seasonal_buffer_window=True,
        buffer_start_kwh=st_debt["buffer_start_kwh"],
        buffer_end_kwh=st_debt["buffer_end_kwh"],
        buffer_decay_kwh=st_debt["buffer_decay_loss_kwh"],
        min_phi_i=1.0,
        e_c1_delivered=st_debt["cum_c1_delivered"],
    )
    assert forged_debt["status"] == "INVALID"

    # Ловушка S-3 (h2): даже микро-недопоставка 5 кВт*ч из 8 088 000 + поддельный min_phi_i=1.0 -> INVALID,
    # а на честном прогоне долговой ветки (2 293.5 кВт*ч) фиксируется сама недопоставка без противоречивой фразы PASS!
    forged_5kwh = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=st_debt["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
        e_self_needs=st_debt["net_energy_kwh_unrounded"] / 7.5,
        e_losses=0.0,
        e_c1_required=st_debt["cum_c1_required"],
        e_useful_delivered=st_debt["cum_c1_delivered"] + st_debt["contour2_kwh_unrounded"],
        e_reinv_actual=st_debt["reinv_kwh_unrounded"],
        e_maint_required_endog=st_debt["e_maint_required_endog"],
        e_ext_leak=st_debt["cum_external_outflow"],
        buffer_draw_used=st_debt["buffer_drawn_kwh"],
        e_storage_charge=st_debt["buffer_charged_kwh"],
        seasonal_buffer_window=True,
        buffer_start_kwh=st_debt["buffer_start_kwh"],
        buffer_end_kwh=st_debt["buffer_end_kwh"],
        buffer_decay_kwh=st_debt["buffer_decay_loss_kwh"],
        min_phi_i=1.0,
        e_c1_delivered=st_debt["cum_c1_required"] - 5.0,
    )
    assert forged_5kwh["status"] == "INVALID"

    honest_debt = s3c.audit_energy_reproduction_v34(
        e_gross_inflow=st_debt["net_energy_kwh_unrounded"] / (1.0 - 1.0 / 8.5),
        e_self_needs=st_debt["net_energy_kwh_unrounded"] / 7.5,
        e_losses=0.0,
        e_c1_required=st_debt["cum_c1_required"],
        e_useful_delivered=st_debt["cum_c1_delivered"] + st_debt["contour2_kwh_unrounded"],
        e_reinv_actual=st_debt["reinv_kwh_unrounded"],
        e_maint_required_endog=st_debt["e_maint_required_endog"],
        e_ext_leak=st_debt["cum_external_outflow"],
        buffer_draw_used=st_debt["buffer_drawn_kwh"],
        e_storage_charge=st_debt["buffer_charged_kwh"],
        seasonal_buffer_window=True,
        buffer_start_kwh=st_debt["buffer_start_kwh"],
        buffer_end_kwh=st_debt["buffer_end_kwh"],
        buffer_decay_kwh=st_debt["buffer_decay_loss_kwh"],
        min_phi_i=st_debt["min_phi_i_unrounded"],
        e_c1_delivered=st_debt["cum_c1_delivered"],
    )
    assert honest_debt["status"] == "DEFICIT"
    assert any("накопленная недопоставка Контура I" in r for r in honest_debt["reasons"])
    assert all("обеспечены" not in r for r in honest_debt["reasons"])
    assert s3c.audit_energy_reproduction_v34(
        1000.0, 100.0, 0.0, 600.0, 700.0, 200.0, 150.0,
        seasonal_buffer_window=False, e_c1_delivered=600.0,
    )["status"] == "INVALID"

    # Проверка двойного зимнего шока winter_shock_year=(4, 7) в стационарном режиме и fail-closed валидации
    dbl = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=(4, 7),
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, catchup_maint_to_init=True, growth_share_after_maint=0.0,
    )
    assert dbl["winter_shock_years"] == [4, 7]
    assert dbl["qbit_r0_chronos13x28"]["status_3x50"] == "PASS"
    assert abs(dbl["qbit_r0_chronos13x28"]["cum_contour2_personal_kwh"] - 1_756_634.8) < 0.2
    assert dbl["debt_model_ACT360"]["status_3x50"] == "DEFICIT"
    assert dbl["debt_model_ACT360"]["deficit_cycles"] == 2
    assert abs(dbl["debt_model_ACT360"]["min_phi_I"] - 0.968) < 1e-3
    assert abs(dbl["debt_model_ACT360"]["cum_contour2_personal_kwh"] - 1_189_349.2) < 0.2
    for bad_sy in (True, "4", 0, 11, (4, True)):
        raised = False
        try:
            simulate_10y_sustainable_accumulation(years=10, winter_shock_year=bad_sy)
        except ValueError:
            raised = True
        assert raised, f"Expected ValueError for winter_shock_year={bad_sy!r}"
    for bad_kw in (
        {"years": True},
        {"physical_depreciation_annual": 0.0},
        {"physical_depreciation_annual": -0.05},
        {"buffer_cap_kwh": 25_000.0, "buffer_decay_per_cycle": 0.0},
        {"apply_std_a_all_branches": "yes"},
        {"physical_depreciation_annual": 1.0},
        {"debt_rate_annual": -0.02},
        {"eroi_lca_avg": 1.0},
        {"init_capacity_kwh_cycle": 0.0},
        {"init_capacity_kwh_cycle": True},
        {"reinvest_share_surplus": 2.0},
        {"reinvest_share_surplus": -0.5},
        {"std_a_efficiency_annual": 1.0},
        {"std_a_efficiency_annual": 1.5},
        {"std_a_efficiency_annual": -0.05},
        {"buffer_cap_kwh": True},
        {"local_retention_ratio": False},
    ):
        raised = False
        try:
            simulate_10y_sustainable_accumulation(**bad_kw)
        except ValueError:
            raised = True
        assert raised, f"Expected ValueError for {bad_kw!r}"

    # Тест удержания выплат участникам (local_retention_ratio = 0%): меняет локальный Контур II на -200k, не мощность
    leak0 = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, local_retention_ratio=0.0,
    )["qbit_r0_chronos13x28"]
    assert leak0["status_3x50"] == "PASS" and abs(leak0["cum_external_outflow"] - 200_000.0) < 1e-6
    assert abs(leak0["cum_vif_payout_local_kwh"] - 0.0) < 1e-6
    assert abs((qb["contour2_kwh_unrounded"] - leak0["contour2_kwh_unrounded"]) - 200_000.0) < 1e-6

    for bad_cmp in (
        {"principal": 0.0},
        {"principal": True},
        {"years": True},
        {"annual_rates": (-0.05,)},
        {"annual_rates": True},
        {"annual_rates": 0.08},
        {"annual_rates": (100.0,)},
    ):
        raised = False
        try:
            compare_compound_interest_10y(**bad_cmp)
        except ValueError:
            raised = True
        assert raised, f"Expected ValueError for compare_compound_interest_10y({bad_cmp!r})"

    # Проверка чистого стационарного режима при низком износе (dep=1%, growth_share=0%): мощность ровно 100 000 во всех ветках
    low_wear = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4, physical_depreciation_annual=0.01,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, catchup_maint_to_init=True, growth_share_after_maint=0.0,
    )
    assert abs(low_wear["debt_model_ACT360"]["final_capacity_kwh_cycle"] - 100_000.0) < 0.2
    assert abs(low_wear["qbit_r0_chronos13x28"]["final_capacity_kwh_cycle"] - 100_000.0) < 0.2

    # Симметричный контроль техпрогресса (-1.5%/год во всех ветках): долг 8% выходит в PASS, но проигрывает -164.9k и -565.5k
    sym = simulate_10y_sustainable_accumulation(
        years=10, debt_rate_annual=0.08, winter_shock_year=4,
        time_base="exact_28d", buffer_cap_kwh=25_000.0, buffer_decay_per_cycle=0.008,
        priority_maint_first=True, catchup_maint_to_init=True, growth_share_after_maint=0.0,
        apply_std_a_all_branches=True,
    )
    assert sym["debt_model_ACT360"]["status_3x50"] == "PASS"
    assert abs(sym["debt_model_ACT360"]["cum_contour2_personal_kwh"] - 1_819_155.0) < 0.2
    assert abs(sym["debt_model_r0_same_schedule"]["cum_contour2_personal_kwh"] - 1_984_044.3) < 0.2
    assert abs(sym["qbit_r0_stdA_efficiency"]["cum_contour2_personal_kwh"] - 2_384_666.7) < 0.2

    print("  [OPT-4 STEADY-STATE CATCH-UP 28d (TABLE 3.2) + UNIFIED S-3 / 3x50 — ALL 5 BRANCHES]")
    for bk in branches:
        b = steady[bk]
        print(
            f"    {bk:<28s} | cap={b['final_capacity_kwh_cycle']:8.1f} | R_E={b['r_e_maint']:.4f} "
            f"| min_phi={b['min_phi_I']:.3f} | C1_def={b['cum_c1_shortfall']:6.1f} "
            f"| C2={b['cum_contour2_personal_kwh']:10.1f} | dE={b['delta_e_phys']:10.1f} | 3x50=S3={b['status_3x50']}"
        )
    print("  [OPT-4 BUFFERED 28d NO-CATCHUP (APPENDIX 3.3.1) + UNIFIED S-3 / 3x50 — ALL 5 BRANCHES]")
    for bk in branches:
        b = fair[bk]
        print(
            f"    {bk:<28s} | cap={b['capacity_growth_pct']:+6.2f}% | R_E={b['r_e_maint']:.4f} "
            f"| min_phi={b['min_phi_I']:.3f} | C2={b['cum_contour2_personal_kwh']:10.1f} "
            f"| buf_end={b['buffer_end_kwh']:7.1f} (drawn={b['buffer_drawn_kwh']:7.1f}, loss={b['buffer_decay_loss_kwh']:7.1f}) "
            f"| vif_loc={b['cum_vif_payout_local_kwh']:8.1f} | 3x50=S3={b['status_3x50']}"
        )


def run_all() -> None:
    tests = [
        test_calendar_full_year_leap_and_cet_timezone,
        test_calendar_four_seasons_hemispheres,
        test_opt4_json_loader_and_1tick_storm_vs_3tick_cusum,
        test_opt4_seasonal_3param_ogas_and_cusum_2years,
        test_10y_interest_and_accumulation_multirate,
        test_opt4_buffered_3x50_and_local_retention,
    ]
    print("=" * 104)
    print("ЗАПУСК ТРЁХПРОХОДНОЙ ВЕРИФИКАЦИИ МОДУЛЯ OPT-4 (seasonal_calibrator_opt4.py)")
    print("=" * 104)
    for fn in tests:
        fn()
        print(f"  [PASS] {fn.__name__}")
    print("=" * 104)
    print(f"ИТОГ: {len(tests)}/{len(tests)} ТЕСТОВ ПРОЙДЕНЫ БЕЗ ОШИБОК.")
    print("=" * 104)


if __name__ == "__main__":
    run_all()
