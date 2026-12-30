"""
run_stage01_core.py
Проверка Этапа 01 (Ядро QBit v1.5 + канонические аксиомы + адаптер корзин Фишера).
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
    env = os.environ.copy(); env["PYTHONDONTWRITEBYTECODE"] = "1"
    h0 = sha256_file(CORE_FILE); assert h0 == EXPECTED_SHA256
    t0 = time.time()
    spec = importlib.util.spec_from_file_location("qbit_core", CORE_FILE)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.тест_запрета_r_в_t_в_кризисе()
    df, sim = mod.выполнить_прогон("stage01_100", n_шагов=100, тихо=True)
    import statements_core_v1 as st
    ok, errs = st.verify_core_statements({
        "sum_b1": float(sim.B1_семьи + sim.B1_общблаго + sim.B1_pls_касса + sim.B1_мост + float(sim.B1_узлы.sum())),
        "q_nom": float(df["Q_nom"].min()),
        "min_hh_b1": float(df["HH_B1"].min()),
        "r_to_t_crisis": float(sim.аудит["r_в_t_в_кризисе"]),
        "max_diag_zeff": float(abs(sim._last_Z_eff_shares.diagonal()).max()),
        "core_sha256": h0,
    })
    assert ok, errs
    print(f"  [PASS | {time.time()-t0:5.2f}s] {CORE_FILE} (100 steps + R->T + OPT-6/7/8 + canon)")
    for sc in ("statements_core_v1.py", "fisher_basket_adapter_v1.py"):
        t0 = time.time()
        r = subprocess.run([sys.executable, sc], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        print(f"  [PASS | {time.time()-t0:5.2f}s] {sc}")
    assert sha256_file(CORE_FILE) == h0
    print(f"STAGE 01 PASS | Core SHA-256 = {h0} [0 bytes changed]")


if __name__ == "__main__":
    main()
