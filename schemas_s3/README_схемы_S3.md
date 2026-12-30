# Схемы и эталонные шаблоны слоя S-3 (v3.4 hardened, без смайликов)

1. `energy_meters_v3_4.schema.json` + `energy_meters_v3_4_template.csv` — разделение `meter_role` (`primary_generation` / `secondary_conversion`), авто-Карно для `heat` ($T > T_0$) и `cooling` ($T < T_0$), `input_exergy_kwh` с проверкой 2-го закона (`output_ex <= input_ex`), обязательный метео-оракул `T0`, обязательная полнота узлов паспорта.
2. `node_carrier_passport_v3_4.json` — реестр допустимых типов носителей по узлам.
3. `ogas_bus_v3_4_template.csv` — шаблон шинного баланса Кирхгофа (асимметричный замок 1-го закона `<= 0,5 %` избытка, 2-й закон `min_loss >= 0,5 %`, приборный допуск `2 % / 5 %`).
