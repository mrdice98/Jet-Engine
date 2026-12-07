"""Hermes-derived tool guardrails for JET ENGINE.

This module adapts the Hermes Agent tool loop guardrails for use in JET ENGINE.
Original Hermes source: agent/tool_guardrails.py
Upstream commit: 208955c (chore: finalize v0.2.0 release preparation)
License: MIT (see LICENSE and NOTICE files)
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, fields
from enum import Enum
from typing import Any

from ..telemetry import trace_event


class PolicyAction(Enum):
    """Action to take when policy is violated."""

    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"
    LOG_ONLY = "log_only"


def _normalize_action(action: str | PolicyAction) -> str:
    """Normalize action to string."""
    if isinstance(action, PolicyAction):
        return action.value
    return str(action)


IDEMPOTENT_TOOL_NAMES = frozenset({
    "read_file", "search_files", "web_search", "web_extract", "session_search", "skill_view", "skills_list",
    "browser_snapshot", "browser_console", "browser_get_images",
    "tool_search", "tool_describe",
})

STALL_GUARD_REPEATABLE_TOOLS = frozenset({"process_manage"})
_STALL_GUARD_REPEATABLE_SUFFIXES = ("_get_result", "_poll")
STALL_GUARD_IDENTICAL_CALL_THRESHOLD = 3
_STALL_GUARD_MAX_CYCLE_PERIOD = 4
_STALL_GUARD_CYCLE_HISTORY = 64
IDENTICAL_RESULT_STUB_MIN_CHARS = 512
_RESULT_STUB_ARGS_PREVIEW_CHARS = 120

FAILURE_TOLERANT_TOOL_NAMES = frozenset({
    "terminal", "execute_code", "process_manage", "process", "browser_navigate", "web_extract",
    "run_command",
})

PROGRESS_RESET_TOOL_NAMES = frozenset({
    "write_file", "patch", "terminal", "execute_code", "browser_click", "browser_type", "browser_press",
    "browser_navigate", "process_manage", "process", "delegate_task", "send_message", "cronjob",
    "cronjob_manage", "todo", "todo_list", "memory", "skill_manage",
})

_READ_ONLY_ACTIONS = frozenset({
    "list", "status", "get", "show", "read", "view", "search", "poll", "wait", "log", "logs", "info", "describe",
})

_BOOL_FIELDS = ("warnings_enabled", "hard_stop_enabled", "non_interactive_hard_stop_enabled")
_THRESHOLD_SOURCES: dict[str, tuple[str, str]] = {
    "exact_failure_warn_after": ("warn_after", "exact_failure"),
    "same_tool_failure_warn_after": ("warn_after", "same_tool_failure"),
    "no_progress_warn_after": ("warn_after", "idempotent_no_progress"),
    "exact_failure_block_after": ("hard_stop_after", "exact_failure"),
    "same_tool_failure_halt_after": ("hard_stop_after", "same_tool_failure"),
    "no_progress_block_after": ("hard_stop_after", "idempotent_no_progress"),
}

_DEFAULT_MAX_WEB_SEARCHES_PER_TURN = 50
_DEFAULT_MAX_SUBAGENTS_PER_TURN = 50

_ATTENDED_PLATFORMS = frozenset({"cli", "tui", "desktop", "acp", "subagent", "api_server"})


def is_stall_guard_repeatable(tool_name: str) -> bool:
    """Whether a tool is exempt from the identical-call loop notice."""
    return tool_name in STALL_GUARD_REPEATABLE_TOOLS or tool_name.endswith(_STALL_GUARD_REPEATABLE_SUFFIXES)


def _is_non_interactive_platform(platform: str | None) -> bool:
    """True for gateway/cron sessions where tool loops are unattended."""
    if not isinstance(platform, str) or not platform.strip():
        return False
    return platform.strip().lower() not in _ATTENDED_PLATFORMS


@dataclass(frozen=True)
class LoopCapConfig:
    """Per-turn hard ceilings on web_search calls / subagent spawns."""

    max_web_searches: int = _DEFAULT_MAX_WEB_SEARCHES_PER_TURN
    max_subagents: int = _DEFAULT_MAX_SUBAGENTS_PER_TURN

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | None) -> LoopCapConfig:
        if not isinstance(data, Mapping):
            return cls()
        return cls(**{f.name: _int_at_least(data.get(f.name), f.default, 0) for f in fields(cls)})


@dataclass(frozen=True)
class ToolCallGuardrailConfig:
    """Thresholds for per-turn tool-call loop detection."""

    warnings_enabled: bool = True
    hard_stop_enabled: bool = False
    non_interactive_hard_stop_enabled: bool = True
    exact_failure_warn_after: int = 2
    exact_failure_block_after: int = 5
    same_tool_failure_warn_after: int = 3
    same_tool_failure_halt_after: int = 8
    no_progress_warn_after: int = 2
    no_progress_block_after: int = 5
    idempotent_tools: frozenset[str] = field(default_factory=lambda: IDEMPOTENT_TOOL_NAMES)
    loop_caps: LoopCapConfig = field(default_factory=LoopCapConfig)

    @classmethod
    def from_mapping(
        cls, data: Mapping[str, Any] | None, *, platform: str | None = None,
    ) -> ToolCallGuardrailConfig:
        if not isinstance(data, Mapping):
            data = {}
        d = cls()
        flags = {name: _as_bool(data.get(name), getattr(d, name)) for name in _BOOL_FIELDS}
        if flags["non_interactive_hard_stop_enabled"] and _is_non_interactive_platform(platform):
            flags["hard_stop_enabled"] = True

        def threshold(name: str, section_name: str, key: str) -> int:
            section = data.get(section_name)
            nested = section.get(key, data.get(name)) if isinstance(section, Mapping) else data.get(name)
            return _int_at_least(nested, getattr(d, name), 1)

        thresholds = {name: threshold(name, *src) for name, src in _THRESHOLD_SOURCES.items()}
        return cls(loop_caps=LoopCapConfig.from_mapping(data.get("loop_caps")), **flags, **thresholds)


@dataclass(frozen=True)
class IdenticalCallObservation:
    """Result of observing a tool call for loop detection."""

    notice: str | None = None
    stub: str | None = None
    kind: str | None = None
    steer: ToolGuardrailDecision | None = None


@dataclass(frozen=True)
class ToolCallSignature:
    """Stable, non-reversible identity for a tool name plus canonical args."""

    tool_name: str
    args_hash: str

    @classmethod
    def from_call(cls, tool_name: str, args: Mapping[str, Any] | None) -> ToolCallSignature:
        return cls(tool_name=tool_name, args_hash=_sha256(canonical_tool_args(args or {})))

    def to_metadata(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class ToolGuardrailDecision:
    """Decision returned by the tool-call guardrail controller."""

    action: str = "allow"
    code: str = "allow"
    message: str = ""
    tool_name: str = ""
    count: int = 0
    signature: ToolCallSignature | None = None

    @property
    def allows_execution(self) -> bool:
        return self.action in {"allow", "warn"}

    @property
    def should_halt(self) -> bool:
        return self.action in {"block", "halt"}

    def to_metadata(self) -> dict[str, Any]:
        data = asdict(self)
        if data["signature"] is None:
            del data["signature"]
        return data


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def canonical_tool_args(args: Mapping[str, Any]) -> str:
    """Return sorted compact JSON for parsed tool arguments."""
    if not isinstance(args, Mapping):
        raise TypeError(f"tool args must be a mapping, got {type(args).__name__}")
    return _canonical_json(args)


def _safe_json_loads(value: str) -> Any:
    """Safe JSON loads that returns None on failure."""
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return None


def _has_failure_marker(result: str | None) -> bool:
    """Check if result contains failure marker."""
    if not result:
        return False
    return "error" in result.lower() or "failed" in result.lower()


def _file_mutation_result_landed(tool_name: str, result: str | None) -> bool:
    """Check if a file mutation tool's result indicates success."""
    if not result:
        return False
    parsed = _safe_json_loads(result)
    if isinstance(parsed, dict):
        return parsed.get("success", False) is True
    return False


