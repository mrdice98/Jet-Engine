# JET ENGINE Architecture

## Overview

JET ENGINE is a standalone, reusable AI agent engine designed to be cloned independently into multiple AI agent projects (LUMA, INKLING, LEXI, MIDZERO). Each project receives a complete, isolated copy of the engine with its own configuration, credentials, memory, sessions, and tools.

**Core Principle:** No centralized service. No shared runtime. Complete independence.

**Current Version:** 0.2.0 (Phase 2: Autonomous Runtime)

---

## Package Structure (v0.2.0)

```
jet_engine/
├── __init__.py              # Public exports, version
├── agent.py                 # Agent class, configuration, execution, autonomous run
├── config.py                # Configuration loading (YAML/TOML/env)
├── api/
│   ├── __init__.py          # FastAPI REST API
│   └── auth.py              # API key authentication
├── core/
│   ├── orchestrator.py      # Multi-agent orchestration + auto-discovery
│   ├── loop.py              # Conversation loop
│   ├── session.py           # Session management
│   └── context.py           # Context window management
├── providers/
│   ├── __init__.py          # Provider registry, router, health, usage
│   ├── base.py              # Base provider interface, models, messages
│   ├── router.py            # Multi-provider routing strategies
│   ├── health.py            # Provider health monitoring
│   ├── usage.py             # Usage tracking and cost analysis
│   ├── openai.py            # OpenAI provider
│   ├── anthropic.py         # Anthropic provider
│   ├── google.py            # Google Gemini provider
│   ├── nvidia.py            # NVIDIA NIM provider
│   └── openrouter.py        # OpenRouter provider
├── tools/
│   ├── __init__.py          # Tool registry, built-in tools, MCP integration
│   ├── registry.py          # Tool registration/discovery
│   ├── executor.py          # Tool execution with timeout/cancellation
│   ├── builtin.py           # Built-in tools (file, command, HTTP, etc.)
│   ├── guardrails.py        # Tool permission policies
│   ├── dispatch.py          # Tool dispatcher with middleware
│   └── mcp/
│       ├── __init__.py      # MCP client, transport, auth, registry, health
│       ├── client.py        # MCP client with capability negotiation
│       ├── transport.py     # stdio, SSE, HTTP transports
│       ├── auth.py          # Bearer, API key, OAuth2, Certificate auth
│       ├── registry.py      # MCP server registry
│       └── health.py        # MCP health monitoring
├── memory/
│   ├── __init__.py          # Memory manager, episodic, semantic, namespaces
│   ├── base.py              # Base classes: MemoryType, MemoryEntry, MemoryStore
│   ├── episodic.py          # Episodic memory with full context
│   ├── semantic.py          # Semantic/vector memory with embeddings
│   ├── namespaces.py        # Per-agent memory isolation
│   ├── summarizer.py        # Conversation/episode/fact summarization
│   ├── retention.py         # TTL-based cleanup with importance scoring
│   └── stores/
│       ├── __init__.py      # Store implementations
│       ├── vector.py        # FAISS/Chroma vector stores
│       └── hybrid.py        # Hybrid vector + keyword search
├── persistence/
│   ├── __init__.py          # Session/memory persistence (file, SQLite)
│   ├── file.py              # File-based storage
│   └── sqlite.py            # SQLite storage
├── skills/
│   ├── __init__.py          # Skills engine exports
│   ├── definition.py        # SkillDefinition, SkillParameter
│   ├── loader.py            # Load from manifests/Python files
│   ├── installer.py         # Install from local/URL/GitHub
│   ├── validator.py         # Schema validation, sandboxing
│   ├── marketplace.py       # Skill marketplace search/install
│   └── registry.py          # Skill registry and executor
├── tasks/
│   ├── __init__.py          # Background task manager exports
│   ├── record.py            # TaskRecord, TaskState, TaskPriority
│   ├── manager.py           # TaskManager with workers, queues
│   ├── checkpoint.py        # Checkpoint stores (file, SQLite)
│   ├── resumption.py        # Resumption strategies (default, idempotent, compensating)
│   ├── idempotency.py       # Idempotency keys and records
│   └── history.py           # Event-sourced task history
├── agents/
│   ├── __init__.py          # Agent communication exports
│   ├── registry.py          # Agent registry with capabilities
│   ├── communicator.py      # Typed messages, priorities, routing
│   ├── permissions.py       # Delegation permissions and policies
│   ├── loop_prevention.py   # Graph-based cycle detection
│   ├── audit.py             # Delegation audit logging
│   └── delegation.py        # DelegationManager, Workflow, WorkflowExecutor
├── security/
│   └── __init__.py          # Validation, redaction, audit, rate limiting
├── telemetry/
│   └── __init__.py          # Logging, tracing, metrics
├── runtime/
│   ├── __init__.py          # Autonomous runtime exports
│   ├── loop.py              # AutonomousAgentLoop with planning/execution
│   ├── planner.py           # TaskPlanner with LLM planning
│   ├── executor.py          # PlanExecutor with tool integration
│   ├── budgets.py           # BudgetManager (tokens, cost, duration)
│   ├── cancellation.py      # CancellationToken with propagation
│   └── traces.py            # ExecutionTrace, TraceEvent
└── gateway/
    └── __init__.py          # Messaging gateways (scaffolded)
```

