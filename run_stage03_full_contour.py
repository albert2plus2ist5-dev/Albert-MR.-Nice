"""
run_stage03_full_contour.py
Единый верификатор полного замкнутого контура QBit v3.4 Unified:
  18/18 сквозных проверок (включая Stage 01, Stage 02, 114/114 адверсариальных ловушек,
  цепи и мосты #71–#80, E2E CoreToS123Adapter и 0 смайликов в v3.4)
  при 0 байт изменений эталонного ядра QBit_v1_5_verified_RU.py.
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
    env["PYTHONIOENCODING"] = "utf-8"
    h0 = sha256_file(CORE_FILE)
    assert h0 == EXPECTED_SHA256, f"SHA mismatch BEFORE: {h0}"
    print("=" * 102)
    print(f"QBit v3.4 UNIFIED — CORE SHA-256 ДО : {h0} [OK]")
    print("=" * 102)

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
        "statements_core_v1.py",
        "fisher_basket_adapter_v1.py",
        "statements_s1_s2_v1.py",
        "statements_s3_v34.py",
        "test_stage02_s1_s2_live.py",
        "qbit_vif_gage_adaptive_v2.py",
        "qbit_benchmark_presets_v1.py",
        "qbit_s123_routing_optimizer_v1.py",
        "test_opt1_opt2.py",
        "test_opt4_chronos.py",
        "test_unified_contour_v123.py",
        "test_bridges_and_chains_audit.py",
        "sfc_trivium_quadrivium_v34.py",
        "triune_measure_50_v34.py",
        "test_binary_fixes_v34.py",
        "test_binary_fixes_3x50.py",
        "test_stage03_full_114_traps.py",
    ]
    for sc in scripts:
        t0 = time.time()
        r = subprocess.run(
            [sys.executable, sc],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=140,
        )
        stdout = r.stdout or ""
        stderr = r.stderr or ""
        if r.returncode != 0:
            print(f"  [FAIL] {sc}\n{stdout[-1500:]}\n{stderr[-1500:]}")
            sys.exit(r.returncode)
        print(f"  [PASS | {time.time()-t0:5.2f}s] {sc}")
        for ln in stdout.splitlines():
            if "[REAL E2E 30d ADAPTER]" in ln:
                print("   ", ln.strip())

    h1 = sha256_file(CORE_FILE)
    assert h1 == h0 == EXPECTED_SHA256
    print("=" * 102)
    print(f"QBit v3.4 UNIFIED — CORE SHA-256 ПОСЛЕ: {h1} [0 БАЙТ ИЗМЕНЕНИЙ]")
    print(f"ИТОГ: ВСЕ {len(scripts)+1}/{len(scripts)+1} ПРОВЕРОК (ВКЛЮЧАЯ 114/114 ЛОВУШЕК + E2E АДАПТЕР) PASS.")
    print("=" * 102)


if __name__ == "__main__":
    main()
