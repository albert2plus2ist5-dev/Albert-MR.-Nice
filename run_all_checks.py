"""
run_all_checks.py
Единый верификатор QBit Core (v1.5 Std A + OPT-6/7/8) + внешние модули + v3.2 + v3.3 (10/10 проверок).
"""
import hashlib, importlib.util, os, subprocess, sys, time

CORE_FILE = "QBit_v1_5_verified_RU.py"
EXPECTED_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    full_mode = "--full" in sys.argv
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("MPLBACKEND", "Agg")
    h_before = sha256_file(CORE_FILE)
    assert h_before == EXPECTED_SHA256, f"SHA mismatch: {h_before}"
    print("=" * 96)
    print(f"QBit CORE SHA-256 ДО ЗАПУСКА : {h_before} [OK]")
    print("=" * 96)

    t0 = time.time()
    if full_mode:
        assert subprocess.run([sys.executable, CORE_FILE], env=env).returncode == 0
        print(f"  [PASS | {time.time()-t0:5.2f}s] {CORE_FILE} (--full)")
    else:
        spec = importlib.util.spec_from_file_location("qbit_core", CORE_FILE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.тест_запрета_r_в_t_в_кризисе()
        df, _ = mod.выполнить_прогон("smoke_30", n_шагов=30, тихо=True)
        assert abs(df["Q_nom"].min() - 1.0) < 1e-12
        print(f"  [PASS | {time.time()-t0:5.2f}s] {CORE_FILE} (smoke: R->T + OPT-6/7/8 + 30 steps)")

    scripts = [
        "qbit_vif_gage_adaptive_v2.py",
        "qbit_benchmark_presets_v1.py",
        "qbit_s123_pilot_validator_v3.py",
        "qbit_s123_routing_optimizer_v1.py",
        "test_opt1_opt2.py",
        "test_opt4_chronos.py",
        "test_unified_contour_v123.py",
        "test_validator_v3_2_traps.py",
        "test_validator_v3_3_traps.py",
    ]
    for sc in scripts:
        t0 = time.time()
        r = subprocess.run([sys.executable, sc], capture_output=True, text=True, env=env)
        if r.returncode != 0:
            print(f"  [FAIL] {sc}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
            sys.exit(r.returncode)
        print(f"  [PASS | {time.time()-t0:5.2f}s] {sc}")

    h_after = sha256_file(CORE_FILE)
    assert h_after == h_before == EXPECTED_SHA256
    print("=" * 96)
    print(f"QBit CORE SHA-256 ПОСЛЕ      : {h_after} [0 БАЙТ ИЗМЕНЕНИЙ]")
    print("ИТОГ: ВСЕ 10/10 ПРОВЕРОК (ВКЛЮЧАЯ 40 ЛОВУШЕК v3.2 + v3.3) ПРОЙДЕНЫ БЕЗ ОШИБОК.")
    print("=" * 96)


if __name__ == "__main__":
    main()