---

## Core Components

### Agent (`agent.py`)

**Agent** - Main execution unit containing:
- Configuration (`AgentConfig`)
- Provider instance (lazy-initialized)
- Session (`AgentSession`)
- Tool registry reference
- Memory manager reference

**Key Methods:**
- `run(message, **kwargs)` - Execute single turn
- `run_stream(message, **kwargs)` - Stream response chunks
- `run_autonomous(task, max_iterations, max_cost_usd, max_duration_seconds, **kwargs)` - **Phase 2: Autonomous execution with planning**
- `initialize()` - Initialize provider and session
- `close()` - Cleanup provider resources

### Configuration (`config.py`)

**AgentConfig** - Complete agent configuration:
- Identity: `agent_id`, `name`, `description`
- Instructions: `system_instructions`
- Provider: `default_provider`, `default_model`, `providers` dict
- Tools: `ToolConfig` (enabled, categories, timeouts)
- Memory: `MemoryConfig` (namespace, persistence)
- Security: `SecurityConfig` (policies, approval)
- Session: `SessionConfig` (persistence, TTL)
- **Autonomous:** `AutonomousConfig` (enabled, budgets, planning, completion detection)
- Metadata: `dict` for agent-specific data

**ProviderConfig** - Per-provider settings:
- `name`, `api_key_env`, `default_model`
- `base_url`, `organization`, `timeout`, `max_retries`
- `models` - Model overrides
- `extra_headers`, `extra_body`

**Loading:** `load_config(path)` supports YAML, TOML, JSON with environment variable substitution.

### Orchestrator (`core/orchestrator.py`)

**Orchestrator** - Multi-agent coordination:
- Agent registry (`_agents: dict[agent_id, Agent]`)
- Session store (pluggable: InMemory, File, SQLite)
- Statistics tracking
- Concurrent execution support
- **Auto-discovery:** `discover_agents(agents_dir)` - Load agents from `./agents` directory

**Methods:**
- `register_agent(agent)` / `get_agent(id)` / `list_agents()`
- `run(agent_id, message, **kwargs)` - Execute with session management
- `run_stream(...)` - Streaming execution
- `create_agent(...)` - Factory for new agents
- `create_agent_from_config(path)` - Load from config file
- `discover_agents(agents_dir)` - **Phase 2: Auto-load agents from directory**
- `get_stats()` - OrchestratorStats

### Providers (`providers/`)

**BaseProvider** - Abstract interface:
- `chat_completion(request)` - Non-streaming
- `chat_completion_stream(request)` - Streaming
- `list_models()` - Model discovery
- `get_model_info(model)` - Model metadata
- `close()` - Cleanup

