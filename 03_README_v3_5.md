# 03 — Полный замкнутый контур QBit🌐³ 1_0~ v3.5 (Слой S-3, Прибор `3×50`, Веб-симулятор, 18/18 проверок, 114/114 ловушек)

**Дата релиза (`v3.5`):** 30 декабря 2026 г. (на базе `main` коммита `627a7d89` + финальный патч `PR #3` по итогам всех раундов независимого аудита; `0` байт изменений эталонного ядра `v1.5`, `0` смайликов в боевых модулях и Lean).  
**Неизменяемое эталонное ядро (Мера):** `QBit_v1_5_verified_RU.py` (`122 706` Б, `SHA-256 = b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671`, **`0` байт изменений**).

---

## 1. Состав проверок (`114/114` ловушек) и архитектура `v3.5`

* **`#01–#114`:** полный стек слоёв `S-1 / S-2 / S-3`, цепи и мосты `#71–#80`, синхронный аудит `#81–#88`, аудит + SFC + **CVE-2012-2459** `#89–#96`, усиленный Прибор `3×50` и fail-closed веб-симулятор `#97–#114` (однострочное подмножество CSV RFC 4180, единая база `DEFAULT_ETA_EX_0 = 0.50`, `16` теорем Lean 4 без `sorry`: текстово в Python-стеке + внешняя компиляция в **Lean 4.37.1** от 27.12.2026).
* **Единый физический учёт `OPT-4 <-> S-3 <-> 3×50` (`v3.5`):**
  * **Чистые потоки без двойного счёта:** `seasonal_calibrator_opt4.py` раздельно выводит баланс сезонного буфера (`buffer_start_kwh`, `buffer_charged_kwh`, `buffer_drawn_kwh`, `buffer_decay_loss_kwh`, `buffer_end_kwh` со строгим тождеством `charged - drawn - decay == end`) и распределённый поток локальных выплат участникам (`cum_vif_payout_local_kwh`).
  * **Единый fail-closed сезонный буфер в `OPT-4` и `S-3` (`qbit_s3_and_contour_v34.py`):** в `audit_energy_reproduction_v34(seasonal_buffer_window=True)` проверяются 2-й закон хранения (при ненулевом запасе или обороте буфера `buffer_decay_kwh > 0`, исключена «мойка объёма»), сохранение запаса, 1-й закон окна, обязательный `min_phi_i <= 1.0`, строгий порог `1e-3 кВт·ч` по недопоставке Контура I (`e_c1_delivered <= e_useful`, `<= e_c1_required`) и очистка противоречивой фразы `PASS` при понижении до `DEFICIT`; потери хранения `buffer_decay_kwh` честно включаются в `e_losses`, а `delta_E_phys` совпадает с `OPT-4` до `0,00 кВт·ч`. Однотактовый режим по умолчанию (`seasonal_buffer_window=False`) сохранён на 100 % без изменений (`114/114` ловушек).
  * **Строгие физические входы, догоняющий ремонт и симметричный контроль в `OPT-4`:** `0 < physical_depreciation_annual < 1`, `buffer_decay_per_cycle > 0` при `buffer_cap_kwh > 0`, запрет `bool`/`NaN`/`Inf`/`OverflowError` во всех входах `simulate_10y_sustainable_accumulation()` и `compare_compound_interest_10y()`, чистый стационарный режим `catchup_maint_to_init=True` (включая низкий износ `dep = 1 %`), многолетние шоки `winter_shock_year=(4, 7)` и симметричный контроль техпрогресса `apply_std_a_all_branches=True`.
  * **Сквозная проверка `test_opt4_chronos.py` (`6/6 PASS`):** печатает на экран главную Таблицу `3.2` и Приложение `3.3.1`, сверяет `3×50 == S-3` и `delta_E_phys` во всех режимах, проверяет двойной шок `(4, 7)`, симметричный техпрогресс и все fail-closed ловушки.

---

## 2. Ключевые исполняемые модули внутри `03_QBit_Full_v3_5.zip`

| Файл | Размер (Б) | SHA-256 (префикс) |
| :--- | :---: | :--- |
| `QBit_v1_5_verified_RU.py` *(замороженное ядро — Мера)* | `122 706` | `b5243dbfdf0715a5...` |
| `statements_core_v1.py` / `statements_s1_s2_v1.py` / `statements_s3_v34.py` | `4 951` / `3 615` / `4 575` | `fb078956ee61bc78...` / `12e9084efceee918...` / `97041a1f312ccd70...` |
| `formal/QBit_Core_Statements.lean` *(16 теорем, 13 разделов, без `sorry`)* | `6 243` | `c5cee3c75ac5179c...` |
| `fisher_basket_adapter_v1.py` | `13 546` | `828f3a2d2ee501f9...` |
| `bridge_fsm.py` | `32 289` | `b40471374af85a93...` |
| `hardship_attribution.py` + `hardship_window_v34.py` | `10 102` / `7 924` | `da2433c6b3065c92...` / `188fa4e021c92d38...` |
| `qbit_s12_layer_v3_4.py` + `contour2_pls_gate_v3_4.py` | `20 803` / `21 419` | `8c7e12e5b56e9cec...` / `5467395610d78129...` |
| `qbit_s3_meters_v3_4.py` + `kirchhoff_crypto_v34.py` | `24 621` / `19 561` | `3edfa37833940a38...` / `9fc47fa9e07a362c...` |
| `robust_telemetry_v34.py` + `qbit_s3_and_contour_v34.py` *(v3.5: 2-й закон хранения + единый `1e-3`)* | `5 779` / `20 527` | `b1e12b5bd30a0e37...` / `b5132fabfe200698...` |
| `core_to_s123_adapter_v34.py` | `14 298` | `d3978bff447af6e1...` |
| `sfc_trivium_quadrivium_v34.py` | `10 061` | `157d53c95a2ee19d...` |
| `triune_measure_50_v34.py` *(единая база `eta_ex_0 = 0.50`)* | `20 257` | `dd705c9f2425d354...` |
| `seasonal_calibrator_opt4.py` *(v3.5: строгие законы, чистый `steady`, мульти-шок, симметричный Стандарт A)* | `46 745` | `8e65d415882d5c39...` |
| `test_opt4_chronos.py` *(`6/6 PASS`, печать Табл. 3.2 + 3.3.1, симметрия, все ловушки)* + `test_validator_v3_2_traps.py` | `37 126` / `27 994` | `5a960fe6f57e574d...` / `db3b73ec6f34a2b2...` |
| `qbit_simulator_nominal_real_v34.html` *(внешняя копия `QBit_Simulator_v3_5.html` байтово идентична)* | `41 830` | `7f51ffeb9e9dcb31...` |
| `test_binary_fixes_v34.py` + `test_binary_fixes_3x50.py` + `test_bridges_and_chains_audit.py` | `6 033` / `15 911` / `15 721` | `7d76de43c82ab8e6...` / `ef5db524c789287b...` / `bdf6f00cae11b4fe...` |
| `test_stage03_full_114_traps.py` + `run_stage03_full_contour.py` *(`18/18 PASS`)* | `35 952` / `3 443` | `e41af4c6ff67323f...` / `60e2a4a7cd796096...` |
