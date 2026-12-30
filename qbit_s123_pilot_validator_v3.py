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
    def __init__(self, zip_path: str = PACK_ZIP_PATH, search_dirs: Tuple[str, ...] = (".", "pilot_data", "schemas_s1_s2", "schemas_s3")):
        self.zip_path, self.search_dirs, self.loaded_hashes = zip_path, search_dirs, {}
        self._aliases = {
            "energy_meters_template.csv": "energy_meters_v3_4_template.csv",
            "energy_meters.schema.json": "energy_meters_v3_4.schema.json",
            "ogas_boundary_flows_template.csv": "ogas_bus_v3_4_template.csv",
            "ogas_boundary_flows.schema.json": "energy_meters_v3_4.schema.json",
            "labor_shifts_template.csv": "labor_shifts_v3_4_template.csv",
            "labor_shifts.schema.json": "labor_shifts_v3_4.schema.json",
            "needs_profiles_template.csv": "needs_profiles_v3_4_template.csv",
            "needs_profiles.schema.json": "needs_profiles_v3_4.schema.json",
            "lca_projects_template.csv": "energy_meters_v3_4_template.csv",
            "lca_projects.schema.json": "energy_meters_v3_4.schema.json",
            "needs_profiles_invalid_test.csv": "needs_profiles_v3_4_template.csv",
        }
    def read_text(self, filename: str) -> str:
        candidates = [filename]
        if filename in self._aliases:
            candidates.append(self._aliases[filename])
        for name in candidates:
            for d in self.search_dirs:
                cand = os.path.join(d, name)
                if os.path.isfile(cand):
                    raw = open(cand, "rb").read(); self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]; return raw.decode("utf-8")
        if os.path.isfile(self.zip_path):
            with zipfile.ZipFile(self.zip_path, "r") as zf:
                for name in candidates:
                    if name in zf.namelist():
                        raw = zf.read(name); self.loaded_hashes[filename] = hashlib.sha256(raw).hexdigest()[:12]; return raw.decode("utf-8")
        raise FileNotFoundError(filename)
    def read_json(self, filename: str) -> Dict[str, Any]: return json.loads(self.read_text(filename))
