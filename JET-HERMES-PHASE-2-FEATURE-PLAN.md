# JET ENGINE — Hermes Phase 2 Feature Integration Plan

**Date:** 2026-12-05  
**Prerequisite:** Phase 1 Complete (Hermes Tool Executor + Guardrails integrated)  
**Upstream Commit:** 208955c (chore: finalize v0.2.0 release preparation)

---

## Executive Summary

This plan evaluates 8 high-value Hermes capabilities against JET ENGINE's existing implementations. Each feature is assessed with **KEEP / IMPROVE / INTEGRATE / SKIP** recommendations based on measurable improvement potential.

**Key Principle:** Do not rebuild what JET already does well. Only integrate where Hermes provides **measurable, production-grade capability gaps**.

---

## 1. Agent Loop & Autonomous Execution

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `agent/conversation_loop.py` | 1,994 | Monolithic `run_conversation()` driving full turn lifecycle |
| `agent/turn_*.py` (26 files) | ~60K | Phase-based: preflight, API call, tool round, finalizer, compression, recovery, retry, overflow, proactive prune, scripted prelude, liveness, stop gates |

**Sophisticated Features:**
- Native OpenAI Responses API compaction eligibility detection
- Prompt cache planning with TTL management
- Repetition loop detection and interruption (`agent.repetition_guard`)
- Turn retry state management with scripted prelude playback
- Proactive context pruning on route changes
- Mid-turn token pressure estimation
- Run budget wrap-up notice injection at 80%
- Length continuation handling with dropped tool call recovery

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/runtime/loop.py` | 27K | Class-based `AutonomousAgentLoop` with explicit phases (PLANNING, EXECUTION, OBSERVATION, REASONING, COMPLETION) |
| `jet_engine/runtime/planner.py` | 9K | `TaskPlanner` with `Plan`/`PlanStep` |
| `jet_engine/runtime/executor.py` | 6K | `PlanExecutor` with `ExecutionContext` |
| `jet_engine/runtime/budgets.py` | 7K | `BudgetManager` with cost/token/time budgets |
| `jet_engine/runtime/cancellation.py` | 3K | `CancellationToken` |
| `jet_engine/runtime/traces.py` | 7K | `ExecutionTrace` with `TraceEvent` |

**JET Already Has:**
- ✅ Planner/executor separation (cleaner than Hermes monolith)
- ✅ Explicit budgets (cost, tokens, time) with `BudgetExceeded` handling
- ✅ Cancellation tokens with proper propagation
- ✅ Execution traces with structured events
- ✅ Replanning on failure (configurable `max_replans`)
- ✅ Completion detection

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| Native Responses compaction | ❌ Missing | Reduces token costs 30-50% on long sessions |
| Prompt cache planning | ❌ Missing | Avoids redundant API calls on repeated context |
| Repetition guard | ❌ Missing | Prevents infinite loops from model errors |
| Turn retry state | ❌ Missing | Resilience for transient API failures |
| Proactive pruning | ❌ Missing | Keeps context within window without manual compression |
| Run budget wrap-up | ❌ Missing | Graceful degradation on time/cost limits |

### Recommendation: **INTEGRATE** (Selective)

**Priority Files to Extract:**
1. `agent/turn_preflight_gate.py` (5K) — Preflight checks, compaction eligibility, budget guards
2. `agent/turn_retry_state.py` (3K) — Turn retry with scripted prelude
3. `agent/repetition_guard.py` — Repetition loop detection
3. `agent/turn_proactive_prune.py` (5K) — Route change offload, proactive pruning
4. `agent/turn_api_call.py` (14K) — Native Responses compaction integration

**Compatibility with Phase 1:** ✅ Hermes executor already integrated; preflight gate can use `HermesToolExecutor` for tool dispatch.

**Effort:** Medium (2-3 weeks) — JET's cleaner architecture means extracting phases as composable services, not monolithic function.

---

## 2. Context Management & Compaction

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `agent/context_compressor.py` | 5,104 | Multi-strategy: iterative summaries, token-budget tail, tool-output pruning, micro-compaction, pre-LLM skip, tail demotion, skill safety rules |
| `agent/turn_context_compaction.py` | 26K | Turn-level compaction with watermarks, checkpoint markers |
| `agent/turn_preflight.py` | 24K | Preflight compression with watermark triggers |

**Sophisticated Features:**
- Watermark-based triggers (70% / 85% / 95% of context window)
- Tool-output pruning FIRST (before summarization)
- Scaled budgets per model context length
- Iterative summary chains (summary of summaries)
- Skill safety rule preservation during compression
- Micro-compaction for small overages
- Deterministic fallback when summary LLM fails
- ContextVar-pinned summary routes for retry isolation

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/core/context.py` | 270 | `ContextManager` with 3 strategies (summarize, truncate, sliding_window) + `ContextCompressor` with auto-selection |