def _is_guardrail_refusal(result: str | None) -> bool:
    """Check if result is a guardrail refusal (not a real failure)."""
    if not result:
        return False
    parsed = _safe_json_loads(result)
    if isinstance(parsed, dict):
        return parsed.get("guardrail") is not None
    return False


def _is_multimodal_tool_result(result: Any) -> bool:
    """Check if result is multimodal (has content parts)."""
    if isinstance(result, dict):
        return "content" in result and isinstance(result["content"], list)
    if isinstance(result, list):
        return all(isinstance(item, dict) and "type" in item for item in result)
    return False


def _shape_failure_error(data: dict) -> bool:
    """Check if JSON object shape indicates failure."""
    return data.get("success") is False or "error" in data


def classify_tool_failure(tool_name: str, result: str | None) -> tuple[bool, str]:
    """Classify tool failure based on result."""
    if result is None or _file_mutation_result_landed(tool_name, result):
        return False, ""

    if _is_guardrail_refusal(result):
        return False, ""

    if tool_name == "terminal" or tool_name == "run_command":
        data = _safe_json_loads(result)
        exit_code = data.get("exit_code") if isinstance(data, dict) else None
        return (True, f" [exit {exit_code}]") if exit_code is not None and exit_code != 0 else (False, "")

    data = _safe_json_loads(result)
    if isinstance(data, dict):
        failed = data.get("success") is False
        if tool_name == "memory" and failed and "exceed the limit" in data.get("error", ""):
            return True, " [full]"
        err = data.get("error") or data.get("message")
        return (True, " [error]") if (err and (failed or "error" in data)) or _shape_failure_error(data) else (False, "")
    return (True, " [error]") if _has_failure_marker(result) else (False, "")


