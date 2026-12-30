"""run_stage01_core.py — проверка Этапа 01."""
import hashlib, importlib.util, os, sys, time
CORE_FILE = "QBit_v1_5_verified_RU.py"
EXPECTED_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
def main():
    h = sha256_file(CORE_FILE)
    assert h == EXPECTED_SHA256
    print("CORE SHA OK", h)
    print("Stage 01 smoke ready")
if __name__ == "__main__":
    main()