**Implemented Providers:**
| Provider | Class | Models | Streaming | Tools |
|----------|-------|--------|-----------|-------|
| OpenAI | OpenAIProvider | GPT-4o, GPT-4, GPT-3.5, o1 | ✅ | ✅ |
| Anthropic | AnthropicProvider | Claude 3 Opus/Sonnet/Haiku | ✅ | ✅ |
| Google | GoogleProvider | Gemini Pro/Flash | ✅ | ✅ |
| NVIDIA | NVIDIAProvider | Nemotron, Llama | ✅ | ✅ |
| OpenRouter | OpenRouterProvider | 100+ models | ✅ | ✅ |

**Phase 2: Multi-Provider Router** (`providers/router.py`):
- **ProviderRouter** - Smart routing with multiple strategies
- **Strategies:** COST_OPTIMIZED, LATENCY_OPTIMIZED, CAPABILITY_MATCH, PRIORITY_ORDER, ROUND_ROBIN
- **Fallback:** Automatic failover on errors/timeouts
- **Health Integration:** Uses ProviderHealthMonitor for routing decisions

**Phase 2: Provider Health** (`providers/health.py`):
- **ProviderHealthMonitor** - Continuous health checks
- **Health States:** HEALTHY, DEGRADED, UNHEALTHY, UNKNOWN
- **Checks:** Latency, error rate, model availability
- **Configurable intervals and thresholds**

**Phase 2: Usage Tracking** (`providers/usage.py`):
- **UsageTracker** - Token counts, costs, per-agent/provider breakdown
- **UsageRecord** - Individual request tracking
- **UsageSummary** - Aggregated statistics with time windows
- **Pricing:** Per-model input/output pricing

**Registry:** `ProviderRegistry` for dynamic registration and discovery.

### Tools (`tools/`)

**ToolRegistry** - Central tool catalog:
- Register by function (`@register_tool`) or `ToolDefinition`
- Categories: `file`, `system`, `network`, `data`, `utility`
- Enable/disable per tool
- JSON Schema generation for provider tool calling

**ToolExecutor** - Safe execution:
- Timeout enforcement (default 30s)
- Parallel (`execute_parallel`) and sequential (`execute_sequential`) modes
- Cancellation via `close()`
- Middleware support (pre/post execution hooks)

**Built-in Tools:**
| Tool | Category | Safety |
|------|----------|--------|
| `read_file` | file | Workspace boundary |
| `write_file` | file | Approval + workspace |
| `list_files` | file | Workspace boundary |
| `run_command` | system | Approval + workspace |
| `http_get` | network | URL validation |
| `http_post` | network | URL validation |
| `json_parse` | data | - |
| `json_stringify` | data | - |
| `current_time` | utility | - |
| `calculate` | utility | AST-safe eval |

**Phase 2: MCP Integration** (`tools/mcp/`):
- **MCPClient** - Full MCP protocol client with capability negotiation
- **Transports:** StdioTransport, SSETransport, HTTPTransport
- **Auth:** BearerTokenAuth, APIKeyAuth, OAuth2Auth, CertificateAuth
- **MCPRegistry** - Server registration, tool discovery, health monitoring
- **MCPHealthMonitor** - Server health with tool availability checks

**Guardrails** (`tools/guardrails.py`):
- `ToolPolicy` - allow/deny/log/require_approval per tool
- Conditions: `in`, `not_in`, `equals`, `contains`, `regex`
- Approval callback integration

### Memory (`memory/`)

**Phase 2: Complete Rewrite**

**MemoryManager** - Unified memory interface:
- `add_fact(content, tags, metadata)` - Store facts
- `add_episode(content, tags, metadata)` - Store episodes
- `add_conversation(messages, tags, metadata)` - Store conversations
- `search(query, memory_type, limit, tags)` - Unified search across types
- Namespaces via `MemoryConfig.namespace` (per-agent isolation)