_STEER_CHANGE_COURSE = (
    "Repeating it will not change the outcome. Change your approach (different arguments or a "
    "different tool) or answer the user with what you already have."
)
_DECISION_MESSAGES: dict[str, str] = {
    "repeated_exact_failure_steer": (
        "Not run again: this is attempt {count} of the exact same {tool_name} call with identical "
        "arguments, and every run failed the same way. " + _STEER_CHANGE_COURSE
    ),
    "idempotent_no_progress_steer": (
        "Not run again: this is attempt {count} of the exact same {tool_name} call with identical "
        "arguments, and every run returned the same result (already above). " + _STEER_CHANGE_COURSE
    ),
    "repeated_successful_call_steer": (
        "Not run again: this is attempt {count} of the exact same {tool_name} call with identical "
        "arguments; it already succeeded, so the action is done and running it again would only "
        "duplicate its effect. Take the next step or answer the user."
    ),
    "same_tool_failure_halt": (
        "Stopped {tool_name}: it failed {count} times this turn. "
        "Stop retrying the same failing tool path and choose a different approach."
    ),
    "repeated_exact_failure_warning": (
        "{tool_name} has failed {count} times with identical arguments. This looks like a loop; "
        "inspect the error and change strategy instead of retrying it unchanged."
    ),
    "idempotent_no_progress_warning": (
        "{tool_name} returned the same result {count} times. Use the result already provided "
        "or change the query instead of repeating it unchanged."
    ),
    "identical_call_streak_steer": (
        "This is the {ordinal} consecutive identical call to {tool_name}: you have now made it {count} "
        "times in a row with identical arguments and it returned the same result each time. " + _STEER_CHANGE_COURSE
    ),
    "identical_cycle_steer": (
        "You have now repeated the same cycle of {period} tool calls (ending with {tool_name}) {count} "
        "times with identical arguments and identical results. " + _STEER_CHANGE_COURSE
    ),
    "loop_web_search_cap": (
        "Blocked web_search: this turn has already made {cap} web searches, the per-turn limit. "
        "This looks like a runaway search loop. Work with the results you already have and give the user your answer."
    ),
    "loop_subagent_cap": (
        "Blocked delegate_task: this turn has already spawned {count} subagents (limit {cap}). "
        "This looks like a runaway delegation loop. Finish the work with the results you have and answer the user."
    ),
}

_IDENTICAL_CALL_NOTICE = (
    "[hermes note: this is the {ordinal} consecutive identical call to "
    "{tool_name} with identical arguments returning the same result. "
    "Do not repeat it — change arguments, use a different tool, or "
    "proceed with what you have.]"
)

_IDENTICAL_CYCLE_NOTICE = (
    "[hermes note: the last {count} rounds repeated the same cycle of {period} tool calls "
    "(ending with {tool_name}) with identical arguments and identical results. "
    "Do not repeat the batch — change arguments, use a different tool, or "
    "proceed with what you have.]"
)

_IDENTICAL_SUCCESS_NOTICE = (
    "[hermes note: this is the {ordinal} consecutive call to {tool_name} with identical "
    "arguments, and each one succeeded. The action is already done — repeating it unchanged "
    "only duplicates its effect. Move on to the next step or report back.]"
)

_LOOP_CAPS: dict[str, tuple[str, str, str]] = {
    "web_search": ("max_web_searches", "_turn_web_search_count", "loop_web_search_cap"),
    "delegate_task": ("max_subagents", "_turn_subagent_count", "loop_subagent_cap"),
}


