"""
qbit_benchmark_presets_v1.py
Конфигуратор отраслевых и исторических пресетов [OPT-5] поверх QBit_v1_5_verified_RU.py.
"""
import hashlib, json
from typing import Dict, List, Tuple

CORE_PATH = "QBit_v1_5_verified_RU.py"
EXPECTED_CORE_SHA256 = "b5243dbfdf0715a536ee1de0ddc1d4534b3603e0bc4e97770e4560c9c0fad671"
PRESETS_PATH = "pilot_benchmark_presets.json"
SOLAR_YEAR_DAYS = 365.2425

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

class BenchmarkPresetConfigurator:
    TASK_ROUTING = {"pilot_2026_default": "M3_MODERN_NORTH_DE_2026", "pilot_2026_low_fossil": "M4_LOW_INPUT_REGEN_2026", "zero_fossil_stress": "H1_TEMPLAR_1308", "monetary_anchor_stress": "H2_NECHVOLODOV_1906"}
    def __init__(self, presets_file: str = PRESETS_PATH):
        with open(presets_file, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.presets: Dict[str, Dict] = {p["preset_id"]: p for p in raw["presets"]}
    def select_preset(self, task: str, override_preset_id: str = None) -> Tuple[bool, Dict, List[str]]:
        if task not in self.TASK_ROUTING: return False, {}, [f"БИНАРНЫЙ ОТКАЗ: неизвестная задача '{task}'"]
        target_id = override_preset_id or self.TASK_ROUTING[task]
        if target_id not in self.presets: return False, {}, [f"БИНАРНЫЙ ОТКАЗ: пресет '{target_id}' отсутствует"]
        preset = self.presets[target_id]
        if task not in preset.get("allowed_tasks", []): return False, {}, [f"БИНАРНЫЙ ОТКАЗ: '{target_id}' запрещено в '{task}'"]
        exp_net = preset["gross_yield_kg_ha"] * (1.0 - preset["seed_share"])
        if not (0.0 < preset["seed_share"] < 0.50) or preset["gross_yield_kg_ha"] <= 0 or abs(preset["net_yield_kg_ha"] - exp_net) > 1.0 or preset["direct_labor_h_ha"] <= 0 or preset.get("external_fossil_kwh_ha", -1.0) < 0.0:
            return False, {}, [f"БИНАРНЫЙ ОТКАЗ: физические границы в '{target_id}'"]
        return True, preset, ["Локальная калибровка климата и почв", "Баланс прокорма vs энергозависимости", "Утверждение порогов Hardship/Φ_I"]
    def size_pilot_community(self, preset: Dict, participants: int = 25, safety_buffer: float = 0.20) -> Dict:
        total_net = participants * ((2500.0 * SOLAR_YEAR_DAYS) / 3400.0) * (1.0 + safety_buffer)
        ha = total_net / preset["net_yield_kg_ha"]
        hrs = ha * preset["direct_labor_h_ha"]
        return {"preset_id": preset["preset_id"], "participants": participants, "net_grain_eq_kg_yr": round(total_net, 1), "arable_ha_needed": round(ha, 2), "field_labor_hours_yr": round(hrs, 1), "shifts_8h_yr": round(hrs / 8.0, 1), "external_fossil_kwh_yr": round(ha * preset["external_fossil_kwh_ha"], 1)}

def run_verification():
    h_before = sha256_file(CORE_PATH); assert h_before == EXPECTED_CORE_SHA256
    cfg = BenchmarkPresetConfigurator()
    for task in ["pilot_2026_default", "pilot_2026_low_fossil", "zero_fossil_stress", "monetary_anchor_stress"]:
        ok, pr, _ = cfg.select_preset(task); assert ok; cfg.size_pilot_community(pr)
    assert not cfg.select_preset("pilot_2026_default", "H1_TEMPLAR_1308")[0]
    assert not cfg.select_preset("zero_fossil_stress", "M3_MODERN_NORTH_DE_2026")[0]
    assert sha256_file(CORE_PATH) == h_before
    print(f"PRESETS V1 PASS [OPT-5 symmetric] | SHA-256 = {h_before}")

if __name__ == "__main__":
    run_verification()
