"""
kirchhoff_crypto_v34.py
Двухуровневая защита физического слоя S-3 (v3.4 hardened, без смайликов):
  - Шинный Кирхгоф: пустая шина -> INCOMPLETE, асимметричный 1-й закон (>0.5% вакуума -> INVALID),
    2-й закон линии (loss < 0.5% -> INVALID), приборные пороги 2% / 5%.
  - Нативный HMAC-SHA256 / SHA3-256 + MeterReplayGuard + MerkleLogV34 + XmssState (RFC 10033)
    + интерфейс SignatureBackend (SLH-DSA / XMSS; бан RSA/DSA/ECDSA/Ed25519).
"""

from dataclasses import dataclass
import hashlib
import hmac
import json
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Set, Tuple

from qbit_s123_pilot_validator_v3_2 import EPS, LayerStatus, _strict_float

ALLOWED_HASH_IDS: Tuple[str, ...] = ("sha256", "sha3_256")
FORBIDDEN_BRIDGE_ALGOS: Tuple[str, ...] = ("ecdsa", "ed25519", "rsa", "dsa", "p256", "secp256k1")
ALLOWED_BRIDGE_ALGOS: Tuple[str, ...] = ("SLH-DSA-SHA2-128s", "SLH-DSA-SHAKE-128s", "XMSS-SHA2_10_256")


def _get_hash_fn(hash_id: str):
    if hash_id == "sha256":
        return hashlib.sha256
    if hash_id == "sha3_256":
        return hashlib.sha3_256
    raise ValueError(f"Неподдерживаемый hash_id='{hash_id}'")


