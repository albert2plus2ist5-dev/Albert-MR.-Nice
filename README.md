# QBit Core — Единый верифицированный стек (Ядро v1.5 + оболочка v3.4 Unified + Прибор 3x50)

* Неизменяемое эталонное ядро (Мера): `QBit_v1_5_verified_RU.py` (`122 706` Б, `SHA-256 = b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671`).
* Все 18/18 сквозных проверок, 10/10 регрессии и 114/114 адверсариальных ловушек: `pip install -r requirements.txt && sha256sum -c core_sha256.lock && python run_stage03_full_contour.py && python run_all_checks.py`.
* Автономный fail-closed веб-симулятор «Номинальное <-> Реальное» (RFC-4180 CSV): откройте `qbit_simulator_nominal_real_v34.html` в любом браузере.
