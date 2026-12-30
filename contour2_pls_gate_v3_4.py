"""
contour2_pls_gate_v3_4.py
Внешний read-only модуль управления доступом к пулу стартапов PLS (Контур II / S-2, v3.4).
Технические теги слоёв строго pure ASCII ("S-3", "S-2", "S-1").
"""

from dataclasses import dataclass, field
import hashlib
import json
import math
import re
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

EPS = 1e-12
_ASCII_ID_RE = re.compile(r"^[A-Z0-9_-]{3,24}$", re.ASCII)

CONFLICTING_OVERSIGHT_ROLES: FrozenSet[str] = frozenset({
    "ogas_l3_auditor",
    "reserve_signer",
    "legacy_arbiter",
})

TRANCHE_FRACTIONS: Dict[int, float] = {1: 0.20, 2: 0.50, 3: 1.00}


def _strict_num(val: Any) -> Tuple[bool, float]:
    if isinstance(val, bool) or val is None or not isinstance(val, (int, float)):
        return False, float("nan")
    f = float(val)
    return math.isfinite(f), f


def _strict_int(val: Any) -> Tuple[bool, int]:
    if isinstance(val, bool) or not isinstance(val, int):
        return False, -1
    return True, val


def cooldown_ticks_for_failures(n_failures_without_success: int, t0: int = 2) -> int:
    ok_n, n = _strict_int(n_failures_without_success)
    ok_t, t_base = _strict_int(t0)
    if (not ok_n) or (not ok_t) or n < 0 or t_base <= 0:
        raise ValueError("n_failures >= 0 и t0 > 0 должны быть строгими целыми (не bool)")
    return 0 if n == 0 else t_base * (2 ** (n - 1))


def tranche_fraction_for_level(level: int) -> float:
    ok_l, lv = _strict_int(level)
    if (not ok_l) or lv not in TRANCHE_FRACTIONS:
        raise ValueError(f"Недопустимый уровень транша: {level}")
    return TRANCHE_FRACTIONS[lv]


@dataclass
class MasterProfile:
    master_id: str
    roles: FrozenSet[str] = frozenset()
    tranche_level: int = 1
    success_streak: int = 0
    failure_streak: int = 0
    cooldown_until_tick: int = 0
    verified_exergy_track: float = 0.0
    bonded_headroom_share: float = 0.0
    active_solo_projects: Set[str] = field(default_factory=set)
    active_guarantees_given: Dict[str, str] = field(default_factory=dict)


@dataclass
class ActivePLSProject:
    project_id: str
    applicant_id: str
    approved_cap_q: float
    launched_at_tick: int
    guarantor_ids: Tuple[str, ...]
    bond_share_each: float
    closed: bool = False
    outcome: str = "ACTIVE"


def build_pls_applications_schema_v34() -> Dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "QBit S-2 PLS Startup Application (v3.4 Tranche & Ostrom Gate)",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "source_record_id", "period_id", "timestamp_utc", "applicant_id",
            "requested_cap_q", "base_typical_cap_q", "peer_guarantor_ids",
            "record_kind",
        ],
        "properties": {
            "source_record_id": {"type": "string", "pattern": r"^PLS-[A-Z0-9_-]{3,24}$"},
            "period_id": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "timestamp_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
            "applicant_id": {"type": "string", "pattern": r"^[A-Z0-9_-]{3,24}$"},
            "requested_cap_q": {"type": "number", "exclusiveMinimum": 0.0},
            "base_typical_cap_q": {"type": "number", "exclusiveMinimum": 0.0},
            "peer_guarantor_ids": {"type": "string"},
            "record_kind": {"type": "string", "const": "pls_application"},
        },
    }


def make_clean_v34_pls_applications_csv() -> str:
    return "\n".join([
        "source_record_id,period_id,timestamp_utc,applicant_id,requested_cap_q,base_typical_cap_q,peer_guarantor_ids,record_kind",
        "PLS-2026-0001,2026-12-18,2026-12-18T10:00:00Z,M-001,12.0,60.0,NONE,pls_application",
        "PLS-2026-0002,2026-12-19,2026-12-19T10:00:00Z,M-002,12.0,60.0,M-004|M-005,pls_application",
    ]) + "\n"


