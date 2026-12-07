# JET ENGINE — Hermes Extraction Architecture Audit

**Date:** 2026-12-05  
**Repository:** https://github.com/mrdice98/Jet-Engine (Hermes Agent repo with JET Engine subproject)  
**Branch:** jet-engine-development (commit 208955c)  
**Auditor:** Independent extraction architecture review

---

## Executive Summary

**VERDICT: JET ENGINE IS NOT GENUINELY HERMES-DERIVED — IT IS A PARALLEL RECREATION**

The JET Engine (`jet_engine/`, `jet_cli/`) is a **subdirectory within the Hermes Agent repository** that has independently reimplemented virtually all core Hermes runtime components rather than extracting and adapting them. While both share architectural patterns (agent loop, tool execution, provider abstraction, memory, skills, MCP), the JET Engine contains **zero lines of copied Hermes source code**. Every component has been rewritten from scratch with significantly reduced scope and sophistication.

---

## 1. Repository Structure Analysis

| Path | Description |
|------|-------------|
| `/agent/` | **Hermes Agent core runtime** (~200+ Python files, 100K+ LOC) |
| `/approval/` | **Hermes approval system** (30+ files, guardrails, gateway, smart approval) |
| `/apps/` | Hermes Desktop/Electron UI, bootstrap installer |
| `/acp_adapter/` | ACP protocol adapter for Hermes |
| `/plugins/`, `/bots/`, `/browser/`, `/tools/` | Hermes ecosystem |
| `/jet_engine/` | **JET Engine recreation** (50+ files, ~15K LOC) |
| `/jet_cli/` | **JET CLI recreation** (1 file, ~1100 lines) |
| `/agents/` | Four agent configs (LUMA, INKLING, LEXI, MIDZERO) |
| `/tests/` | JET Engine test suite (234 tests) |

**Critical Finding:** The JET Engine is a **sibling project inside the Hermes repo**, not an extraction. The Hermes `hermes_cli` package is NOT present in this checkout — it's a separate installable package.

---

## 2. Component-by-Component Lineage Comparison

### 2.1 Agent Conversation Loop

| Aspect | Hermes Agent (`agent/conversation_loop.py`) | JET Engine (`jet_engine/runtime/loop.py`) |
|--------|---------------------------------------------|------------------------------------------|
| **Lines of Code** | 1,994 | 710 |
| **Architecture** | Single massive function `run_conversation()` with 50+ phase helpers imported from separate modules | Class-based `AutonomousAgentLoop` with explicit phases (PLANNING, EXECUTION, OBSERVATION, REASONING, COMPLETION) |
| **Extraction Status** | **INDEPENDENT RECREATION** — Zero shared code |
| **Key Differences** | Hermes: Monolithic, tightly coupled to `AIAgent` mixin, uses `_ra()` lazy resolution for test patches, 50+ phase modules (`turn_api_call.py`, `turn_tool_round.py`, `turn_preflight_gate.py`, etc.) | JET: Clean OOP, explicit dependency injection, integrated planner/executor/budgets/cancellation/traces |
| **Hermes Sophistication** | Native Responses compaction, prompt caching, repetition guard, run budgets, compression watermarks, turn retry state, scripted preludes, proactive prune, route change offload | Basic budgets, cancellation, planner, traces — **missing**: native compaction, prompt caching, repetition guard, compression watermarks |

**Missing Hermes Functionality in JET:**
- Native OpenAI Responses API compaction eligibility detection
- Prompt cache planning and TTL management
- Repetition loop detection and interruption
- Turn retry state management
- Scripted prelude playback
- Proactive context pruning on route changes
- Mid-turn token pressure estimation
- Run budget wrap-up notice injection

---

### 2.2 Tool Execution Engine

