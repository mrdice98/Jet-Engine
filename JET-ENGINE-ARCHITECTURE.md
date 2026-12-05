# JET ENGINE Architecture

## Overview

JET ENGINE is a standalone, reusable AI agent engine designed to be cloned independently into multiple AI agent projects (LUMA, INKLING, LEXI, MIDZERO). Each project receives a complete, isolated copy of the engine with its own configuration, credentials, memory, sessions, and tools.

**Core Principle:** No centralized service. No shared runtime. Complete independence.

---

## Package Structure

```
jet_engine/
├── __init__.py              # Public exports
├── agent.py                 # Agent class, configuration, execution
├── config.py                # Configuration loading (YAML/TOML/env)
├── api/
│   ├── __init__.py          # FastAPI REST API
│   └── auth.py              # API key authentication
├── core/
│   ├── orchestrator.py      # Multi-agent orchestration
│   ├── loop.py              # Conversation loop
│   ├── session.py           # Session management
│   └── context.py           # Context window management
├── providers/
│   ├── __init__.py          # Provider registry
│   ├── base.py              # Base provider interface
│   ├── openai.py            # OpenAI provider
│   ├── anthropic.py         # Anthropic provider
│   ├── google.py            # Google Gemini provider
│   ├── nvidia.py            # NVIDIA NIM provider
│   └── openrouter.py        # OpenRouter provider
├── tools/
│   ├── __init__.py          # Tool registry, built-in tools
│   ├── registry.py          # Tool registration/discovery
│   ├── executor.py          # Tool execution with timeout/cancellation
│   ├── builtin.py           # Built-in tools (file, command, HTTP, etc.)
│   └── guardrails.py        # Tool permission policies
├── memory/
│   ├── __init__.py          # Memory manager, fact store
│   └── vector.py            # Vector/RAG support (extensible)
├── persistence/
│   ├── __init__.py          # Session/memory persistence
│   ├── file.py              # File-based storage
│   └── sqlite.py            # SQLite storage
├── security/
│   └── __init__.py          # Validation, redaction, audit, rate limiting
├── telemetry/
│   └── __init__.py          # Logging, tracing, metrics
├── mcp/
│   └── __init__.py          # MCP client integration (scaffolded)
├── browser/
│   └── __init__.py          # Browser automation (scaffolded)
├── scheduler/
│   └── __init__.py          # Task scheduling (scaffolded)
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

**Methods:**
- `register_agent(agent)` / `get_agent(id)` / `list_agents()`
- `run(agent_id, message, **kwargs)` - Execute with session management
- `run_stream(...)` - Streaming execution
- `create_agent(...)` - Factory for new agents
- `create_agent_from_config(path)` - Load from config file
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
| OpenAI | OpenAIProvider | GPT-4o, GPT-4, GPT-3.5 | ✅ | ✅ |
| Anthropic | AnthropicProvider | Claude 3 Opus/Sonnet/Haiku | ✅ | ✅ |
| Google | GoogleProvider | Gemini Pro/Flash | ✅ | ✅ |
| NVIDIA | NVIDIAProvider | Nemotron, Llama | ✅ | ✅ |
| OpenRouter | OpenRouterProvider | 100+ models | ✅ | ✅ |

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

**Guardrails** (`tools/guardrails.py`):
- `ToolPolicy` - allow/deny/log/require_approval per tool
- Conditions: `in`, `not_in`, `equals`, `contains`, `regex`
- Approval callback integration

### Memory (`memory/`)

**MemoryManager** - Fact storage and retrieval:
- `add_fact(content, tags, metadata)` - Store facts
- `search(query, limit, tags)` - Semantic search (extensible to vector)
- `get_facts(tags)` - Tag-based retrieval
- Namespaces via `MemoryConfig.namespace`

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

## Data Flow

```
User Request
    │
    ▼
API Server (FastAPI)
    │
    ├── Auth Middleware ──► APIKeyManager.validate_key()
    │
    ▼
Orchestrator.run(agent_id, message)
    │
    ├── Get Agent ──► Agent.initialize() ──► ProviderRegistry.create_provider()
    │
    ▼
ConversationLoop.run()
    │
    ├── ContextManager.build_context_window()
    │
    ▼
Provider.chat_completion() / chat_completion_stream()
    │
    ├── Tool calls ──► ToolExecutor.execute()
    │       ├── Guardrails.check()
    │       ├── Approval callback (if required)
    │       └── Safe execution (timeout, cancellation)
    │
    ▼
Response ──► Session updated ──► SessionStore.save()
    │
    ▼
AuditLogger.log_event()
    │
    ▼
Return to User
```

---

## Isolation Model

Each agent installation is completely independent:

```
Project LUMA/
├── jet_engine/           # Complete engine copy
├── config/luma.yaml      # Trading config
├── .env.luma             # LUMA_OPENAI_KEY, etc.
├── data/luma/
│   ├── sessions/         # FileSessionStore
│   ├── memory/           # Memory facts
│   └── audit.db          # Audit log
└── logs/

Project INKLING/
├── jet_engine/           # Complete engine copy
├── config/inkling.yaml   # Marketing config
├── .env.inkling          # INKLING_ANTHROPIC_KEY, etc.
├── data/inkling/
│   ├── sessions/
│   ├── memory/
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
6. **MCP Servers** - Add via `mcp` module (scaffolded)
7. **Gateways** - Implement `GatewayConnector` for Telegram/Discord/etc.
8. **Schedulers** - Add cron jobs via `scheduler` module (scaffolded)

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
# config/agent.yaml
agent_id: "my-agent"
name: "My Agent"
system_instructions: "You are..."
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "MY_OPENAI_KEY"
    default_model: "gpt-4o"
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