# QBit 1_0~ v3.5 — Unified verified stack

**Неизменяемое ядро (Мера):** `QBit_v1_5_verified_RU.py`  
SHA-256 = `b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671` (0 байт изменений)

## Архитектура
```
Ядро v1.5 → S-1/S-2 → S-3 → OPT-4 → Прибор 3×50
```

## Документация
- 03_README_v3_5.md
- docs/04_01_QBit_Intro_v3_5_RU.md
- docs/04_02_QBit_ALM_Spec_v3_5_RU.md
- docs/04_03_QBit_Audit_Manifest_v3_5_RU.md
- Симулятор: qbit_simulator_nominal_real_v34.html

## Запуск
```bash
pip install -r requirements.txt
export PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg
python run_stage01_core.py
python run_stage02_s1_s2.py
python run_stage03_full_contour.py   # 18/18 + 114/114
python run_all_checks.py             # 10/10
python test_opt4_chronos.py          # 6/6
```

Верификация (локально): все suite PASS, SHA ядра до и после совпадает.