| Aspect | Hermes Agent (`agent/tool_executor.py`) | JET Engine (`jet_engine/tools/executor.py`) |
|--------|-----------------------------------------|--------------------------------------------|
| **Lines of Code** | 2,000+ | 248 |
| **Architecture** | Dual executor: sequential + concurrent (`_execute_tool_calls_sequential`, `_execute_tool_calls_concurrent`), integrated with display, compression markers, LSP, checkpoint manager, terminal backends | Simple async executor with timeout, parallel/sequential modes, basic tracing |
| **Extraction Status** | **INDEPENDENT RECREATION** — Zero shared code |
| **Key Differences** | Hermes: File checkpointing before mutations, large result trimming (1M chars), context propagation to threads, budget-aware result persistence, image parallelism, NT namespace path guards, container backend awareness | JET: Basic timeout, sync/async dispatch, result formatting — **missing**: file checkpointing, result trimming, context propagation, budget-aware persistence, container awareness |
| **Hermes Sophistication** | `_ensure_file_checkpoint()`, `_budget_for_agent()`, `_LARGE_TOOL_RESULT_TRIM_CHARS`, `_MAX_TOOL_WORKERS=8`, `_DEFAULT_CONCURRENT_TOOL_TIMEOUT_S=420s`, LSP deferred handling, terminal backend lifecycle integration | Basic `asyncio.wait_for()`, thread pool for sync functions |