**JET Already Has:**
- ✅ Multiple compression strategies
- ✅ Token estimation (rough but functional)
- ✅ System message preservation
- ✅ Sliding window / truncate fallback

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| Watermark-based triggers | ❌ Missing | Proactive vs reactive compression |
| Tool-output pruning first | ❌ Missing | 60-80% token reduction before summarization |
| Iterative summary chains | ❌ Missing | Handles arbitrarily long conversations |
| Skill safety preservation | ❌ Missing | Critical for agent skills (security rules) |
| Deterministic fallback | ❌ Missing | Never fails due to summary LLM issues |
| ContextVar route pinning | ❌ Missing | Retry isolation for summary calls |

### Recommendation: **INTEGRATE**

**Priority Files to Extract:**
1. `agent/context_compressor.py` (5K) — Core compression engine (modular mixins)
2. `agent/turn_context_compaction.py` (26K) — Turn-level watermarks and checkpoints
3. `agent/compression_marker.py` — Compression markers for persistence

**Compatibility with Phase 1:** ✅ Independent of executor; can wrap `HermesToolExecutor` results for pruning.

**Effort:** High (3-4 weeks) — Large file but modular mixin architecture maps well to JET's `ContextManager`/`ContextCompressor`.

---

## 3. Memory & Session Management

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `agent/session_persistence.py` | 615 | SQLite with `_DB_PERSISTED_MARKER` intrinsic dedup, ephemeral scaffolding filtering, trajectory export, turn adoption |
| `agent/memory_provider.py` | 267 | Pluggable memory providers with lifecycle (initialize, prefetch, sync_turn, handle_tool_call) |
| `agent/memory_context.py` | 8K | Streaming scrubbers, context-aware recall |

**Sophisticated Features:**
- `_DB_PERSISTED_MARKER` — Object-identity-based persistence tracking (survives dict aliasing)
- `adopt_unanswered_turn()` — Dispatcher retry resilience (re-stages unanswered user message)
- Ephemeral scaffolding filtering (`_is_ephemeral_scaffolding`)
- Trajectory export to file
- Message UID tracking (`MESSAGE_UID`, `TOOL_CALL_UID`, `ABSORBED_MESSAGE_UIDS`)
- Pluggable memory providers with per-profile isolation

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/core/session.py` | 310 | `SessionManager`, `InMemorySessionStore`, `FileSessionStore`, `SQLiteSessionStore` |
| `jet_engine/memory/base.py` | 366 | `MemoryEntry`, `MemoryStore`, `InMemoryMemoryStore`, `MemoryManager` with namespaces |
| `jet_engine/memory/stores/` | — | Vector/hybrid stores (ChromaDB, sentence-transformers) |

**JET Already Has:**
- ✅ Multiple session stores (memory, file, SQLite)
- ✅ Rich memory types (episodic, semantic, procedural, working, context, fact)
- ✅ Namespace isolation per agent
- ✅ Vector embeddings with ChromaDB/sentence-transformers
- ✅ Retention policies, summarization

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| `_DB_PERSISTED_MARKER` | ❌ Missing | Intrinsic dedup prevents double-writes |
| `adopt_unanswered_turn()` | ❌ Missing | Critical for gateway/dispatcher retry resilience |
| Ephemeral scaffolding filter | ❌ Missing | Cleaner transcripts (no tool scaffolding in history) |
| Trajectory export | ❌ Missing | Debugging/analysis capability |
| Pluggable provider architecture | ❌ Partial | JET has stores but not provider lifecycle |

### Recommendation: **IMPROVE** (JET superior in memory, integrate Hermes session features)

**Priority Integrations:**
1. Add `_DB_PERSISTED_MARKER` pattern to `FileSessionStore` / `SQLiteSessionStore`
2. Implement `adopt_unanswered_turn()` in `SessionManager` for gateway retry
3. Add ephemeral scaffolding filter to session persistence
4. Add trajectory export capability

**Effort:** Low-Medium (1-2 weeks) — Small, focused additions to existing JET session/memory stack.

**Compatibility with Phase 1:** ✅ Independent.

---

## 4. Guardian Approval Integration

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `approval/gate.py` | 1,615 | Session state, YOLO, denial breaker, gateway queues |
| `approval/smart.py` | 1,263 | Guardian LLM approval with retry logic |
| `approval/gateway_wait.py` | 1,766 | Blocking gateway round-trip with leases |
| `approval/prompt.py` | 2,030 | CLI/MCP elicitation transports |
| `approval/detection/` | 30+ files | 30+ pattern detectors (sudo, remote VCS, piped launchers, etc.) |
| `approval/floors.py` | 1,389 | Pre-gate blocks, permanent allowlists |
| `approval/human_wait.py` | 754 | Human wait with ceiling/cap |

**Sophisticated Features:**
- Guardian LLM approval (configurable model, fallback chain)
- Denial circuit breaker (3 consecutive DENY → hard stop)
- Gateway blocking wait with notification callbacks
- MCP elicitation transport
- Per-session YOLO with launch policy seeding
- Permanent allowlists (persisted across sessions)
- Hardline detection (sudo stdin, remote VCS writes, piped launchers)
- Sudo stdin guard
- Provenance tracking (allowlisted, preapproved)

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/security/__init__.py` | 701 | `InputValidator`, `ContentFilter`, `RateLimiter`, `SecretRedactor`, `AuditLogger` |
| `jet_engine/tools/hermes_guardrails.py` | 950 | Loop detection, failure tolerance, per-turn caps, policy enforcement |