class OstromPLSGovernor:
    def __init__(
        self,
        t0_cooldown: int = 2,
        successes_for_t2: int = 2,
        successes_for_t3: int = 4,
        ostrom_min_guarantors: int = 2,
        ostrom_trigger_failures: int = 2,
        bond_share_each: float = 0.25,
        require_s3_verdict: bool = True,
        require_hardship_res: bool = True,
    ):
        for nm, val in (
            ("t0_cooldown", t0_cooldown),
            ("successes_for_t2", successes_for_t2),
            ("successes_for_t3", successes_for_t3),
            ("ostrom_min_guarantors", ostrom_min_guarantors),
            ("ostrom_trigger_failures", ostrom_trigger_failures),
        ):
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                raise ValueError(f"{nm} должен быть строгим целым >= 1 (не bool), получено: {val!r}")
        if successes_for_t3 < successes_for_t2:
            raise ValueError("successes_for_t3 не может быть меньше successes_for_t2")
        ok_bs, bs_v = _strict_num(bond_share_each)
        if (not ok_bs) or not (0.0 < bs_v <= 0.50):
            raise ValueError(f"bond_share_each должен быть в (0, 0.50], получено: {bond_share_each!r}")
        if not isinstance(require_s3_verdict, bool):
            raise ValueError(f"require_s3_verdict должен быть строгим bool (не int/str), получено: {require_s3_verdict!r}")
        if not isinstance(require_hardship_res, bool):
            raise ValueError(f"require_hardship_res должен быть строгим bool, получено: {require_hardship_res!r}")
        self.t0_cooldown = t0_cooldown
        self.successes_for_t2 = successes_for_t2
        self.successes_for_t3 = successes_for_t3
        self.ostrom_min_guarantors = ostrom_min_guarantors
        self.ostrom_trigger_failures = ostrom_trigger_failures
        self.bond_share_each = bs_v
        self.require_s3_verdict = require_s3_verdict
        self.require_hardship_res = require_hardship_res
        self.masters: Dict[str, MasterProfile] = {}
        self.projects: Dict[str, ActivePLSProject] = {}
        self.log: List[Dict[str, Any]] = []
        self._last_hash: str = "0" * 64

    def _append_log(self, payload: Dict[str, Any]) -> None:
        entry = dict(payload)
        entry["prev_hash"] = self._last_hash
        raw = json.dumps(entry, sort_keys=True, ensure_ascii=False).encode("utf-8")
        entry["entry_hash"] = hashlib.sha256(raw).hexdigest()
        self._last_hash = entry["entry_hash"]
        self.log.append(entry)

    def verify_log_chain(self) -> bool:
        prev = "0" * 64
        for e in self.log:
            if e.get("prev_hash") != prev:
                return False
            check = {k: v for k, v in e.items() if k != "entry_hash"}
            exp = hashlib.sha256(json.dumps(check, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
            if e.get("entry_hash") != exp:
                return False
            prev = exp
        return True

    def register_master(self, master_id: str, roles: Sequence[str] = (), initial_tranche: int = 1, verified_exergy_track: float = 0.0) -> MasterProfile:
        if not isinstance(master_id, str) or not _ASCII_ID_RE.fullmatch(master_id):
            raise ValueError(f"Некорректный ASCII master_id='{master_id}'")
        tranche_fraction_for_level(initial_tranche)
        ok_x, ex_val = _strict_num(verified_exergy_track)
        if (not ok_x) or ex_val < 0.0:
            raise ValueError("verified_exergy_track должен быть конечным числом >= 0")
        if master_id in self.masters:
            raise ValueError(f"Мастер '{master_id}' уже зарегистрирован")
        mp = MasterProfile(master_id=master_id, roles=frozenset(str(r) for r in roles), tranche_level=initial_tranche, verified_exergy_track=ex_val)
        self.masters[master_id] = mp
        return mp

    def _base_reply(self, approved: bool, status: str, approved_cap: float, reason: str, **extra: Any) -> Dict[str, Any]:
        out = {
            "approved": approved, "solo_pls_allowed": approved, "status": status,
            "approved_cap_q": round(approved_cap, 4), "contour1_access": True,
            "hh_b1_debt": 0.0, "team_member_work_allowed": True, "reason": reason,
        }
        out.update(extra)
        return out

    def evaluate_application(
        self, t: int, project_id: str, applicant_id: str,
        requested_cap_q: float, base_typical_cap_q: float,
        s1_s2_combined: Optional[Mapping[str, Any]] = None,
        external_crisis: bool = False,
        peer_guarantor_ids: Sequence[str] = (),
        *,
        three_layer_verdict: Optional[Mapping[str, Any]] = None,
        node_hardship_res: Optional[Mapping[str, Any]] = None,
        contour_priority: str = "CONTOUR_2_DEVELOPMENT",
    ) -> Dict[str, Any]:
        ok_t, tick = _strict_int(t)
        ok_req, req_q = _strict_num(requested_cap_q)
        ok_base, base_q = _strict_num(base_typical_cap_q)
        if (not ok_t) or tick < 0 or (not ok_req) or req_q <= 0.0 or (not ok_base) or base_q <= 0.0:
            return self._base_reply(False, "INVALID", 0.0, "некорректные или булевы параметры")
        if not isinstance(project_id, str) or not _ASCII_ID_RE.fullmatch(project_id) or project_id in self.projects:
            return self._base_reply(False, "INVALID", 0.0, f"некорректный/дублирующийся project_id='{project_id}'")
        if applicant_id not in self.masters:
            return self._base_reply(False, "INVALID", 0.0, f"неизвестный заявитель '{applicant_id}'")
        if not isinstance(external_crisis, bool):
            return self._base_reply(False, "INVALID", 0.0, "external_crisis должен быть bool")
        if external_crisis:
            return self._base_reply(False, "BLOCKED_CRISIS", 0.0, "внешний кризис: новые стартапы на паузе")

        if self.require_s3_verdict:
            if not isinstance(three_layer_verdict, Mapping):
                return self._base_reply(False, "BLOCKED_MISSING_S3_VERDICT", 0.0, "требуется полный трёхслойный вердикт (включая S-3)")
            layers = three_layer_verdict.get("layers", {})
            if (
                three_layer_verdict.get("development_unlocked") is not True
                or three_layer_verdict.get("overall_status") != "PASS"
                or not isinstance(layers, Mapping)
                or layers.get("S-3") != "PASS"
                or layers.get("S-2") != "PASS"
                or layers.get("S-1") != "PASS"
            ):
                return self._base_reply(
                    False, "BLOCKED_BY_THREE_LAYER_VERDICT", 0.0,
                    f"трёхслойный вердикт закрыт: overall={three_layer_verdict.get('overall_status')}, layers={layers}",
                )
        else:
            if not isinstance(s1_s2_combined, Mapping) or s1_s2_combined.get("contour2_expansion_allowed") is not True or s1_s2_combined.get("overall_status") != "PASS":
                return self._base_reply(False, "BLOCKED_BY_S1_S2", 0.0, "S-1 и/или S-2 не PASS")

        if contour_priority not in ("CONTOUR_2_DEVELOPMENT", "CONTOUR_1_SOCIAL"):
            return self._base_reply(False, "INVALID", 0.0, f"неизвестный contour_priority='{contour_priority}'")
        need_hardship = self.require_hardship_res and (contour_priority == "CONTOUR_2_DEVELOPMENT")
        if node_hardship_res is None:
            if need_hardship:
                return self._base_reply(
                    False, "BLOCKED_MISSING_HARDSHIP", 0.0,
                    "для Контура II (CONTOUR_2_DEVELOPMENT) требуется свежая телеметрия Hardship узла",
                    hardship_checked=False, contour_priority=contour_priority,
                )
        else:
            if not isinstance(node_hardship_res, Mapping):
                return self._base_reply(False, "INVALID", 0.0, "некорректный node_hardship_res", hardship_checked=False)
            if (
                node_hardship_res.get("status") == "INVALID"
                or node_hardship_res.get("maintenance_mandate") is True
                or node_hardship_res.get("contour2_expansion_allowed") is False
            ):
                return self._base_reply(
                    False, "BLOCKED_MAINTENANCE_MANDATE", 0.0,
                    "узел находится в режиме MAINTENANCE_MANDATE или INVALID Hardship (расширение Контура II заблокировано)",
                    hardship_checked=True, contour_priority=contour_priority,
                )

        applicant = self.masters[applicant_id]
        if tick < applicant.cooldown_until_tick:
            rem = applicant.cooldown_until_tick - tick
            return self._base_reply(False, "COOLDOWN_ACTIVE", 0.0, f"адаптивное остывание ({rem} такт.)", cooldown_remaining=rem, failure_streak=applicant.failure_streak)

        t_frac = tranche_fraction_for_level(applicant.tranche_level)
        free_share = max(0.0, 1.0 - applicant.bonded_headroom_share)
        total_tranche_cap_q = base_q * t_frac * free_share
        active_solo_cap_q = sum(
            self.projects[pid].approved_cap_q
            for pid in applicant.active_solo_projects
            if pid in self.projects and (not self.projects[pid].closed)
        )
        max_cap_q = max(0.0, total_tranche_cap_q - active_solo_cap_q)
        if total_tranche_cap_q <= EPS:
            return self._base_reply(False, "NO_FREE_HEADROOM", 0.0, "весь лимит транша зарезервирован")
        if max_cap_q <= EPS:
            return self._base_reply(
                False, "TRANCHE_CAP_EXHAUSTED", 0.0,
                f"потолок транша {applicant.tranche_level} ({total_tranche_cap_q:.2f} Q) уже полностью занят активными стартапами ({active_solo_cap_q:.2f} Q)",
                active_solo_cap_q=round(active_solo_cap_q, 4),
            )

        validated_guarantors: Tuple[str, ...] = ()
        if applicant.failure_streak >= self.ostrom_trigger_failures:
            uniq_g = list(dict.fromkeys([str(g).strip() for g in peer_guarantor_ids if str(g).strip() and str(g).strip() != "NONE"]))
            if len(uniq_g) < self.ostrom_min_guarantors:
                return self._base_reply(False, "OSTROM_REQUIRED", 0.0, f"нужны >= {self.ostrom_min_guarantors} независимых поручителя")
            for gid in uniq_g:
                if gid == applicant_id:
                    return self._base_reply(False, "INVALID", 0.0, "самопоручительство запрещено")
                if gid not in self.masters:
                    return self._base_reply(False, "INVALID", 0.0, f"неизвестный поручитель '{gid}'")
                gm = self.masters[gid]
                overlap = gm.roles & CONFLICTING_OVERSIGHT_ROLES
                if overlap:
                    return self._base_reply(False, "INVALID", 0.0, f"конфликт ролей Вектора 8 № 6: {sorted(overlap)}")
                if gid in applicant.active_guarantees_given.values():
                    return self._base_reply(False, "INVALID", 0.0, f"круговое поручительство: {applicant_id} <-> {gid}")
                if gm.verified_exergy_track <= 0.0 or gm.failure_streak > 0 or tick < gm.cooldown_until_tick:
                    return self._base_reply(False, "GUARANTOR_INELIGIBLE", 0.0, f"поручитель '{gid}' не имеет чистого эксергетического трека")
                if (1.0 - gm.bonded_headroom_share) < self.bond_share_each - EPS:
                    return self._base_reply(False, "GUARANTOR_NO_HEADROOM", 0.0, f"у поручителя '{gid}' нет свободного буфера")
            validated_guarantors = tuple(uniq_g[: self.ostrom_min_guarantors])

        approved_cap = min(req_q, max_cap_q)
        capped = approved_cap < req_q - EPS
        for gid in validated_guarantors:
            self.masters[gid].bonded_headroom_share = min(1.0, self.masters[gid].bonded_headroom_share + self.bond_share_each)
            self.masters[gid].active_guarantees_given[project_id] = applicant_id
        applicant.active_solo_projects.add(project_id)

        self.projects[project_id] = ActivePLSProject(
            project_id=project_id, applicant_id=applicant_id, approved_cap_q=approved_cap,
            launched_at_tick=tick, guarantor_ids=validated_guarantors,
            bond_share_each=self.bond_share_each if validated_guarantors else 0.0,
        )
        self._append_log({"t": tick, "action": "PLS_APPROVE", "project_id": project_id, "applicant_id": applicant_id, "tranche_level": applicant.tranche_level, "approved_cap_q": round(approved_cap, 4), "guarantors": list(validated_guarantors)})
        return self._base_reply(True, "APPROVED", approved_cap, "заявка одобрена", tranche_level=applicant.tranche_level, tranche_fraction=t_frac, capped_by_tranche=capped, guarantors=list(validated_guarantors))

    def record_project_outcome(
        self, t: int, project_id: str, outcome: str, *,
        va_net: float = 0.0, r_e_maint: float = 0.0,
        y_accepted: bool = False, exergy_gain: float = 0.0, external_crisis: bool = False,
    ) -> Dict[str, Any]:
        ok_t, tick = _strict_int(t)
        ok_v, va_v = _strict_num(va_net)
        ok_r, rem_v = _strict_num(r_e_maint)
        ok_e, ex_v = _strict_num(exergy_gain)
        if (not ok_t) or (not ok_v) or (not ok_r) or (not ok_e) or (not isinstance(y_accepted, bool)) or (not isinstance(external_crisis, bool)):
            return {"status": "INVALID", "reason": "некорректные или булевы параметры исхода"}
        if project_id not in self.projects:
            return {"status": "INVALID", "reason": f"проект '{project_id}' не найден"}
        proj = self.projects[project_id]
        if proj.closed:
            return {"status": "INVALID", "reason": "проект уже закрыт"}
        if outcome not in ("SUCCESS", "FAIL", "TIMEOUT"):
            return {"status": "INVALID", "reason": f"неизвестный outcome='{outcome}'"}

        applicant = self.masters[proj.applicant_id]
        if outcome == "SUCCESS":
            if va_v <= 0.0 or rem_v < 1.0 - EPS or (not y_accepted) or ex_v <= 0.0:
                return {"status": "INVALID_FAKE_SUCCESS", "failure_streak": applicant.failure_streak, "tranche_level": applicant.tranche_level, "contour1_access": True, "hh_b1_debt": 0.0}

        proj.closed = True
        proj.outcome = outcome
        applicant.active_solo_projects.discard(project_id)
        for gid in proj.guarantor_ids:
            gm = self.masters[gid]
            gm.bonded_headroom_share = max(0.0, gm.bonded_headroom_share - proj.bond_share_each)
            gm.active_guarantees_given.pop(project_id, None)

        stepped_down: List[str] = []
        if outcome == "SUCCESS":
            applicant.failure_streak = 0
            applicant.cooldown_until_tick = tick
            applicant.success_streak += 1
            applicant.verified_exergy_track += ex_v
            if applicant.success_streak >= self.successes_for_t3:
                applicant.tranche_level = 3
            elif applicant.success_streak >= self.successes_for_t2:
                applicant.tranche_level = max(applicant.tranche_level, 2)
        else:
            if external_crisis:
                self._append_log({"t": tick, "action": "PLS_CRISIS_EXEMPT", "project_id": project_id, "applicant_id": applicant.master_id, "outcome": outcome})
                return {"status": "CRISIS_EXEMPT", "failure_streak": applicant.failure_streak, "cooldown_until_tick": applicant.cooldown_until_tick, "tranche_level": applicant.tranche_level, "stepped_down_guarantors": [], "contour1_access": True, "hh_b1_debt": 0.0}
            applicant.success_streak = 0
            applicant.failure_streak += 1
            applicant.cooldown_until_tick = tick + cooldown_ticks_for_failures(applicant.failure_streak, self.t0_cooldown)
            applicant.tranche_level = max(1, applicant.tranche_level - 1)
            for gid in proj.guarantor_ids:
                gm = self.masters[gid]
                if gm.tranche_level > 1:
                    gm.tranche_level -= 1
                gm.success_streak = 0
                stepped_down.append(gid)

        self._append_log({"t": tick, "action": f"PLS_{outcome}", "project_id": project_id, "applicant_id": applicant.master_id, "failure_streak": applicant.failure_streak, "cooldown_until_tick": applicant.cooldown_until_tick, "tranche_level": applicant.tranche_level, "stepped_down_guarantors": stepped_down})
        return {"status": f"RECORDED_{outcome}", "failure_streak": applicant.failure_streak, "cooldown_until_tick": applicant.cooldown_until_tick, "tranche_level": applicant.tranche_level, "stepped_down_guarantors": stepped_down, "contour1_access": True, "hh_b1_debt": 0.0}