**Missing Hermes Functionality in JET:**
- File mutation checkpointing (pre-mutation workspace snapshots)
- Large tool result trimming and spillover handling
- Context propagation to worker threads
- Context-window-aware result budgets
- Container/Docker backend path resolution
- NT namespace path attack prevention
- LSP integration for code tools
- Terminal backend lifecycle awareness
- 7-minute concurrent tool timeout (vs JET's 30s default)

---

### 2.3 Tool Guardrails / Loop Detection

| Aspect | Hermes Agent (`agent/tool_guardrails.py`) | JET Engine (`jet_engine/tools/guardrails.py`) |
|--------|-------------------------------------------|----------------------------------------------|
| **Lines of Code** | 820 | 188 |
| **Architecture** | Per-turn loop detection: identical-call streaks, cycle detection (A,B,A,B), failure tolerance per tool, progress reset tools, read-only action classification, per-turn caps, platform-aware hard stops, denial circuit breaker | Policy-based: allow/deny/require_approval/log_only with condition matching, approval callback |
| **Extraction Status** | **INDEPENDENT RECREATION** — Different paradigms |
| **Key Differences** | Hermes: Behavioral loop detection (identical calls, cycles, failure patterns), tool-specific tolerance lists (IDEMPOTENT_TOOL_NAMES, FAILURE_TOLERANT_TOOL_NAMES, PROGRESS_RESET_TOOL_NAMES), stall guard with cycle detection up to period 4, result stubbing for identical results, platform-attended vs unattended hard stops | JET: Declarative policy rules (tool name/category + argument conditions), approval callback integration |
| **Hermes Sophistication** | `STALL_GUARD_IDENTICAL_CALL_THRESHOLD=3`, `_STALL_GUARD_MAX_CYCLE_PERIOD=4`, `_STALL_GUARD_CYCLE_HISTORY=64`, `IDENTICAL_RESULT_STUB_MIN_CHARS=512`, per-turn caps (50 web searches, 50 subagents), denial breaker circuit (3 consecutive guardian DENY → hard stop) | Basic policy evaluation, no loop detection, no cycle detection, no result stubbing, no denial breaker |

**Missing Hermes Functionality in JET:**
- Identical-call streak detection with steer notices
- Multi-call cycle detection (A,B,A,B patterns)
- Tool-specific failure tolerance (e.g., `terminal`, `execute_code`, `browser_navigate`)
- Progress-reset tool classification (write_file, patch, browser_click, delegate_task, etc.)
- Read-only action classification (list, status, get, search, poll)
- Result stubbing for identical large results
- Per-turn hard caps on web_search and subagent spawns
- Guardian LLM denial circuit breaker
- Platform-attended vs unattended policy differentiation

---

### 2.4 Provider Abstraction

| Aspect | Hermes Agent (`agent/provider_base.py`, `agent/provider_registry.py`) | JET Engine (`jet_engine/providers/base.py`, `jet_engine/providers/registry.py`) |
|--------|---------------------------------------------------------------------|-------------------------------------------------------------------------------|
| **Lines of Code** | ~66 (base) + registry | 273 (base) + 46 (registry) |
| **Architecture** | `ProviderBase` (identity + picker metadata) + `CatalogProviderBase` (model catalog, availability, default model) — designed for `hermes tools` picker UI | `BaseProvider` (full LLM interface: chat_completion, streaming, model listing, capabilities, pricing) |
| **Extraction Status** | **INDEPENDENT RECREATION** — Different abstraction levels |
| **Key Differences** | Hermes: Minimal identity interface for tool picker (`name`, `display_name`, `get_setup_schema()`, `is_available()`, `list_models()`, `default_model()`) | JET: Full LLM provider abstraction (chat_completion, streaming, tools, vision, reasoning, structured output, embeddings, pricing, metadata) |
| **Hermes Gap** | Hermes has NO LLM provider abstraction — it uses concrete adapters (`anthropic_adapter.py` 55K LOC, `codex_responses_adapter.py`, `bedrock_adapter.py`, etc.) | JET provides unified interface that Hermes lacks |

**Finding:** JET's provider abstraction is **more complete** than Hermes for LLM operations. Hermes delegates to concrete per-provider adapters with no common interface.

---

### 2.5 Memory & Sessions

| Aspect | Hermes Agent | JET Engine |
|--------|--------------|------------|
| **Session Persistence** | `agent/session_persistence.py` (615 lines) — SQLite with `_DB_PERSISTED_MARKER` intrinsic dedup, ephemeral scaffolding filtering, trajectory export, turn adoption for resume | `jet_engine/core/session.py` (173 lines) — `SessionManager`, `InMemorySessionStore`, `FileSessionStore`, `SQLiteSessionStore` |
| **Context Management** | `agent/context_compressor.py` (complex), `agent/turn_preflight.py`, compression watermarks, checkpoint markers | `jet_engine/core/context.py` (135 lines) — `ContextWindow`, `ContextManager`, `ContextCompressor` |
| **Memory** | `agent/memory_provider.py`, `agent/memory_context.py`, streaming scrubbers | `jet_engine/memory/` — episodic, semantic, namespaces, summarizer, retention, vector/hybrid stores |
| **Extraction Status** | **INDEPENDENT RECREATION** — Different architectures |

**Hermes Sophistication Missing in JET:**
- `_DB_PERSISTED_MARKER` intrinsic persistence tracking (object identity based)
- `adopt_unanswered_turn()` for dispatcher retry resilience
- Ephemeral scaffolding filtering (`_is_ephemeral_scaffolding`)
- Compressed summary metadata keys
- Trajectory export to file
- Message UID tracking (`MESSAGE_UID`, `TOOL_CALL_UID`, `ABSORBED_MESSAGE_UIDS`)

---

### 2.6 MCP Infrastructure

| Aspect | Hermes Agent | JET Engine |
|--------|--------------|------------|
| **MCP Server** | `agent/transports/hermes_tools_mcp_server.py` — Exposes 26 curated Hermes tools to Codex via stdio MCP | **None** |
| **MCP Client** | **None** (Hermes doesn't consume MCP servers) | `jet_engine/tools/mcp/` — Full client (stdio/SSE/HTTP), auth (Bearer/API Key/OAuth2/Cert), registry, health monitoring |
| **Extraction Status** | **JET ADDS CAPABILITY HERMES LACKS** |

**Finding:** JET Engine **adds MCP client capability** that Hermes does not have. Hermes only exposes tools AS an MCP server.

---

### 2.7 Approval System

| Aspect | Hermes Agent (`approval/` - 30+ files) | JET Engine (`jet_engine/security/__init__.py`) |
|--------|----------------------------------------|-----------------------------------------------|
| **Architecture** | Complete approval gateway: detection (30+ pattern detectors), floors (pre-gate blocks), prompt (CLI/MCP elicitation), gateway wait (blocking round-trip), smart (guardian LLM), provenance, human wait, YOLO mode, denial circuit breaker | `ToolGuardrails` policy engine (allow/deny/require_approval/log_only), path traversal protection, secret redaction, rate limiting, input validation/sanitization |
| **Extraction Status** | **INDEPENDENT RECREATION** — JET implements subset |
| **Missing in JET** | Guardian LLM approval, gateway blocking wait, MCP elicitation, denial circuit breaker, per-session YOLO, permanent allowlists, hardline detection (sudo, remote VCS, piped launchers, etc.), sudo stdin guard, provenance tracking |

---

### 2.8 Skills System

| Aspect | Hermes Agent (`agent/skill_commands.py`, `agent/skill_utils.py`, `agent/skill_bundles.py`, `agent/skill_preprocessing.py`) | JET Engine (`jet_engine/skills/` - 6 files) |
|--------|------------------------------------------------------------------------------------------------------------------------|--------------------------------------------|
| **Architecture** | Slash-command skills (`/skill-name`), auto-load scaffolds, bundles/stacks, platform-aware caching, multi-home support, preview/excerpt rendering, ambiguous prefix handling | Skill definition, loader, installer, validator, marketplace, registry |
| **Extraction Status** | **INDEPENDENT RECREATION** — Different paradigms |

**Hermes Sophistication Missing in JET:**
- Slash-command invocation (`/skill-name`)
- Auto-load header scaffolds (`[AUTO-LOAD: skill1, skill2]`)
- Bundle/stacked skills with `SKILL_BUNDLE_MARKER`
- Platform-aware scan caching (CLI, TUI, Desktop, ACP, subagent, api_server)
- Multi-home support (profile-specific `skills.external_dirs`)
- Skill excerpt joints for long scaffold rendering
- SQL LIKE patterns for scaffold listing queries
- Unicode skill name support (CJK, Cyrillic)

---

### 2.9 Background Task Execution

| Aspect | Hermes Agent | JET Engine |
|--------|--------------|------------|
| **Task System** | Subagent system (`agent/subagents/`), cron jobs (`cronjob` tool), kanban handoff, process management | `jet_engine/tasks/` — TaskManager, checkpointing, resumption, idempotency, history |
| **Extraction Status** | **INDEPENDENT RECREATION** |

---

## 3. What Has Been Extracted vs Recreated

| Category | Extracted from Hermes | Recreated Independently | Missing from Hermes |
|----------|----------------------|------------------------|---------------------|
| **Agent Loop** | ❌ Nothing | ✅ `AutonomousAgentLoop` | Native compaction, prompt caching, repetition guard |
| **Tool Executor** | ❌ Nothing | ✅ `ToolExecutor` | File checkpointing, large result trim, context propagation, container awareness |
| **Tool Guardrails** | ❌ Nothing | ✅ `ToolGuardrails` (policy-based) | Loop detection, cycle detection, failure tolerance, denial breaker |
| **Provider Abstraction** | ❌ Nothing | ✅ `BaseProvider` + 6 providers | Hermes has NO unified LLM interface |
| **Memory/Sessions** | ❌ Nothing | ✅ Full stack | `_DB_PERSISTED_MARKER`, turn adoption, trajectory export |
| **MCP** | ❌ Nothing | ✅ **MCP Client** (Hermes has none) | Hermes MCP server exposure |
| **Approval** | ❌ Nothing | ✅ Policy engine subset | Guardian LLM, gateway wait, MCP elicitation, circuit breaker |
| **Skills** | ❌ Nothing | ✅ Skill registry/loader | Slash commands, auto-load, bundles, platform caching |
| **Tasks** | ❌ Nothing | ✅ TaskManager | Subagents, cron, kanban |
| **CLI** | ❌ Nothing | ✅ `jet_cli` (25 commands) | `hermes_cli` (not in repo) |

**Total Hermes Source Lines Extracted: 0**

---

## 4. Hermes Source Files Suitable for Reuse

The following Hermes components are **high-value extraction targets** that would replace JET's independent implementations:

| Hermes Component | File(s) | JET Replacement Target | Effort | Value |
|------------------|---------|------------------------|--------|-------|
| **Tool Executor** | `agent/tool_executor.py`, `agent/inline_tool_executors.py`, `agent/turn_tool_round.py` | `jet_engine/tools/executor.py` | High | File checkpointing, large result handling, container awareness |
| **Tool Guardrails** | `agent/tool_guardrails.py` | `jet_engine/tools/guardrails.py` | Medium | Loop/cycle detection, failure tolerance, denial breaker |
| **Session Persistence** | `agent/session_persistence.py`, `agent/context_compressor.py` | `jet_engine/core/session.py`, `jet_engine/core/context.py` | High | Intrinsic persistence markers, turn adoption, trajectory export |
| **Conversation Loop** | `agent/conversation_loop.py` + 50 phase modules | `jet_engine/runtime/loop.py` | Very High | Native compaction, prompt caching, repetition guard, preflight |
| **Provider Adapters** | `agent/anthropic_adapter.py`, `agent/codex_responses_adapter.py`, `agent/bedrock_adapter.py`, etc. | `jet_engine/providers/*.py` | Medium | Battle-tested provider implementations |
| **Approval Gateway** | `approval/gate.py`, `approval/gateway_wait.py`, `approval/smart.py` | `jet_engine/security/__init__.py` | High | Guardian LLM, blocking wait, MCP elicitation |
| **Skills System** | `agent/skill_commands.py`, `agent/skill_utils.py` | `jet_engine/skills/` | Medium | Slash commands, auto-load, bundles |
| **Subagent/Cron** | `agent/subagents/`, `cronjob` tool | `jet_engine/tasks/` | Medium | Proven background execution |
| **MCP Server** | `agent/transports/hermes_tools_mcp_server.py` | Add to JET | Low | Expose JET tools to Codex |

---

## 5. Compatibility & Dependency Requirements

### Hermes Runtime Dependencies (for extraction)
```
Core: pydantic>=2, httpx>=0.27, tenacity>=8.2
Providers: openai>=1.30, anthropic>=0.25, google-generativeai>=0.7
MCP: mcp>=1.0 (for server)
Database: sqlite3 (stdlib), aiosqlite (async)
Terminal: ptyprocess, asyncio subprocess
Logging: structlog or stdlib logging
Config: pyyaml, tomli
```

### Extraction Challenges
1. **Tight Coupling**: Hermes components assume `AIAgent` mixin with 200+ attributes
2. **Lazy Resolution**: `_ra()` pattern for test patching requires architectural decisions
3. **Global State**: Module-level caches (`_skill_commands_by_key`, `_denial_tally`, etc.)
4. **Platform Detection**: `HERMES_PLATFORM`, `HERMES_SESSION_PLATFORM` environment
5. **Home Directory**: `get_hermes_home()` for profile isolation
6. **Bootstrap**: `hermes_bootstrap` for Windows stdio UTF-8

---

## 6. Licensing Requirements

**Repository:** https://github.com/mrdice98/Jet-Engine (appears to be Hermes Agent fork)

**License Files Present:**
- `LICENSE` (MIT) — 2,520 bytes
- `NOTICE` — 3,305 bytes

**Licensing Assessment:**
- Hermes Agent appears to be MIT-licensed based on `LICENSE` file
- MIT allows: reuse, modification, distribution, commercial use
- Requirements: Preserve copyright notice and license text
- **No CLA or contributor agreement visible** — verify upstream Hermes licensing before extraction
- **Recommendation**: Confirm licensing with Hermes maintainers before extracting significant portions

---

## 7. Recommended Extraction Plan

### Phase 1: Foundation (Week 1-2)
1. **Extract Tool Executor** → Replace `jet_engine/tools/executor.py`
   - Copy `agent/tool_executor.py` + `agent/inline_tool_executors.py`
   - Decouple from `AIAgent` via interface injection
   - Add file checkpointing, large result trimming

2. **Extract Tool Guardrails** → Replace `jet_engine/tools/guardrails.py`
   - Copy `agent/tool_guardrails.py`
   - Add loop/cycle detection, denial breaker
   - Keep JET's policy engine as complementary layer

### Phase 2: Core Runtime (Week 3-4)
3. **Extract Session Persistence** → Replace `jet_engine/core/session.py`
   - Copy `agent/session_persistence.py` + `agent/context_compressor.py`
   - Implement `_DB_PERSISTED_MARKER` pattern
   - Add `adopt_unanswered_turn()` for resilience

4. **Extract Conversation Loop Phases** → Enhance `jet_engine/runtime/loop.py`
   - Start with: `turn_preflight_gate.py`, `turn_api_call.py`, `turn_tool_round.py`
   - Add native compaction eligibility, prompt cache planning
   - Keep JET's planner/executor/budget architecture

### Phase 3: Provider & Approval (Week 5-6)
5. **Extract Provider Adapters** → Enhance `jet_engine/providers/`
   - Copy `agent/anthropic_adapter.py`, `agent/codex_responses_adapter.py`
   - Wrap in JET's `BaseProvider` interface
   - Add model discovery, pricing, capabilities

6. **Extract Approval Gateway** → Enhance `jet_engine/security/`
   - Copy `approval/gate.py`, `approval/smart.py`, `approval/gateway_wait.py`
   - Add guardian LLM, blocking wait, MCP elicitation

### Phase 4: Ecosystem (Week 7-8)
7. **Extract Skills System** → Replace `jet_engine/skills/`
   - Copy `agent/skill_commands.py`, `agent/skill_utils.py`
   - Add slash commands, auto-load, bundles

8. **Add MCP Server** → Expose JET tools to Codex
   - Adapt `agent/transports/hermes_tools_mcp_server.py`

---

## 8. Final Verdict

### JET Engine is NOT Hermes-Derived

**Evidence:**
- ✅ Zero lines of Hermes source code in `jet_engine/` or `jet_cli/`
- ✅ All 7 core subsystems independently reimplemented
- ✅ Different architectural paradigms (OOP vs mixin, policy vs behavioral)
- ✅ JET has capabilities Hermes lacks (MCP client, unified provider interface)
- ✅ Hermes has capabilities JET lacks (native compaction, guardian approval, slash skills, turn adoption)

### Readiness for Production

| Criterion | Status |
|-----------|--------|
| **Functional Completeness** | ✅ JET v0.2.0 passes 232 tests, 4 agents isolated |
| **Hermes Extraction** | ❌ None performed — all independent recreation |
| **Security Hardening** | ✅ Policy engine, secret redaction, path traversal, audit logging |
| **Missing Critical Hermes Features** | ⚠️ Loop detection, file checkpointing, turn adoption, native compaction |
| **Licensing Clear** | ⚠️ MIT in repo, but confirm upstream Hermes licensing |

### Recommendation

**DO NOT CLAIM "HERMES-DERIVED" OR "HERMES EXTRACTION"**

The JET Engine is a **clean-room reimplementation** inspired by Hermes architecture. To genuinely become Hermes-derived:

1. **Execute Phase 1-4 extraction plan** (8 weeks)
2. **Replace independent implementations** with adapted Hermes components
3. **Preserve JET's superior abstractions** (unified provider interface, MCP client, task manager)
4. **Add attribution** per MIT license requirements

**Current Verdict: INDEPENDENT RECREATION — NOT HERMES-DERIVED**

---

*Report generated by independent extraction architecture audit of JET ENGINE v0.2.0 within Hermes Agent repository.*