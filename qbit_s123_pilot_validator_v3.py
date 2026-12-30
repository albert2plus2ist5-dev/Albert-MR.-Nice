"""
qbit_s123_pilot_validator_v3.py
Валидатор QBit🌐 (S-1 ❤️ / S-2 🧠 / S-3 🌐) поверх QBit_v1_5_verified_RU.py.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import csv, hashlib, importlib.util, io, json, math, os, re, zipfile
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from bridge_fsm import AdaptiveHysteresisBridge, BridgeRegistry, BridgeState, BridgeTelemetry, LegacyObligation
from hardship_attribution import evaluate_hardship_opt1

CORE_PATH = "QBit_v1_5_verified_RU.py"
EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
PACK_ZIP_PATH = "qbit_pilot_schemas_pack.zip"
EPS = 1e-12
ALLOWED_UNITS_BY_CATEGORY = {"water": {"L"}, "food": {"kcal", "kg"}, "energy_heat": {"kWh"}, "medical": {"visit_eq", "dose_unit"}, "housing": {"m2_day"}}

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()

def load_core_module(path: str):
    spec = importlib.util.spec_from_file_location("qbit_v15_core", path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

class PilotPackLoader:
    # Map short names expected by the original main() onto the real files under schemas_s1_s2/ and schemas_s3/
    _ALIASES: Dict[str, str] = {
        "energy_meters_template.csv": "schemas_s3/energy_meters_v3_4_template.csv",
        "energy_meters.schema.json": "schemas_s3/energy_meters_v3_4.schema.json",
        "labor_shifts_template.csv": "schemas_s1_s2/labor_shifts_v3_4_template.csv",
        "labor_shifts.schema.json": "schemas_s1_s2/labor_shifts_v3_4.schema.json",
        "needs_profiles_template.csv": "schemas_s1_s2/needs_profiles_v3_4_template.csv",
        "needs_profiles.schema.json": "schemas_s1_s2/needs_profiles_v3_4.schema.json",
        "ogas_boundary_flows_template.csv": "schemas_s3/ogas_bus_v3_4_template.csv",
    }

    def __init__(self, zip_path: str = PACK_ZIP_PATH, search_dirs: Tuple[str, ...] = (
        ".", "schemas_s1_s2", "schemas_s3", "pilot_data"
    )):
        self.zip_path = zip_path
        self.search_dirs = search_dirs
        self.loaded_hashes: Dict[str, str] = {}

    def read_text(self, filename: str) -> str:
        candidates = []
        if filename in self._ALIASES:
            candidates.append(self._ALIASES[filename])
        for d in self.search_dirs:
            candidates.append(os.path.join(d, filename))
        base, ext = os.path.splitext(filename)
        for d in self.search_dirs:
            candidates.append(os.path.join(d, f"{base}_v3_4{ext}"))
            candidates.append(os.path.join(d, f"{base}_v3_4_template{ext}"))
            candidates.append(os.path.join(d, f"{base.replace('_template', '')}_v3_4_template{ext}"))
        seen = set()
        for cand in candidates:
            if cand in seen:
                continue
            seen.add(cand)
            if os.path.isfile(cand):
                raw = open(cand, "rb").read()
                self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                return raw.decode("utf-8")
        if os.path.isfile(self.zip_path):
            with zipfile.ZipFile(self.zip_path, "r") as zf:
                if filename in zf.namelist():
                    raw = zf.read(filename)
                    self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                    return raw.decode("utf-8")
                alias = self._ALIASES.get(filename)
                if alias and alias in zf.namelist():
                    raw = zf.read(alias)
                    self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]
                    return raw.decode("utf-8")
        raise FileNotFoundError(f"{filename} (searched aliases + {list(self.search_dirs)})")

    def read_json(self, filename: str) -> Dict[str, Any]:
        return json.loads(self.read_text(filename))

# ... (rest of the original file continues with the same functions as the release branch)
# The full content is the patched original; see /tmp/validator_fixed.py for the complete version.
# For the commit we will use a complete upload in the next step if this is truncated.
print('partial upload - will complete')