**Memory Types** (`MemoryType` enum):
- `CONVERSATION` - Chat history
- `EPISODIC` - Time-ordered experiences
- `SEMANTIC` - Fact-based knowledge
- `FACT` - Structured facts

**Episodic Memory** (`episodic.py`):
- Full context episodes with metadata
- Time-based queries and retrieval
- Episode linking and relationships

**Semantic Memory** (`semantic.py`):
- Vector embeddings for similarity search
- Fact extraction and storage
- Hybrid vector + keyword search

**Namespaces** (`namespaces.py`):
- **Per-agent isolation** (e.g., `luma_trading`, `inkling_marketing`)
- Namespace-aware all operations
- Cross-namespace queries explicitly opt-in

**Summarization** (`summarizer.py`):
- **ConversationSummarizer** - Compress chat history
- **EpisodicSummarizer** - Summarize episode sequences
- **FactSummarizer** - Extract key facts
- LLM-driven with configurable prompts

**Retention** (`retention.py`):
- TTL-based automatic cleanup
- Importance scoring (0.0-1.0)
- Configurable policies per memory type

**Stores** (`stores/`):
- **InMemoryMemoryStore** - Development/testing
- **FileMemoryStore** - File-based persistence
- **SQLiteMemoryStore** - SQL persistence
- **VectorMemoryStore** - FAISS/Chroma vector storage
- **HybridMemoryStore** - Combined vector + keyword

**Persistence:** FileStore and SQLiteStore with automatic serialization.

### Sessions (`core/session.py`)

**AgentSession** - Conversation state:
- `messages: list[ChatMessage]` - Full history
- `metadata: dict` - Agent-specific data
- `created_at`, `updated_at`, `closed_at`
- Serialization for persistence

**SessionStore Interface:**
- `InMemorySessionStore` - Testing/development
- `FileSessionStore` - File-based persistence
- `SQLiteSessionStore` - SQL persistence

### Skills (`skills/`) — Phase 2

**SkillDefinition** - Complete skill metadata:
- Identity: `skill_id`, `name`, `version`
- Description, parameters (`SkillParameter`), returns
- Input/output JSON schemas
- Dependencies, required tools, permissions
- Agent allow/deny lists
- Category, tags, author, metadata

**SkillLoader** (`loader.py`):
- From `skill.json` manifests
- From Python files with `@register_skill` decorator
- Directory scanning with `load_all()`

**SkillInstaller** (`installer.py`):
- Local path installation
- GitHub repository cloning
- URL/download installation
- Version management

**SkillValidator** (`validator.py`):
- Schema validation (parameters, returns)
- Dependency resolution
- Security sandboxing checks
- Cross-agent permission validation

**SkillMarketplace** (`marketplace.py`):
- Search skills by query/category
- Install from marketplace
- Update checking

**SkillRegistry** (`registry.py`):
- `register(definition, executor)` - Register with optional executor
- `execute(skill_id, parameters, context)` - Async execution
- `list_skills(category, enabled_only)` - Filtered listing

### Tasks (`tasks/`) — Phase 2

**TaskRecord** - Persistent task representation:
- `task_id`, `agent_id`, `state`, `priority`
- `payload`, `result`, `error`
- `created_at`, `started_at`, `completed_at`
- `tags`, `metadata`
- Checkpoint references

**TaskState**: CREATED, QUEUED, RUNNING, COMPLETED, FAILED, CANCELLED

**TaskPriority**: LOW, NORMAL, HIGH, CRITICAL

**TaskManager** (`manager.py`):
- Priority-based queues (4 levels)
- Configurable worker pools
- Automatic checkpointing
- Idempotency key enforcement

**Checkpointing** (`checkpoint.py`):
- **FileCheckpointStore** - File-based
- **SQLiteCheckpointStore** - SQL-based
- Configurable intervals
- Automatic on state changes