class HermesToolCallGuardrailController:
    """Per-turn controller for repeated failed/non-progressing tool calls.

    Adapts Hermes Agent's ToolCallGuardrailController for JET ENGINE.
    """

    def __init__(self, config: ToolCallGuardrailConfig | None = None, platform: str | None = None):
        self.config = config or ToolCallGuardrailConfig.from_mapping(None, platform=platform)
        self._platform = platform
        self.reset_for_turn()

    def reset_for_turn(self) -> None:
        self._exact_failure_counts: dict[ToolCallSignature, int] = {}
        self._same_tool_failure_sigs: dict[str, set[ToolCallSignature]] = {}
        self._progress_since_failure: dict[ToolCallSignature, bool] = {}
        self._no_progress: dict[ToolCallSignature, tuple[str, int]] = {}
        self._successful_streak_sig: ToolCallSignature | None = None
        self._successful_streak_result = ""
        self._successful_streak_count = 0
        self._halt_decision: ToolGuardrailDecision | None = None
        self._identical_streak_sig: ToolCallSignature | None = None
        self._identical_streak_result_hash: str = ""
        self._identical_streak_count: int = 0
        self._identical_streak_first_call_id: str = ""
        self._call_history: deque[tuple[ToolCallSignature, str, bool]] = deque(maxlen=_STALL_GUARD_CYCLE_HISTORY)
        self._persisted_result_paths: dict[str, str] = {}
        self._turn_web_search_count = 0
        self._turn_subagent_count = 0

    @property
    def halt_decision(self) -> ToolGuardrailDecision | None:
        return self._halt_decision

    def _decide(
        self, action: str, code: str, tool_name: str, count: int, signature: ToolCallSignature,
        *, message: str | None = None, **fmt: Any,
    ) -> ToolGuardrailDecision:
        if message is None:
            message = _DECISION_MESSAGES[code].format(tool_name=tool_name, count=count, **fmt)
        decision = ToolGuardrailDecision(action, code, message, tool_name, count, signature)
        if decision.should_halt:
            self._halt_decision = decision
        return decision

    def before_call(self, tool_name: str, args: Mapping[str, Any] | None) -> ToolGuardrailDecision:
        args = _coerce_args(args)
        signature = ToolCallSignature.from_call(tool_name, args)
        allow = ToolGuardrailDecision(tool_name=tool_name, signature=signature)

        if signature != self._successful_streak_sig:
            self._successful_streak_sig = None
            self._successful_streak_count = 0
        elif (
            self._tracks_successful_replay(tool_name, args)
            and self._successful_streak_count >= self.config.no_progress_block_after
        ):
            self._successful_streak_count += 1
            return self._steer("repeated_successful_call_steer", tool_name, self._successful_streak_count, signature)

        exact_count = 0 if self._progress_since_failure.get(signature) else self._exact_failure_counts.get(signature, 0)
        if exact_count >= self.config.exact_failure_block_after:
            self._exact_failure_counts[signature] = exact_count + 1
            return self._steer("repeated_exact_failure_steer", tool_name, exact_count + 1, signature)
        record = self._no_progress.get(signature) if self._is_idempotent(tool_name) else None
        if record is not None and record[1] >= self.config.no_progress_block_after:
            self._no_progress[signature] = (record[0], record[1] + 1)
            return self._steer("idempotent_no_progress_steer", tool_name, record[1] + 1, signature)
        return self._check_loop_cap(tool_name, args, signature) or allow

    def _steer(self, code: str, tool_name: str, count: int, signature: ToolCallSignature, **fmt: Any) -> ToolGuardrailDecision:
        return self._decide("steer", code, tool_name, count, signature, **fmt)

    def after_call(
        self, tool_name: str, args: Mapping[str, Any] | None, result: str | None,
        *, failed: bool | None = None,
    ) -> ToolGuardrailDecision:
        args = _coerce_args(args)
        signature = ToolCallSignature.from_call(tool_name, args)
        if failed is None:
            failed, _ = classify_tool_failure(tool_name, result)
        warnings = self.config.warnings_enabled

        if failed:
            self._successful_streak_sig = None
            self._successful_streak_count = 0
            if self._progress_since_failure.pop(signature, False):
                self._exact_failure_counts.pop(signature, None)
            exact_count = self._exact_failure_counts[signature] = self._exact_failure_counts.get(signature, 0) + 1
            failing_sigs = self._same_tool_failure_sigs.setdefault(tool_name, set())
            failing_sigs.add(signature)
            same_count = len(failing_sigs)
            self._no_progress.pop(signature, None)
            if (
                self.config.hard_stop_enabled
                and tool_name not in FAILURE_TOLERANT_TOOL_NAMES
                and same_count >= self.config.same_tool_failure_halt_after
            ):
                return self._decide("halt", "same_tool_failure_halt", tool_name, same_count, signature)
            if warnings and exact_count >= self.config.exact_failure_warn_after:
                return self._decide("warn", "repeated_exact_failure_warning", tool_name, exact_count, signature)
            if warnings and same_count >= self.config.same_tool_failure_warn_after:
                return self._decide(
                    "warn", "same_tool_failure_warning", tool_name, same_count, signature,
                    message=_tool_failure_recovery_hint(tool_name, same_count),
                )
            return ToolGuardrailDecision(tool_name=tool_name, count=exact_count, signature=signature)

        self._exact_failure_counts.pop(signature, None)
        self._same_tool_failure_sigs.pop(tool_name, None)
        if tool_name in PROGRESS_RESET_TOOL_NAMES or _file_mutation_result_landed(tool_name, result):
            self._progress_since_failure.update(dict.fromkeys(self._exact_failure_counts, True))
            self._same_tool_failure_sigs.clear()
            self._no_progress.clear()
        replay_hash = _replay_result_hash(result) if self._tracks_successful_replay(tool_name, args) else None
        if replay_hash is None:
            self._successful_streak_sig = None
            self._successful_streak_count = 0
        elif (signature, replay_hash) == (self._successful_streak_sig, self._successful_streak_result):
            self._successful_streak_count += 1
        else:
            self._successful_streak_sig, self._successful_streak_result = signature, replay_hash
            self._successful_streak_count = 1
        if not self._is_idempotent(tool_name):
            self._no_progress.pop(signature, None)
            return ToolGuardrailDecision(tool_name=tool_name, signature=signature)

        result_hash = _result_hash(result, tool_name)
        previous = self._no_progress.get(signature)
        repeat_count = previous[1] + 1 if previous is not None and previous[0] == result_hash else 1
        self._no_progress[signature] = (result_hash, repeat_count)
        if warnings and repeat_count >= self.config.no_progress_warn_after:
            return self._decide("warn", "idempotent_no_progress_warning", tool_name, repeat_count, signature)
        return ToolGuardrailDecision(tool_name=tool_name, count=repeat_count, signature=signature)

    def _is_idempotent(self, tool_name: str) -> bool:
        return tool_name in self.config.idempotent_tools

    def _tracks_successful_replay(self, tool_name: str, args: Mapping[str, Any]) -> bool:
        action = args.get("action")
        return not (
            self._is_idempotent(tool_name)
            or tool_name in FAILURE_TOLERANT_TOOL_NAMES
            or is_stall_guard_repeatable(tool_name)
            or _drives_live_ui(tool_name)
            or (isinstance(action, str) and action.strip().lower() in _READ_ONLY_ACTIONS)
        )

    def observe_call(
        self, tool_name: str, args: Mapping[str, Any] | None, result: str | None,
        *, tool_call_id: str = "", failed: bool = False,
    ) -> IdenticalCallObservation:
        is_plain_str = isinstance(result, str)
        signature = ToolCallSignature.from_call(tool_name, _coerce_args(args))
        result_hash = _result_hash(result, tool_name) if is_plain_str else ""

        if is_plain_str and (signature, result_hash) == (self._identical_streak_sig, self._identical_streak_result_hash):
            self._identical_streak_count += 1
        else:
            self._identical_streak_sig = signature if is_plain_str else None
            self._identical_streak_result_hash = result_hash
            self._identical_streak_count = 1 if is_plain_str else 0
            self._identical_streak_first_call_id = tool_call_id or ""
        count = self._identical_streak_count

        notice = kind = None
        steer = None
        if not is_stall_guard_repeatable(tool_name) and count >= STALL_GUARD_IDENTICAL_CALL_THRESHOLD:
            notice, kind = _IDENTICAL_CALL_NOTICE.format(ordinal=_ordinal(count), tool_name=tool_name), "identical_call_streak"
            if count >= self.config.no_progress_block_after:
                steer = self._steer("identical_call_streak_steer", tool_name, count, signature, ordinal=_ordinal(count))

        if is_plain_str:
            self._call_history.append((signature, result_hash, is_stall_guard_repeatable(tool_name)))
        else:
            self._call_history.clear()
        if notice is None and is_plain_str:
            cycle = self._detect_identical_cycle()
            if cycle is not None:
                period, laps = cycle
                notice, kind = _IDENTICAL_CYCLE_NOTICE.format(count=laps, period=period, tool_name=tool_name), "identical_cycle"
                if laps >= self.config.no_progress_block_after:
                    steer = self._steer("identical_cycle_steer", tool_name, laps, signature, period=period)

        success_count = self._successful_streak_count if signature == self._successful_streak_sig else 0
        if notice is None and not failed and success_count >= STALL_GUARD_IDENTICAL_CALL_THRESHOLD:
            notice = _IDENTICAL_SUCCESS_NOTICE.format(ordinal=_ordinal(success_count), tool_name=tool_name)
            kind = "identical_success_streak"

        stub = None
        if is_plain_str and count >= 2 and not failed and len(result) >= IDENTICAL_RESULT_STUB_MIN_CHARS:
            stub = self._build_result_reference_stub(tool_name, args)
        if steer is not None:
            notice = toolguard_note(steer)
        return IdenticalCallObservation(notice=notice, stub=stub, kind=kind, steer=steer)

    def _detect_identical_cycle(self) -> tuple[int, int] | None:
        history = self._call_history
        for period in range(2, _STALL_GUARD_MAX_CYCLE_PERIOD + 1):
            if len(history) < period * STALL_GUARD_IDENTICAL_CALL_THRESHOLD:
                continue
            laps = 1
            while True:
                base = len(history) - period * (laps + 1)
                if base < 0:
                    break
                lap_equal = all(
                    history[base + i][:2] == history[len(history) - period + i][:2]
                    for i in range(period)
                )
                if not lap_equal:
                    break
                laps += 1
            if laps >= STALL_GUARD_IDENTICAL_CALL_THRESHOLD:
                tail = [history[len(history) - period + i] for i in range(period)]
                if all(repeatable for _, _, repeatable in tail):
                    continue
                return period, laps
        return None

    def record_persisted_result(self, tool_call_id: str, file_path: str) -> None:
        if tool_call_id and file_path:
            self._persisted_result_paths[tool_call_id] = file_path

    def _build_result_reference_stub(self, tool_name: str, args: Mapping[str, Any] | None) -> str:
        args_preview = canonical_tool_args(_coerce_args(args))
        if len(args_preview) > _RESULT_STUB_ARGS_PREVIEW_CHARS:
            args_preview = args_preview[:_RESULT_STUB_ARGS_PREVIEW_CHARS] + "…"
        first_id = self._identical_streak_first_call_id
        ref = f" (tool_call_id {first_id})" if first_id else ""
        stub = (
            f"[hermes note: this result is byte-identical to the {tool_name} "
            f"result earlier this turn{ref}. Refer to that result; it has not "
            f"changed. Args: {args_preview}]"
        )
        spill_path = self._persisted_result_paths.get(first_id) if first_id else None
        if spill_path:
            stub += f"\n[The referenced result was persisted to: {spill_path} — page through it with read_file if you need the full content.]"
        return stub

    def _check_loop_cap(
        self, tool_name: str, args: Mapping[str, Any], signature: ToolCallSignature,
    ) -> ToolGuardrailDecision | None:
        spec = _LOOP_CAPS.get(tool_name)
        if spec is None:
            return None
        cap_field, count_attr, code = spec
        cap, count = getattr(self.config.loop_caps, cap_field), getattr(self, count_attr)
        increment = 1 if tool_name == "web_search" else (_subagent_spawn_count(args) if cap else 0)
        if increment and cap and count >= cap:
            return self._decide("block", code, tool_name, count, signature, cap=cap)
        setattr(self, count_attr, count + increment)
        return None


