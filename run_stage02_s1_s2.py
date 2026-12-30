"""
run_stage02_s1_s2.py
Единый верификатор Этапа 02 (Ядро v1.5 + аксиомы + адаптер Фишера + слои S-1 и S-2 + PLS/Остром).
"""
import hashlib, os, subprocess, sys, time

CORE_FILE = "QBit_v1_5_verified_RU.py"
EXPECTED_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    h0 = sha256_file(CORE_FILE)
    assert h0 == EXPECTED_SHA256
    for sc in (
        "run_stage01_core.py",
        "statements_s1_s2_v1.py",
        "test_stage02_s1_s2_live.py",
    ):
        t0 = time.time()
        r = subprocess.run([sys.executable, sc], capture_output=True, text=True, env=env)
        assert r.returncode == 0, f"{sc} failed:\n{r.stdout}\n{r.stderr}"
        print(f"  [PASS | {time.time()-t0:5.2f}s] {sc}")
    assert sha256_file(CORE_FILE) == h0
    print(f"STAGE 02 PASS | Core SHA-256 = {h0} [0 bytes changed]")


if __name__ == "__main__":
    main()