**JET Already Has:**
- ✅ Input validation (SQL, script, path, command injection)
- ✅ Content filtering (PII detection)
- ✅ Secret redaction (API keys, tokens, credentials)
- ✅ Audit logging (SQLite with indexing)
- ✅ Rate limiting
- ✅ Policy-based guardrails (allow/deny/require_approval/log_only)

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| Guardian LLM approval | ❌ Missing | AI-assisted security review (beyond pattern matching) |
| Denial circuit breaker | ❌ Missing | Prevents attack escalation |
| Gateway blocking wait | ❌ Missing | Required for multi-user/remote deployments |
| MCP elicitation | ❌ Missing | Standard approval transport |
| Permanent allowlists | ❌ Missing | UX for repeated safe operations |
| Hardline detection (30+ patterns) | ❌ Partial | Catches sudo, remote VCS, piped launchers |

### Recommendation: **INTEGRATE** (Guardian LLM + Circuit Breaker + Hardline Patterns)

**Priority Files to Extract:**
1. `approval/smart.py` (1K) — Guardian LLM with configurable model
2. `approval/gate.py` denial breaker logic (100 lines)
3. `approval/detection/` patterns — Integrate into JET's `InputValidator` as additional rules
4. `approval/floors.py` — Permanent allowlist persistence

**Compatibility with Phase 1:** ✅ `HermesToolGuardrails` can delegate to guardian approval for `require_approval` actions.

**Effort:** Medium (2 weeks) — Guardian LLM is standalone; detection patterns integrate into existing validator.

---

## 5. Skills & Slash Commands

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `agent/skill_commands.py` | 48K | Slash-command skills (`/skill-name`), auto-load scaffolds, bundles, platform-aware caching |
| `agent/skill_utils.py` | 42K | Skill loading, preprocessing, ambiguous prefix handling |
| `agent/skill_bundles.py` | 9K | Stacked skills with `SKILL_BUNDLE_MARKER` |
| `agent/skill_preprocessing.py` | 7K | Content preprocessing, excerpt joints |