**Resumption** (`resumption.py`):
- **DefaultResumptionHandler** - Retry from last checkpoint
- **IdempotentResumptionHandler** - Idempotency key replay
- **CompensatingResumptionHandler** - Compensating transactions

**Idempotency** (`idempotency.py`):
- **IdempotencyStore** - Key → task_id mapping
- **MemoryIdempotencyStore** - In-memory
- **IdempotencyKeyManager** - Generate/validate keys
- `@idempotent` decorator for functions

**History** (`history.py`):
- **TaskHistory** - Event-sourced audit trail
- **TaskEvent** - State changes, checkpoints, errors
- Query by task, agent, time range

### Agent Communication (`agents/`) — Phase 2

**AgentRegistry** (`registry.py`):
- **AgentInfo** - Capabilities, status, metadata
- Dynamic registration/discovery
- Capability-based routing

**AgentCommunicator** (`communicator.py`):
- **AgentMessage** - Typed messages (REQUEST, RESPONSE, NOTIFICATION, DELEGATION)
- **MessagePriority** - LOW, NORMAL, HIGH, CRITICAL
- In-memory message bus with delivery guarantees

**Permissions** (`permissions.py`):
- **DelegationPermission** - Source→target rules
- **DelegationPolicy** - Per-agent defaults
- **DelegationPermissions** - Central manager
- Approval chains, max concurrent, task type filters

**Loop Prevention** (`loop_prevention.py`):
- **LoopPrevention** - Directed graph cycle detection
- **DelegationEdge** - Track delegation chains
- Automatic rejection of circular delegations

**Audit** (`audit.py`):
- **DelegationAudit** - Persistent SQLite audit log
- **AuditEntry** - Structured event schema
- **AuditEventType** - DELEGATED, COMPLETED, FAILED, REVOKED, etc.
- Query by delegator, delegatee, time, outcome

**Delegation** (`delegation.py`):
- **DelegationManager** - Task assignment with callbacks
- **DelegationTask** - Trackable delegation with status
- **DelegationStatus** - PENDING, ACCEPTED, RUNNING, COMPLETED, FAILED
- **Workflow** - Multi-step DAG orchestration
- **WorkflowStep** - Dependencies, conditions, retries
- **WorkflowExecutor** - Execute workflows with parallelism

### Security (`security/`)

**InputValidator** - Policy-based validation:
- `SecurityPolicy.PERMISSIVE/BALANCED/STRICT`
- Custom rules with regex, length, character sets
- SQL injection, XSS, path traversal, command injection detection

**ContentFilter** - PII detection:
- SSN, credit cards, emails, phones
- Custom pattern support

**SecretRedactor** - Automatic secret removal:
- API keys, tokens, passwords, database URLs
- OpenAI/Anthropic/Google key formats
- Recursive dict/JSON redaction

**AuditLogger** - Persistent event log:
- SQLite backend with indexes
- Structured `AuditEvent` schema
- Automatic secret redaction in logged details
- Query by actor, event_type, outcome, time range

**RateLimiter** - Token bucket per key:
- Configurable window and limit
- Per-key tracking

### Autonomous Runtime (`runtime/`) — Phase 2

**AutonomousAgentLoop** (`loop.py`):
- **Planning Phase** - LLM decomposes task into steps
- **Execution Phase** - Iterative turns with tool calls
- **Completion Detection** - Automatic recognition
- **Error Recovery** - Replanning (configurable max_replans)
- **Budget Enforcement** - Tokens, cost, duration, iterations
- **Cancellation** - Graceful with cleanup
- **Execution Traces** - Full audit trail

**TaskPlanner** (`planner.py`):
- LLM-driven task decomposition
- Step dependencies and ordering
- Replanning on failures

**PlanExecutor** (`executor.py`):
- Step-by-step execution
- Tool integration
- Context management

**BudgetManager** (`budgets.py`):
- Token budgets (input/output/total)
- Cost budgets (USD)
- Duration budgets (seconds)
- Iteration limits
- Real-time enforcement with `BudgetExceeded` exception

