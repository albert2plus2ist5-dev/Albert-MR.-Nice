# QBit Core — Единый верифицированный стек (QBit 1_0~ v3.5)

* Неизменяемое эталонное ядро (Мера): `QBit_v1_5_verified_RU.py` (`122 706` Б, `SHA-256 = b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671`).
* Все 18/18 сквозных проверок, 10/10 регрессии и 114/114 адверсариальных ловушек: `pip install -r requirements.txt && sha256sum -c core_sha256.lock && python run_stage03_full_contour.py && python run_all_checks.py`.
* Автономный fail-closed веб-симулятор «Номинальное <-> Реальное» (RFC-4180 CSV): откройте `qbit_simulator_nominal_real_v34.html` в любом браузере (дубликат `QBit_Simulator_v3_5.html` удалён — файлы были байтово идентичны).

### Windows UTF-8 hotfix (post-manifest)
После коммита `5d17edf` файл `run_stage03_full_contour.py` имеет новый SHA-256 `c67f61fcbac71f01bd8943e8c207d6b9cbf3228aa1a9eadca10ce46a83130a8c` (3766 Б).
Это единственный Windows-only UTF-8 хотфикс поверх канонического манифеста `docs/04_03_QBit_Audit_Manifest_v3_5_RU.md`.
Все боевые модули и ядро `b5243dbf...fad671` байтово идентичны релизу v3.5.

### Hygiene
- Документы `04_01..04_03` оставлены только в `docs/` (корневые дубликаты удалены).
- Одноразовый `populate-qbit.ps1` удалён из корня.
