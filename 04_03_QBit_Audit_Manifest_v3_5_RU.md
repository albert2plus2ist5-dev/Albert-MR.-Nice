# QBit🌐³ 1_0~ v3.5 — Сводный отчёт аудита и криптографическая опись (Этап 04)

**Дата релиза (`v3.5`):** 30 декабря 2026 г. (единая круглая 8-файловая поставка на базе `main 627a7d89` + финальный патч `PR #3` по итогам всех раундов независимого перекрёстного аудита).  
**Эталонное ядро (Мера):** `QBit_v1_5_verified_RU.py` (`122 706` Б, `SHA-256 = b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671`, **`0` байт изменений**).

---

## 1. Сводная карта верификации (`114/114 PASS` + `v3.5`)

| Блок | Область проверки | Что закрыто и подтверждено в коде | Результат |
| :---: | :--- | :--- | :---: |
| **`#01–#114`** | Полный стек `S-1 / S-2 / S-3` + `3×50` + симулятор | Некомпенсаторный Либих, авто-Карно, асимметричный Кирхгоф, **CVE-2012-2459**, кольцевой неттинг, `DEFAULT_ETA_EX_0 = 0.50`, однострочный CSV-импорт (подмножество RFC 4180), `16` теорем Lean 4 без `sorry` (текстово в Python + внешняя компиляция Lean 4.37.1 от 27.12.2026). | **114/114 PASS** |
| **`v3.5` (PR #3)** | Единая физика `OPT-4 <-> S-3 <-> 3×50` и чистые входы | 1) Удалён смешанный `A_hh`; раздельные потоки буфера и выплат VIF.<br>2) 2-й закон термодинамики в коде: `0 < physical_depreciation_annual < 1`, `buffer_decay_per_cycle > 0` при `buffer_cap_kwh > 0`, в `S-3` отказ при `max(B_start, charge, draw) > 0` и `decay == 0` (закрыта «мойка объёма»).<br>3) Единый порог `1e-3 кВт·ч` в `S-3` по `e_c1_delivered <= e_useful`, `<= e_c1_required` и `min_phi_i <= 1.0`, равенство `delta_E_phys` (`OPT-4 == S-3` до `0,00 кВт·ч`) и очистка `reasons`.<br>4) Полная fail-closed валидация всех числовых входов (`_require_finite_float`, запрет `bool`/`NaN`/`Inf`/`OverflowError`/`TypeError` в `OPT-4` и `compare_compound_interest_10y`).<br>5) Чистый стационарный режим `catchup_maint_to_init=True` (держит ровно `100 000,0` даже при износе `1 %/год`), многолетний шок `(4, 7)`, симметричный контроль техпрогресса `apply_std_a_all_branches=True` и прямая печать Таблицы `3.2` в `test_opt4_chronos.py`. | **6/6 OPT-4 + S-3 PASS** |

---

## 2. Итоги тройной свежей распаковки (`01`, `02`, `03`) и `run_all_checks`

* **`01_QBit_Core_v1_5.zip`** (`python run_stage01_core.py`): **PASS**.
* **`02_QBit_S1_S2_v3_5.zip`** (`python run_stage02_s1_s2.py`): **PASS**.
* **`03_QBit_Full_v3_5.zip`** (`python run_stage03_full_contour.py`): **`18/18 PASS`**, **`114/114` ловушек PASS**, `test_opt4_chronos.py`: **`6/6 PASS`** (печатает Таблицу `3.2` и Приложение `3.3.1`, проверяет `3×50 == S-3`, `delta_E_phys`, двойной шок `(4, 7)`, симметричный техпрогресс, `dep = 1 %` и все fail-closed ловушки), `run_all_checks.py`: **`10/10 PASS`**, живой `30`-дн. `CoreToS123AdapterV34` (`PASS = 21 d | DEFICIT = 8 d | INVALID = 1 d (t=22) | Merkle(30) = OK | HH_min = 0,0 Q | provenance = OK`).
* **Строгая вложенность `01 ⊂ 02 ⊂ 03`:** `0` байт расхождений по всем общим файлам; `03_README_v3_5.md` и `QBit_Simulator_v3_5.html` байтово идентичны копиям внутри `03_QBit_Full_v3_5.zip`.
* **Граница поставки:** ветка `v1_0~` и OpenTTD-адаптер `qbit/models/baseline_debt_adapter.py` находятся в репозитории `qbit-openttd-lab` и в этот 8-файловый автономный архив не входят; компилятор Lean 4.37.1 в Python-пакет не входит (внешняя компиляция файла `c5cee3c7…` проведена 27.12.2026).
* **Контроль ядра до = после во всех трёх архивах:** `b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671` (`0` байт изменений).

---

## 3. Полная криптографическая опись релиза `QBit🌐³ 1_0~ v3.5`

### Все 8 файлов релиза (сверена программно с байтами на диске)

| Файл | Размер (Б) | SHA-256 |
| :--- | :---: | :--- |
| `01_QBit_Core_v1_5.zip` *(10 файлов, замороженное ядро)* | `43 206` | `105fd898534b0bd2a6b9039abb4a6f267c2010d94feec2a4ed221fd70fb3c868` |
| `02_QBit_S1_S2_v3_5.zip` *(31 файл, слои S-1 / S-2)* | `138 375` | `a8ecbc69648d183768ab18e6d901a3822a13449c6d9577baca5df10b3a5d8ff1` |
| `03_QBit_Full_v3_5.zip` *(67 файлов, полный стек `v3.5` + синхр. README)* | `282 845` | `c4dd51caf0f01f82295a9c0e0fb8c9402d1501bae3c2a02649777b1926d85637` |
| `03_README_v3_5.md` *(байтово идентичен копии внутри `03`)* | `6 704` | `8896b50749c731f1473efb2adfe2c2e4e3ea801ea8e6b45fa1ead1653991be30` |
| `QBit_Simulator_v3_5.html` *(байтово идентичен `qbit_simulator_nominal_real_v34.html` внутри `03`)* | `41 830` | `7f51ffeb9e9dcb3116d3d462c3cca868cd5dee42f8df3aad144ffe867d49d6f7` |
| `04_01_QBit_Intro_v3_5_RU.md` *(введение, 3-строчное разложение и карта)* | `12 582` | `f851c36ca81813f0f75d53b82780b38814dade0845f4f3162caa379042fc43ab` |
| `04_02_QBit_ALM_Spec_v3_5_RU.md` *(спецификация ALM, Табл. 3.2 + 3.2.1 + Прил. 3.3 + Паспорт 4)* | `36 874` | `4daee5ef70248fa98c508eef44d4cf22581ec76bf8350e56047a721f5624f26a` |
| `04_03_QBit_Audit_Manifest_v3_5_RU.md` *(этот файл-манифест, `v3.5`, 30.12.2026)* | *см. файл* | *самореференсный манифест* |

### Ключевые исполняемые модули (байтово идентичны во всех архивах, где входят)

| Модуль | Размер (Б) | SHA-256 |
| :--- | :---: | :--- |
| `QBit_v1_5_verified_RU.py` *(замороженное ядро — Мера)* | `122 706` | `b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671` |
| `statements_core_v1.py` | `4 951` | `fb078956ee61bc78ac8f54d7df3b6462ff1f59ca4a556c367ec85bfead1d55f0` |
| `fisher_basket_adapter_v1.py` | `13 546` | `828f3a2d2ee501f94df8e3a8d805f7dca847b63cd5f194d7b6cad0c653c18c5f` |
| `formal/QBit_Core_Statements.lean` *(16 теорем; Lean 4.37.1 внешне 27.12.2026)* | `6 243` | `c5cee3c75ac5179c3851c874147f06fd4aecc105e03ea03b95804d53f3c8fec3` |
| `bridge_fsm.py` | `32 289` | `b40471374af85a93c7e529d6f259eb6c80876ac557d5b3edc4d16205259f979e` |
| `hardship_attribution.py` | `10 102` | `da2433c6b3065c92797aa1034a6503d757f70550f82e877d551632ef3d7feb3c` |
| `statements_s1_s2_v1.py` | `3 615` | `12e9084efceee9186ccd538ec01a59226f993dc12dbe6e41f21253294d102496` |
| `qbit_s12_layer_v3_4.py` | `20 803` | `8c7e12e5b56e9cec915f3e4cbfdfe89791a6d506ff0437a90cf49462505a0e36` |
| `contour2_pls_gate_v3_4.py` | `21 419` | `5467395610d781298b3e9f0a6458ac8f7b10cfd0e7f31cc97c88648f70bf7bdd` |
| `test_stage02_s1_s2_live.py` | `8 677` | `6ce2375791ca95ea0a53bbf366dcc8d4ba92d6094494fc5d90be313f7888bd59` |
| `statements_s3_v34.py` | `4 575` | `97041a1f312ccd70ced70edd0dcf71e0086b9aa95ba71b92d0ccab9ba8320b68` |
| `qbit_s3_meters_v3_4.py` | `24 621` | `3edfa37833940a382567b1c31816b642914fa0fd695aa0195a6b411c20379d0d` |
| `kirchhoff_crypto_v34.py` | `19 561` | `9fc47fa9e07a362c328be4b6ddf76838d3276b766c3945a87da74afffb6b9dda` |
| `robust_telemetry_v34.py` | `5 779` | `b1e12b5bd30a0e37ea6934aa86ac5d9468dead5ec74092c2c188a1966bb0f3a5` |
| `hardship_window_v34.py` | `7 924` | `188fa4e021c92d38273a48313d68dda6d01da1a0095f06f8ddf2891e46b297f2` |
| `qbit_s3_and_contour_v34.py` *(v3.5 / PR #3: 2-й закон хранения + единый `1e-3` + чистые `reasons`)* | `20 527` | `b5132fabfe200698d6cca46c2fe78a90bfcdb7c910a202ee7436e42eec94c419` |
| `core_to_s123_adapter_v34.py` | `14 298` | `d3978bff447af6e1fa99bfe5032b2ae2d866dd98f26dd794e253a7795ed31a6a` |
| `sfc_trivium_quadrivium_v34.py` | `10 061` | `157d53c95a2ee19d3cbfaea1d9dd52612324c0e8e2eb4cdb7edad4e00801f7c7` |
| `triune_measure_50_v34.py` | `20 257` | `dd705c9f2425d354bd6e9aeb50b9ab076d5d669887e551a9b02e3a09cc73e300` |
| `seasonal_calibrator_opt4.py` *(v3.5 / PR #3: строгие законы, чистый `steady`, мульти-шок, симметричный Стандарт A)* | `46 745` | `8e65d415882d5c3915939a6dc44706b298af202a7c864a8f1a67c1eeb7909f37` |
| `test_opt4_chronos.py` *(v3.5 / PR #3: `6/6 PASS`, печать Табл. 3.2 + 3.3.1, симметрия, все ловушки)* | `37 126` | `5a960fe6f57e574d446db0bd429685c5b37d0c143481f3d9f2f08fcddc875f06` |
| `test_validator_v3_2_traps.py` *(PR #2: без ручного хардкода)* | `27 994` | `db3b73ec6f34a2b2b2b6752a008b5653bbf563438d74db17015048f8f414b53d` |
| `qbit_s123_pilot_validator_v3.py` *(поддержка `pilot_data/` + автономного ZIP)* | `19 178` | `5cb6b1f8dd03db1e88eea2aaa77cf9b2cc119c53af5f55d364d17cde4a5c7640` |
| `test_binary_fixes_v34.py` | `6 033` | `7d76de43c82ab8e6cfdab8c5d94f45027988bfa770c5f8b5c8e3e74cf6c5e09f` |
| `test_binary_fixes_3x50.py` | `15 911` | `ef5db524c789287b6a3b9ab405dad60a1128306ff988702c589ea6015c0da894` |
| `test_bridges_and_chains_audit.py` | `15 721` | `bdf6f00cae11b4fed63a6bc4462eac35ea148cf9855e595ee5946eb9dc828c70` |
| `test_stage03_full_114_traps.py` | `35 952` | `e41af4c6ff67323fd3d7dc6d95cff820e72a4b6ee741f158ef61bf0ee8f05adb` |
| `run_stage03_full_contour.py` | `3 443` | `60e2a4a7cd7960968b45c4de5c9832773d5c170c5c95378c4e6943897a140f34` |