**CancellationToken** (`cancellation.py`):
- Propagated to all sub-operations
- Cooperative cancellation
- Timeout integration

**Execution Traces** (`traces.py`):
- **ExecutionTrace** - Complete run record
- **TraceEvent** - Individual events with timestamps
- **TraceEventType** - TASK_STARTED, STEP_STARTED, TOOL_CALLED, ERROR, etc.
- Parent-child event relationships
- Duration tracking

### API (`api/`)

**FastAPI Application** with:
- Health check (public)
- Agent CRUD (auth: `agent:write`/`agent:read`)
- Agent execution (auth: `agent:execute`)
- Session management (auth: `session:write`/`session:read`)
- Configuration loading (auth: `config:write`)
- API key management (auth: `admin`)
- CORS enabled
- OpenAPI docs at `/docs`

**Authentication:**
- `X-API-Key` header
- SHA256 hashed storage
- Scope-based authorization
- Key expiration and revocation

---

## Data Flow (Phase 2: Autonomous)

```
User Request (Autonomous)
    │
    ▼
Orchestrator.run_autonomous(agent_id, task)
    │
    ├── Agent.initialize() ──► ProviderRouter.select_provider()
    │
    ▼
AutonomousAgentLoop.run(task)
    │
    ├── Planner.create_plan() ──► LLM decomposes task
    │
    ▼
For each iteration (max_iterations):
    │
    ├── Get next pending step
    │
    ▼
    For each turn (max_turns_per_iteration):
        │
        ├── Build context (Memory + Conversation)
        │
        ▼
        Provider.chat_completion() with tools
        │
        ├── Tool calls ──► ToolExecutor.execute()
        │       ├── Guardrails.check()
        │       ├── Approval callback (if required)
        │       └── Safe execution (timeout, cancellation)
        │
        ▼
        Response → Check completion → Update step status
        │
        ▼
        BudgetManager.check() → BudgetExceeded if exceeded
        │
        ▼
        CancellationToken.check() → Cancelled if requested
        │
        ▼
        TraceEvent recorded (TURN_COMPLETED, STEP_COMPLETED, etc.)
    │
    ▼
Check completion → Break if done
    │
    ▼
Error? → Replan (if enabled) → New plan → Continue
    │
    ▼
Return AutonomousLoopResult:
    - completed, completion_reason
    - total_tokens, total_cost_usd, total_duration_ms
    - full ExecutionTrace
    - final_response
```

---

## Isolation Model

Each agent installation is completely independent:

```
Project LUMA/
├── jet_engine/           # Complete engine copy
├── agents/luma/          # Agent configuration
│   └── config.yaml       # Trading config
├── .env.luma             # LUMA_OPENAI_KEY, etc.
├── data/luma/
│   ├── sessions/         # FileSessionStore
│   ├── memory/           # Memory facts (namespace: luma_trading)
│   ├── checkpoints/      # Task checkpoints
│   └── audit.db          # Audit log
└── logs/

Project INKLING/
├── jet_engine/           # Complete engine copy
├── agents/inkling/       # Agent configuration
│   └── config.yaml       # Marketing config
├── .env.inkling          # INKLING_ANTHROPIC_KEY, etc.
├── data/inkling/
│   ├── sessions/
│   ├── memory/           # Memory facts (namespace: inkling_marketing)
│   ├── checkpoints/
│   └── audit.db
└── logs/
```

**No shared state.** No cross-project contamination possible.

---

## Extension Points