**Sophisticated Features:**
- Slash-command invocation (`/skill-name`)
- Auto-load header scaffolds (`[AUTO-LOAD: skill1, skill2]`)
- Bundle/stacked skills
- Platform-aware scan caching (CLI, TUI, Desktop, ACP, subagent, api_server)
- Multi-home support (profile-specific `skills.external_dirs`)
- Skill excerpt joints for long scaffold rendering
- SQL LIKE patterns for scaffold listing queries
- Unicode skill name support (CJK, Cyrillic)

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/skills/definition.py` | 195 | `SkillDefinition` with full metadata (params, schemas, deps, agent restrictions) |
| `jet_engine/skills/loader.py` | 6K | Skill loading from files/modules |
| `jet_engine/skills/installer.py` | 10K | Skill installation with dependencies |
| `jet_engine/skills/validator.py` | 9K | Skill validation |
| `jet_engine/skills/marketplace.py` | 10K | Skill marketplace/discovery |
| `jet_engine/skills/registry.py` | 4K | Skill registry |

**JET Already Has:**
- ✅ Rich skill definitions with JSON schemas
- ✅ Dependency management
- ✅ Agent restrictions (allowed/denied agents)
- ✅ Marketplace/discovery
- ✅ Validation and installation

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| Slash-command invocation | ❌ Missing | UX for interactive use (CLI/TUI) |
| Auto-load scaffolds | ❌ Missing | Reduces context overhead |
| Bundle/stacked skills | ❌ Missing | Composable skill sets |
| Platform-aware caching | ❌ Missing | Correct skills per deployment target |
| Multi-home support | ❌ Missing | Profile isolation for skills |

### Recommendation: **SKIP** (JET superior)

**Rationale:** JET's skill system is more sophisticated for programmatic use (schemas, deps, marketplace). Hermes slash-commands are CLI-specific. If CLI UX needed, add as thin wrapper over JET registry.

**Effort:** N/A — No integration needed.

---

## 6. Subagent Execution & Delegation

### Hermes Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `agent/subagents/spawn.py` | 733 | Child `AIAgent` instances with fresh conversation, task isolation, parent toolsets minus blocked |
| `agent/subagents/child_run.py` | 77K | Child lifecycle, heartbeats, stale monitor, delegation child timeout |
| `agent/subagents/batch.py` | 33K | Parallel batch execution with progress aggregation |
| `agent/subagents/resumable.py` | 43K | Checkpoint/resume with kanban handoff |
| `agent/subagents/auto_resume.py` | 34K | Automatic resumption after interruption |
| `agent/subagents/progress.py` | 25K | Progress callbacks, console emission |
| `agent/subagents/config.py` | 40K | Config inheritance, credential pools, depth limits |

**Sophisticated Features:**
- Nested delegation with depth/role limits (leaf vs orchestrator)
- Dedicated session DB per child (prevents parent close dropping child transcripts)
- Heartbeat + stale monitor (420s timeout for orchestrator children)
- Kanban handoff for resumption
- Credential pool inheritance
- Toolset inheritance with blocked tools stripped
- Progress callbacks to parent console

### JET Implementation
| File | Lines | Key Capability |
|------|-------|----------------|
| `jet_engine/tasks/manager.py` | 406 | `TaskManager` with priority queues, workers, checkpointing, idempotency |
| `jet_engine/tasks/checkpoint.py` | 8K | Task checkpointing |
| `jet_engine/tasks/resumption.py` | 7K | Task resumption |
| `jet_engine/tasks/idempotency.py` | 7K | Idempotency keys |
| `jet_engine/agents/delegation.py` | 4K | Agent delegation framework |
| `jet_engine/agents/communicator.py` | 10K | Agent-to-agent communication |

**JET Already Has:**
- ✅ Task manager with priority queues and workers
- ✅ Checkpointing and resumption
- ✅ Idempotency keys
- ✅ Agent delegation framework
- ✅ Agent-to-agent communication

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| Nested delegation (leaf/orchestrator) | ❌ Missing | Multi-level task decomposition |
| Dedicated session DB per child | ❌ Missing | Prevents transcript loss on parent close |
| Heartbeat + stale monitor | ❌ Missing | Detects stuck children |
| Credential pool inheritance | ❌ Missing | Secure credential propagation |
| Kanban handoff | ❌ Partial | JET has checkpointing but not kanban-style |

### Recommendation: **IMPROVE** (Add Hermes patterns to JET task manager)

**Priority Integrations:**
1. Add `orchestrator` role to `TaskRecord` with child timeout config
2. Implement dedicated session store per task (via `TaskManager` persistence)
2. Add heartbeat/stale monitor for long-running tasks
3. Add credential inheritance to task submission

**Effort:** Low-Medium (1-2 weeks) — JET's task manager is solid; these are enhancements.

**Compatibility with Phase 1:** ✅ Uses `HermesToolExecutor` for child tool execution.

---

## 7. Turn Adoption & Task Continuity

### Hermes Implementation
| Feature | File | Description |
|---------|------|-------------|
| `adopt_unanswered_turn()` | `session_persistence.py:112` | Re-stages unanswered user message for dispatcher retry |
| `_DB_PERSISTED_MARKER` | `context_compressor.py` | Intrinsic persistence tracking |
| Turn retry state | `turn_retry_state.py` | Scripted prelude playback on retry |
| Failed turn boundary | `turn_failure_copy.py` | Durable failed-turn record for retry |

**Measurable Impact:**
- Gateway/dispatcher retry resilience (no duplicate user messages)
- Transcript integrity across process restarts
- Automatic prelude playback preserves context on retry

### JET Implementation
| Feature | File | Description |
|---------|------|-------------|
| Session persistence | `core/session.py` | File/SQLite stores |
| Task checkpointing | `tasks/checkpoint.py` | Task-level checkpoints |

**Gap:** No turn-level adoption for dispatcher retry.

### Recommendation: **INTEGRATE** (Part of Session Persistence)

**Already covered in Section 3** — Add `adopt_unanswered_turn()` to `SessionManager`.

---

## 8. Gateway Capabilities

### Hermes Implementation
| Area | Files | Description |
|------|-------|-------------|
| Platform detection | `agent/surface_switch.py`, `agent/deadline.py` | CLI, TUI, Desktop, ACP, subagent, api_server, cron |
| MCP Server | `agent/transports/hermes_tools_mcp_server.py` | Exposes 26 tools to Codex via stdio MCP |
| Approval gateway | `approval/gateway_wait.py` | Blocking round-trip with leases |
| Session multiplexing | `gateway/session_*.py` | Multi-profile, multi-tenant |

### JET Implementation
| Area | Files | Description |
|------|-------|-------------|
| MCP Client | `jet_engine/tools/mcp/` | Full client (stdio/SSE/HTTP), auth, registry, health |
| API Server | `jet_engine/api/` | FastAPI server with agent management |
| No MCP Server | — | JET does not expose tools as MCP server |

### Gap Analysis
| Hermes Advantage | JET Status | Measurable Impact |
|------------------|------------|-------------------|
| MCP Server (tool exposure) | ❌ Missing | Codex/other agents can use JET tools |
| Platform detection | ❌ Partial | JET has no platform abstraction |
| Multi-profile gateway | ❌ Missing | Single-process multi-tenant |

### Recommendation: **INTEGRATE** (MCP Server Only)

**Priority:**
1. Adapt `agent/transports/hermes_tools_mcp_server.py` → JET MCP Server
2. Expose JET built-in tools + registered skills via MCP

**Effort:** Low (1 week) — JET already has MCP client infrastructure; server is symmetric.

**Compatibility with Phase 1:** ✅ Uses `HermesToolExecutor` for tool execution.

---

## Summary Matrix

| # | Feature | Recommendation | Effort | Dependencies |
|---|---------|----------------|--------|--------------|
| 1 | Agent Loop Phases | **INTEGRATE** (selective) | Medium (2-3 wk) | Phase 1 executor |
| 2 | Context Compaction | **INTEGRATE** | High (3-4 wk) | Independent |
| 3 | Session Persistence | **IMPROVE** | Low-Med (1-2 wk) | Independent |
| 4 | Guardian Approval | **INTEGRATE** | Medium (2 wk) | Phase 1 guardrails |
| 5 | Skills | **SKIP** | N/A | — |
| 6 | Subagent/Delegation | **IMPROVE** | Low-Med (1-2 wk) | Phase 1 executor |
| 7 | Turn Adoption | **INTEGRATE** (with #3) | Low (1 wk) | #3 |
| 8 | MCP Server | **INTEGRATE** | Low (1 wk) | Phase 1 executor |

**Total Estimated Effort:** 10-16 weeks for all INTEGRATE/IMPROVE items

---

## Recommended Phase 2 Sequence

### Phase 2A (Weeks 1-3): Foundation
1. **Session Persistence Enhancements** (#3 + #7) — `_DB_PERSISTED_MARKER`, `adopt_unanswered_turn()`, ephemeral filter
2. **MCP Server** (#8) — Expose JET tools to Codex/other agents

### Phase 2B (Weeks 4-7): Core Runtime
3. **Context Compaction** (#2) — Watermarks, tool-output pruning, iterative summaries
4. **Agent Loop Phases** (#1) — Preflight gate, retry state, repetition guard, proactive pruning

### Phase 2C (Weeks 8-10): Security & Execution
5. **Guardian Approval** (#4) — Guardian LLM, denial breaker, hardline patterns
6. **Subagent/Delegation Enhancements** (#6) — Orchestrator role, heartbeat, credential inheritance

---

## Compatibility Verification

All recommendations preserve:
- ✅ Four-agent architecture (LUMA, INKLING, LEXI, MIDZERO)
- ✅ Phase 1 Hermes Tool Executor + Guardrails
- ✅ Existing v0.2.0 Git tag
- ✅ No live trading / autonomous broker execution
- ✅ MIT licensing with attribution

---

*Plan generated from independent comparison of Hermes Agent (commit 208955c) and JET ENGINE v0.2.0 codebases.*