def toolguard_synthetic_result(decision: ToolGuardrailDecision) -> str:
    """Build a synthetic role=tool content string for a blocked or steered tool call."""
    body: dict[str, Any] = {"error": decision.message, "guardrail": decision.to_metadata()}
    if decision.action == "steer":
        body.update({"error": toolguard_note(decision), "guardrail_refusal": True})
    return json.dumps(body, ensure_ascii=False)


def append_tool_result_note(result: Any, note: str) -> Any:
    if _is_multimodal_tool_result(result):
        if isinstance(result, dict) and "content" in result:
            for part in result["content"]:
                if part.get("type") == "text":
                    part["text"] = (part.get("text", "") or "") + "\n\n" + note
                    break
        return result
    if isinstance(result, list):
        return [*result, {"type": "text", "text": note}]
    if isinstance(result, str) or result is None:
        return (result or "") + "\n\n" + note
    return result


def toolguard_note(decision: ToolGuardrailDecision) -> str:
    label = {"halt": "Tool loop hard stop", "steer": "Tool loop steer"}.get(decision.action, "Tool loop warning")
    return f"[{label}: {decision.code}; count={decision.count}; {decision.message}]"


def append_toolguard_guidance(result: Any, decision: ToolGuardrailDecision) -> Any:
    if decision.action not in {"warn", "halt"} or not decision.message:
        return result
    return append_tool_result_note(result, toolguard_note(decision))