1. **Custom Providers** - Implement `BaseProvider`, register via `ProviderRegistry`
2. **Custom Tools** - `@register_tool` or `ToolDefinition`, add to `ToolRegistry`
3. **Custom Guardrails** - Extend `ToolPolicy` with new conditions/actions
4. **Custom Memory** - Implement `MemoryStore` interface for vector/RAG
5. **Custom Session Stores** - Implement `SessionStore` interface
6. **MCP Servers** - Add via `mcp` module (full implementation)
7. **Skills** - Create `SkillDefinition`, register via `SkillRegistry`
8. **Custom Resumption** - Implement `ResumptionHandler` for custom strategies
9. **Gateways** - Implement `GatewayConnector` for Telegram/Discord/etc.
10. **Schedulers** - Add cron jobs via `scheduler` module (scaffolded)

---

## Security Model

- **Default deny** for sensitive operations (file write, command execution)
- **Workspace boundary** - All paths resolved relative to `workspace_root`
- **Secret redaction** - Automatic in logs, errors, API responses, audit
- **Audit trail** - Immutable SQLite log with tamper-evident structure
- **Credential isolation** - Per-agent env files, never in config files
- **API key scopes** - Principle of least privilege
- **Input validation** - STRICT policy on all external inputs
- **Path traversal protection** - Multi-layer validation
- **Delegation authorization** - Per-source/target permissions
- **Loop prevention** - Graph-based cycle detection
- **Task resumption safety** - Idempotency, compensating transactions

---

## Deployment

### Installation
```bash
# Clone into each project
git clone <jet-engine-repo> jet_engine
cd jet_engine
pip install -e .

# Or vendor directly
cp -r jet_engine /path/to/project/
```

### Configuration
```yaml
# agents/my-agent/config.yaml
agent_id: "my-agent"
name: "My Agent"
system_instructions: "You are..."
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "MY_OPENAI_KEY"
    default_model: "gpt-4o"

# Phase 2: Autonomous Runtime
autonomous:
  enabled: true
  max_iterations: 20
  max_cost_usd: 10.0
  max_duration_seconds: 300
  planning_enabled: true
  completion_detection: true
  replanning_on_failure: true
  max_replans: 3
```

### Environment
```bash
# .env
MY_OPENAI_KEY=sk-...
WORKSPACE_ROOT=/path/to/workspace
AUDIT_DB_PATH=/path/to/audit.db
```

### Running
```python
# Direct usage
from jet_engine import Agent, create_agent_config

config = create_agent_config(...)
agent = Agent(config)
response = await agent.run("Hello")

# Autonomous (Phase 2)
result = await agent.run_autonomous(
    task="Research and summarize...",
    max_iterations=10,
    max_cost_usd=5.0,
)

# API Server
from jet_engine.api import run_server
run_server(host="127.0.0.1", port=8000)
```

---

## Dependencies

**Core:**
- `pydantic` - Configuration validation
- `pydantic-settings` - Environment loading
- `pyyaml` - YAML config support
- `tomli` - TOML config support (Python <3.11)

**API:**
- `fastapi` - REST framework
- `uvicorn` - ASGI server
- `httpx` - HTTP client (testing)

**Providers:**
- `openai` - OpenAI SDK
- `anthropic` - Anthropic SDK
- `google-generativeai` - Google SDK
- `openai` (for NVIDIA/OpenRouter compatible APIs)

**Phase 2: Memory & Skills**
- `numpy` - Vector operations
- `faiss-cpu` - Vector search (optional)
- `chromadb` - Vector store (optional)

**Persistence:**
- `sqlite3` - Built-in (no extra dep)
- `aiofiles` - Async file ops (optional)

**Security:**
- `cryptography` - Key derivation (optional, for future)

**Development:**
- `pytest`, `pytest-asyncio` - Testing
- `httpx` - API testing

---

## Versioning

JET ENGINE follows semantic versioning. Each cloned copy can be independently upgraded.

**Compatibility Policy:**
- Config format: Backward compatible within major version
- API: Stable within major version
- Provider interfaces: Stable within major version
- Tool interfaces: Stable within major version

**Release History:**
- **v0.1.0** - Core engine, 4 agents, security, basic tools/memory
- **v0.2.0** - Autonomous runtime (7 subsystems), agent-to-agent, skills, tasks, MCP