def audit_bus_kirchhoff_v34(
    bus_id: str,
    bus_outputs_kwh: Sequence[float],
    node_inputs_kwh: Sequence[float],
    reported_loss_kwh: float = 0.0,
    min_passport_loss_rate: float = 0.005,
    max_passport_loss_rate: float = 0.07,
    vacuum_tol: float = 0.005,
    pass_tol: float = 0.02,
    invalid_tol: float = 0.05,
) -> Dict[str, Any]:
    if not isinstance(bus_id, str) or not bus_id.strip():
        return {"status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "rel_err": float("nan"), "reason": "пустой bus_id"}

    if len(bus_outputs_kwh) == 0 or len(node_inputs_kwh) == 0:
        return {"bus_id": bus_id, "status": LayerStatus.INCOMPLETE.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": False, "first_law_violation": False, "calibration_warning": False, "sum_bus_out": 0.0, "sum_node_in": 0.0, "reported_loss": 0.0, "residual_kwh": 0.0, "rel_err": float("nan"), "reason": "пустые списки показаний шины (INCOMPLETE)"}

    outs, ins = [], []
    for x in bus_outputs_kwh:
        ok, fx = _strict_float(x)
        if (not ok) or fx < 0.0:
            return {"status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "rel_err": float("nan"), "reason": "некорректный/булев/отрицательный bus_output"}
        outs.append(fx)
    for x in node_inputs_kwh:
        ok, fx = _strict_float(x)
        if (not ok) or fx < 0.0:
            return {"status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "rel_err": float("nan"), "reason": "некорректный/булев/отрицательный node_input"}
        ins.append(fx)

    ok_l, loss = _strict_float(reported_loss_kwh)
    ok_mn, min_lr = _strict_float(min_passport_loss_rate)
    ok_mx, max_lr = _strict_float(max_passport_loss_rate)
    ok_vt, v_tol = _strict_float(vacuum_tol)
    ok_pt, p_tol = _strict_float(pass_tol)
    ok_it, i_tol = _strict_float(invalid_tol)
    if (
        not all((ok_l, ok_mn, ok_mx, ok_vt, ok_pt, ok_it))
        or loss < 0.0 or min_lr < 0.0 or max_lr >= 0.50 or min_lr > max_lr
        or v_tol < 0.0 or p_tol < 0.0 or i_tol <= 0.0 or i_tol >= 1.0 or p_tol > i_tol
    ):
        return {"status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "rel_err": float("nan"), "reason": "некорректные/булевы/NaN параметры потерь или допусков"}
    vacuum_tol, pass_tol, invalid_tol = v_tol, p_tol, i_tol

    s_out = float(sum(outs))
    s_in = float(sum(ins))

    if s_out <= EPS:
        if s_in <= EPS and loss <= EPS:
            return {"bus_id": bus_id, "status": LayerStatus.PASS.value, "passed": True, "kirchhoff_ok": True, "ogas_audit_required": False, "first_law_violation": False, "calibration_warning": False, "sum_bus_out": 0.0, "sum_node_in": 0.0, "reported_loss": 0.0, "residual_kwh": 0.0, "rel_err": 0.0, "reason": "штатный блэкаут шины (0 -> 0)"}
        return {"bus_id": bus_id, "status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": True, "calibration_warning": False, "sum_bus_out": 0.0, "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(-s_in - loss, 4), "rel_err": float("inf"), "reason": "фантомное потребление/потери в блэкауте шины (1-й закон)"}

    excess_ratio = (s_in - s_out) / s_out
    if excess_ratio > vacuum_tol + EPS:
        return {"bus_id": bus_id, "status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": True, "calibration_warning": True, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(s_out - loss - s_in, 4), "rel_err": round(excess_ratio, 6), "reason": f"нарушение 1-го закона на шине: принято больше отпущенного (+{excess_ratio:.2%} > {vacuum_tol:.2%})"}

    l_min = s_out * min_lr
    l_max = s_out * max_lr
    if min_lr > 0.0 and loss < l_min - 1e-6:
        return {"bus_id": bus_id, "status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(s_out - loss - s_in, 4), "rel_err": round(abs(s_out - loss - s_in) / s_out, 6), "reason": f"нарушение 2-го закона: потери линии ({loss:.2f}) < паспортного минимума ({l_min:.2f} кВт·ч)"}
    if loss > l_max + 1e-6:
        return {"bus_id": bus_id, "status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": False, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "max_allowed_loss": round(l_max, 4), "residual_kwh": round(s_out - loss - s_in, 4), "rel_err": round(loss / s_out, 6), "reason": f"превышен паспортный предел потерь шины ({loss:.2f} > {l_max:.2f} кВт·ч)"}

    residual = s_out - loss - s_in
    rel_err = abs(residual) / s_out
    if rel_err <= pass_tol + EPS:
        return {"bus_id": bus_id, "status": LayerStatus.PASS.value, "passed": True, "kirchhoff_ok": True, "ogas_audit_required": False, "first_law_violation": False, "calibration_warning": False, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(residual, 4), "rel_err": round(rel_err, 6), "reason": "баланс Кирхгофа в приборном допуске <= 2%"}
    if rel_err <= invalid_tol + EPS:
        return {"bus_id": bus_id, "status": LayerStatus.DEFICIT.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": False, "first_law_violation": False, "calibration_warning": True, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(residual, 4), "rel_err": round(rel_err, 6), "reason": "метрологический дрейф шины (2–5%): требуется калибровка"}
    return {"bus_id": bus_id, "status": LayerStatus.INVALID.value, "passed": False, "kirchhoff_ok": False, "ogas_audit_required": True, "first_law_violation": False, "calibration_warning": True, "sum_bus_out": round(s_out, 4), "sum_node_in": round(s_in, 4), "reported_loss": round(loss, 4), "residual_kwh": round(residual, 4), "rel_err": round(rel_err, 6), "reason": f"нарушение баланса Кирхгофа ({rel_err:.2%} > {invalid_tol:.0%}) -> L3 аудит"}


def sign_meter_hmac_v34(payload: Mapping[str, Any], secret_key: bytes, hash_id: str = "sha256") -> str:
    hfn = _get_hash_fn(hash_id)
    canonical = json.dumps(dict(payload), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret_key, canonical, hfn).hexdigest()


class MeterReplayGuard:
    def __init__(self):
        self._seen: Set[Tuple[str, str, str]] = set()

    def check_and_mark(self, meter_id: str, period_id: str, nonce: str) -> bool:
        key = (str(meter_id), str(period_id), str(nonce))
        if not all(key) or key in self._seen:
            return False
        self._seen.add(key)
        return True


def verify_meter_hmac_v34(
    payload: Mapping[str, Any],
    mac_hex: str,
    secret_key: bytes,
    *,
    hash_id: str = "sha256",
    replay_guard: Optional[MeterReplayGuard] = None,
    algo_tag: str = "HMAC",
) -> Tuple[bool, str]:
    if algo_tag.upper() != "HMAC":
        return False, f"для локальных счётчиков требуется HMAC, получено '{algo_tag}'"
    if not isinstance(mac_hex, str) or not mac_hex:
        return False, "пустой MAC"
    expected = sign_meter_hmac_v34(payload, secret_key, hash_id=hash_id)
    if not hmac.compare_digest(expected, mac_hex.strip().lower()):
        return False, "неверная подпись HMAC"
    if replay_guard is not None:
        if not replay_guard.check_and_mark(str(payload.get("meter_id", "")), str(payload.get("period_id", "")), str(payload.get("nonce", ""))):
            return False, "обнаружен повтор (replay) пакета"
    return True, "ok"


def verify_meter_record_physics_and_mac_v34(
    payload: Mapping[str, Any],
    mac_hex: str,
    secret_key: bytes,
    bus_kirchhoff_res: Mapping[str, Any],
    *,
    hash_id: str = "sha256",
    replay_guard: Optional[MeterReplayGuard] = None,
) -> Dict[str, Any]:
    mac_ok, mac_msg = verify_meter_hmac_v34(payload, mac_hex, secret_key, hash_id=hash_id, replay_guard=replay_guard)
    k_ok = bus_kirchhoff_res.get("status") == LayerStatus.PASS.value and bus_kirchhoff_res.get("kirchhoff_ok") is True
    if not mac_ok:
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "kirchhoff_ok": k_ok, "reason": mac_msg}
    if not k_ok:
        st = str(bus_kirchhoff_res.get("status", LayerStatus.INVALID.value))
        return {"status": st, "passed": False, "crypto_ok": True, "kirchhoff_ok": False, "reason": f"подпись валидна, но физика шины не пройдена: {bus_kirchhoff_res.get('reason')}"}
    return {"status": LayerStatus.PASS.value, "passed": True, "crypto_ok": True, "kirchhoff_ok": True, "reason": "ok"}


class MerkleLogV34:
    def __init__(self, hash_id: str = "sha256"):
        self.hash_id = hash_id
        self._hfn = _get_hash_fn(hash_id)
        self.leaves: List[str] = []

    def _h(self, data: bytes) -> str:
        return self._hfn(data).hexdigest()

    def append_record(self, record: Mapping[str, Any]) -> str:
        canon = json.dumps(dict(record), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        leaf = self._h(b"\x00" + canon)
        self.leaves.append(leaf)
        return leaf

    def _levels(self) -> List[List[str]]:
        """[FIX #91 / CVE-2012-2459]: нечётный узел поднимается без дублирования,
        чтобы [A, B, C] и [A, B, C, C] гарантированно давали разные корни."""
        if not self.leaves:
            return [[self._h(b"EMPTY")]]
        levels = [list(self.leaves)]
        while len(levels[-1]) > 1:
            cur = levels[-1]
            nxt: List[str] = []
            for i in range(0, len(cur), 2):
                if (i + 1) < len(cur):
                    nxt.append(self._h(b"\x01" + bytes.fromhex(cur[i]) + bytes.fromhex(cur[i + 1])))
                else:
                    nxt.append(cur[i])
            levels.append(nxt)
        return levels

    def root(self) -> str:
        return self._levels()[-1][0]

    def proof(self, leaf_index: int) -> List[Tuple[str, str]]:
        if isinstance(leaf_index, bool) or not isinstance(leaf_index, int) or not (0 <= leaf_index < len(self.leaves)):
            raise IndexError("leaf_index вне диапазона")
        levels = self._levels()
        idx = leaf_index
        out: List[Tuple[str, str]] = []
        for lvl in levels[:-1]:
            if idx % 2 == 0:
                if (idx + 1) < len(lvl):
                    out.append(("R", lvl[idx + 1]))
            else:
                out.append(("L", lvl[idx - 1]))
            idx //= 2
        return out


def verify_merkle_proof(leaf_hash: str, proof: Sequence[Tuple[str, str]], expected_root: str, hash_id: str = "sha256") -> bool:
    if not isinstance(leaf_hash, str) or not isinstance(expected_root, str):
        return False
    try:
        hfn = _get_hash_fn(hash_id)
        bytes.fromhex(leaf_hash)
        bytes.fromhex(expected_root)
        cur = leaf_hash
        for side, sib in proof:
            if not isinstance(sib, str):
                return False
            if side == "R":
                cur = hfn(b"\x01" + bytes.fromhex(cur) + bytes.fromhex(sib)).hexdigest()
            elif side == "L":
                cur = hfn(b"\x01" + bytes.fromhex(sib) + bytes.fromhex(cur)).hexdigest()
            else:
                return False
        return hmac.compare_digest(cur.lower(), expected_root.strip().lower())
    except ValueError:
        return False


@dataclass
class XmssState:
    key_id: str
    tree_height: int
    last_used_index: int = -1
    last_period_id: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.key_id, str) or not self.key_id.strip():
            raise ValueError("XmssState.key_id должен быть непустой строкой")
        if isinstance(self.tree_height, bool) or not isinstance(self.tree_height, int) or not (1 <= self.tree_height <= 30):
            raise ValueError(f"XmssState.tree_height должен быть строгим целым в [1..30], получено: {self.tree_height!r}")
        if isinstance(self.last_used_index, bool) or not isinstance(self.last_used_index, int) or self.last_used_index < -1:
            raise ValueError("XmssState.last_used_index должен быть целым >= -1 (не bool)")

    @property
    def max_leaves(self) -> int:
        return 1 << int(self.tree_height)


def xmss_advance_v34(state: XmssState, new_index: int, period_id: str) -> Tuple[bool, str]:
    if isinstance(new_index, bool) or not isinstance(new_index, int):
        return False, "XMSS index должен быть строгим целым (не bool)"
    if new_index <= state.last_used_index:
        return False, f"XMSS ОТКАТ/ПОВТОР ИНДЕКСА: {new_index} <= {state.last_used_index}"
    if new_index != state.last_used_index + 1:
        return False, f"XMSS разрыв последовательности: ожидался {state.last_used_index + 1}, получен {new_index}"
    if new_index >= state.max_leaves:
        return False, f"XMSS ключ исчерпан: index={new_index} >= 2^{state.tree_height}"
    if state.last_period_id and str(period_id) < state.last_period_id:
        return False, f"XMSS убывающий period_id: {period_id} < {state.last_period_id}"
    state.last_used_index = new_index
    state.last_period_id = str(period_id)
    return True, "ok"


def xmss_refuse_restore_v34(live_state: XmssState, backup_state: XmssState) -> Tuple[bool, str]:
    if live_state.key_id != backup_state.key_id:
        return False, "разные key_id"
    if backup_state.last_used_index < live_state.last_used_index:
        return False, f"ОТКАЗ ВОССТАНОВЛЕНИЯ: backup.index={backup_state.last_used_index} < live.index={live_state.last_used_index}"
    return True, "ok"


class SignatureBackend(Protocol):
    def verify(self, algo: str, message: bytes, signature_hex: str, public_key_hex: str) -> bool:
        ...


class TestOnlyHashBackend:
    is_test_only: bool = True

    def sign(self, algo: str, message: bytes, key_bytes: bytes) -> str:
        return hmac.new(key_bytes, algo.encode("ascii") + b"|" + message, hashlib.sha256).hexdigest()

    def verify(self, algo: str, message: bytes, signature_hex: str, public_key_hex: str) -> bool:
        key_bytes = bytes.fromhex(public_key_hex)
        return hmac.compare_digest(self.sign(algo, message, key_bytes), signature_hex.strip().lower())


def verify_bridge_seal_v34(
    algo: str, message: bytes, signature_hex: str, public_key_hex: str, *,
    backend: Optional[SignatureBackend] = None,
    xmss_state: Optional[XmssState] = None, xmss_index: Optional[int] = None,
    period_id: str = "", allow_test_backend: bool = False,
) -> Dict[str, Any]:
    algo_low = str(algo).strip().lower()
    if algo_low in FORBIDDEN_BRIDGE_ALGOS or any(algo_low.startswith(b + "-") for b in FORBIDDEN_BRIDGE_ALGOS):
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": f"запрещённый алгоритм '{algo}'"}
    if algo not in ALLOWED_BRIDGE_ALGOS:
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": f"неподдерживаемый алгоритм '{algo}'"}
    if backend is None:
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": "не подключён SignatureBackend"}
    if getattr(backend, "is_test_only", False) and (not allow_test_backend):
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": "тестовый backend запрещён в боевом режиме"}

    if algo.startswith("XMSS"):
        if xmss_state is None or xmss_index is None:
            return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": "для XMSS обязательны XmssState и xmss_index"}
        if not backend.verify(algo, message, signature_hex, public_key_hex):
            return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": "неверная подпись XMSS"}
        ok_adv, adv_msg = xmss_advance_v34(xmss_state, xmss_index, period_id)
        if not ok_adv:
            return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": adv_msg}
        return {"status": LayerStatus.PASS.value, "passed": True, "crypto_ok": True, "algo": algo, "xmss_index": xmss_index, "reason": "ok"}

    if not backend.verify(algo, message, signature_hex, public_key_hex):
        return {"status": LayerStatus.INVALID.value, "passed": False, "crypto_ok": False, "reason": f"неверная подпись {algo}"}
    return {"status": LayerStatus.PASS.value, "passed": True, "crypto_ok": True, "algo": algo, "reason": "ok"}