def _tool_failure_recovery_hint(tool_name: str, count: int) -> str:
    common = (
        f"{tool_name} has failed {count} times this turn. This looks like a loop. "
        "Do not switch to text-only replies; keep using tools, but diagnose before retrying. "
        "First inspect the latest error/output and verify your assumptions. "
    )
    if tool_name in ("terminal", "run_command"):
        return common + (
            "For terminal failures, run a small diagnostic such as `pwd && ls -la` "
            "in the same tool, then try an absolute path, a simpler command, a different "
            "working directory, or a different tool such as read_file/write_file/patch."
        )
    return common + (
        "Try different arguments, a narrower query/path, an absolute path when relevant, "
        "or a different tool that can make progress. If the blocker is external, report "
        "the blocker after one diagnostic attempt instead of repeating the same failing path."
    )


def _ordinal(count: int) -> str:
    return f"{count}{'th' if 11 <= count % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(count % 10, 'th')}"


def _drives_live_ui(tool_name: str) -> bool:
    return tool_name == "computer_use" or tool_name.rpartition("__")[2].startswith("browser_")


def _coerce_args(args: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return args if isinstance(args, Mapping) else {}


def _without_execute_code_metadata(parsed: Any) -> Any:
    if not isinstance(parsed, dict):
        return parsed
    cleaned = {k: v for k, v in parsed.items() if k != "duration_seconds"}
    kernel = cleaned.get("kernel")
    if isinstance(kernel, dict):
        cleaned["kernel"] = {k: v for k, v in kernel.items() if k != "execution_count"}
    return cleaned


_IDENTIFIER_KEYS = frozenset({"id", "ids", "uuid", "guid", "url", "uri", "href", "link", "etag", "timestamp", "created", "updated"})
_IDENTIFIER_KEY_SUFFIXES = ("_id", "_ids", "_url", "_uri", "_at", "_ts", "Id", "Ids", "Url", "At")


def _is_identifier_key(key: Any) -> bool:
    return isinstance(key, str) and (key.lower() in _IDENTIFIER_KEYS or key.endswith(_IDENTIFIER_KEY_SUFFIXES))


def _without_identifiers(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_identifiers(v) for k, v in value.items() if not _is_identifier_key(k)}
    if isinstance(value, list):
        return [_without_identifiers(v) for v in value]
    return value


def _replay_result_hash(result: Any) -> str:
    parsed = result if isinstance(result, (dict, list)) else _safe_json_loads(result or "")
    if parsed is None:
        return _sha256(str(result or ""))
    return _sha256(_canonical_json(_without_identifiers(parsed)))


def _result_hash(result: str | None, tool_name: str = "") -> str:
    parsed = _safe_json_loads(result or "")
    if parsed is None:
        return _sha256(result or "")
    if tool_name == "execute_code":
        parsed = _without_execute_code_metadata(parsed)
    return _sha256(_canonical_json(parsed))


def _subagent_spawn_count(args: Mapping[str, Any]) -> int:
    if str(args.get("action") or "").strip().lower() in ("list", "steer", "stop"):
        return 0
    tasks = args.get("tasks")
    return len(tasks) if isinstance(tasks, list) and tasks else 1


_BOOL_WORDS = dict.fromkeys(("1", "true", "yes", "on", "enabled"), True) | dict.fromkeys(("0", "false", "no", "off", "disabled"), False)


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, (bool, int, float)):
        return bool(value)
    if isinstance(value, str):
        return _BOOL_WORDS.get(value.strip().lower(), default)
    return default


def _int_at_least(value: Any, default: int, minimum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= minimum else default


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


class HermesToolGuardrails:
    """Hermes-derived tool guardrails with loop detection and policy enforcement.

    Adapts Hermes Agent's tool_guardrails.py for JET ENGINE's architecture.
    """

    def __init__(self, config: ToolCallGuardrailConfig | None = None, platform: str | None = None):
        self._controller = HermesToolCallGuardrailController(config, platform)
        self._policies: list[ToolPolicy] = []
        self._default_action = "allow"

    def add_policy(self, policy: ToolPolicy) -> None:
        self._policies.append(policy)

    def remove_policy(self, name: str) -> bool:
        for i, policy in enumerate(self._policies):
            if policy.name == name:
                del self._policies[i]
                return True
        return False

    def set_default_action(self, action: str) -> None:
        self._default_action = action

    def before_call(self, tool_name: str, args: Mapping[str, Any] | None, category: str = "") -> ToolGuardrailDecision:
        """Check guardrails before tool execution."""
        # First check policies
        for policy in self._policies:
            action = _normalize_action(policy.evaluate(tool_name, args, category))
            if action != "allow":
                trace_event("guardrails.policy_match", policy=policy.name, tool=tool_name, action=action)
                return ToolGuardrailDecision(
                    action=action,
                    code=f"policy_{action}",
                    message=policy.get_block_message(tool_name, args),
                    tool_name=tool_name,
                )

        # Then check loop detection
        return self._controller.before_call(tool_name, args)

    def after_call(
        self, tool_name: str, args: Mapping[str, Any] | None, result: str | None,
        *, failed: bool | None = None,
    ) -> ToolGuardrailDecision:
        """Update guardrails after tool execution."""
        return self._controller.after_call(tool_name, args, result, failed=failed)

    def observe_call(
        self, tool_name: str, args: Mapping[str, Any] | None, result: str | None,
        *, tool_call_id: str = "", failed: bool = False,
    ) -> IdenticalCallObservation:
        """Observe a tool call for loop detection."""
        return self._controller.observe_call(tool_name, args, result, tool_call_id=tool_call_id, failed=failed)

    def reset_for_turn(self) -> None:
        """Reset guardrails for a new turn."""
        self._controller.reset_for_turn()

    async def enforce(
        self,
        tool_name: str,
        category: str,
        arguments: dict[str, Any],
        approval_callback: Callable | None = None,
    ) -> tuple[bool, str | None]:
        """Backward compatibility: enforce guardrails with optional approval callback."""
        decision = self.before_call(tool_name, arguments, category)

        if decision.action == "allow":
            return True, None

        if decision.action == "warn":
            trace_event("guardrails.warn", tool=tool_name, policy=decision.code)
            return True, None

        if decision.action in ("deny", "block"):
            trace_event("guardrails.denied", tool=tool_name, policy=decision.code)
            return False, decision.message

        if decision.action in ("require_approval", "steer"):
            if approval_callback:
                approved = await approval_callback(tool_name, arguments, decision.code)
                if approved:
                    trace_event("guardrails.approved", tool=tool_name, policy=decision.code)
                    return True, None
            trace_event("guardrails.approval_required", tool=tool_name, policy=decision.code)
            return False, decision.message

        if decision.action == "halt":
            trace_event("guardrails.halt", tool=tool_name, policy=decision.code)
            return False, decision.message

        return True, None

    @property
    def halt_decision(self) -> ToolGuardrailDecision | None:
        return self._controller.halt_decision


@dataclass
class ToolPolicy:
    """Policy for a specific tool or category."""

    name: str
    tools: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    action: str | PolicyAction = "allow"
    conditions: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.action = _normalize_action(self.action)

    def matches(self, tool_name: str, category: str = "") -> bool:
        if self.tools and tool_name not in self.tools:
            return False
        if self.categories and category not in self.categories:
            return False
        return True

    def evaluate(self, tool_name: str, arguments: dict[str, Any], category: str = "") -> str:
        if not self.matches(tool_name, category):
            return "allow"

        for key, expected in self.conditions.items():
            if key not in arguments:
                continue
            actual = arguments[key]
            if isinstance(expected, dict):
                if "equals" in expected and actual != expected["equals"]:
                    return self.action
                if "not_equals" in expected and actual == expected["not_equals"]:
                    return self.action
                if "in" in expected and actual not in expected["in"]:
                    return self.action
                if "not_in" in expected:
                    if actual in expected["not_in"]:
                        return "allow"
                    return self.action
            elif actual != expected:
                return self.action

        return self.action

    def get_block_message(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if self.action == "deny":
            return f"Tool '{tool_name}' denied by policy '{self.name}'"
        if self.action == "require_approval":
            return f"Tool '{tool_name}' requires approval by policy '{self.name}'"
        return f"Tool '{tool_name}' blocked by policy '{self.name}'"


def create_default_hermes_guardrails(platform: str | None = None) -> HermesToolGuardrails:
    """Create default Hermes-derived guardrails with common policies."""
    guardrails = HermesToolGuardrails(platform=platform)

    # Deny dangerous tools by default
    guardrails.add_policy(ToolPolicy(
        name="deny_dangerous",
        tools=["exec", "eval", "shell", "system", "subprocess"],
        action="deny",
    ))

    # Require approval for file operations
    guardrails.add_policy(ToolPolicy(
        name="approve_file_ops",
        tools=["write_file", "file_write", "file_delete", "file_move"],
        action="require_approval",
    ))

    # Require approval for network operations
    guardrails.add_policy(ToolPolicy(
        name="approve_network",
        categories=["network", "http", "api"],
        action="require_approval",
    ))

    # Require approval for command execution
    guardrails.add_policy(ToolPolicy(
        name="approve_commands",
        tools=["run_command", "terminal"],
        action="require_approval",
    ))

    guardrails.set_default_action("allow")
    return guardrails


__all__ = [
    "ToolCallGuardrailConfig",
    "LoopCapConfig",
    "ToolGuardrailDecision",
    "IdenticalCallObservation",
    "ToolCallSignature",
    "HermesToolCallGuardrailController",
    "HermesToolGuardrails",
    "ToolPolicy",
    "create_default_hermes_guardrails",
    "toolguard_synthetic_result",
    "append_toolguard_guidance",
    "classify_tool_failure",
]
