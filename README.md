<p align="center">
  <img src="https://raw.githubusercontent.com/jet-engine/jet-engine/main/assets/banner.png" alt="JET ENGINE" width="100%">
</p>

# JET ENGINE

**A standalone, reusable AI agent engine for independent agent projects.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/tests-232%20passed-brightgreen.svg)]()
[![Version](https://img.shields.io/badge/version-0.2.0-blue.svg)]()

---

## Overview

JET ENGINE is a modular, production-ready AI agent engine designed to be **cloned independently** into multiple AI agent projects. Each project (LUMA, INKLING, LEXI, MIDZERO) receives its own complete copy with isolated configuration, credentials, memory, sessions, and tools.

### Key Principles

- **No centralized service** — Each agent runs its own engine instance
- **No shared runtime** — Complete isolation between projects
- **Independent installation** — `pip install -e .` works standalone
- **Provider agnostic** — OpenAI, Anthropic, Google, NVIDIA, OpenRouter
- **Security first** — Secret redaction, audit logging, approval workflows

---

## Architecture

```
Project LUMA/
├── jet_engine/           # Complete engine copy
├── agents/luma/          # Agent configuration
│   └── config.yaml       # Trading configuration
├── .env                  # LUMA_OPENAI_KEY, etc.
├── data/luma/
│   ├── sessions/         # Session persistence
│   ├── memory/           # Trading facts
│   └── audit.db          # Audit log
└── workspace/            # File operations

Project INKLING/
├── jet_engine/           # Complete engine copy
├── agents/inkling/       # Agent configuration
│   └── config.yaml       # Marketing configuration
├── .env                  # INKLING_ANTHROPIC_KEY, etc.
├── data/inkling/
│   ├── sessions/
│   ├── memory/
│   └── audit.db
└── workspace/
```

---

## Quick Start

### Prerequisites
- Python 3.11+
- pip

### Installation

```bash
# Clone into your project
git clone https://github.com/jet-engine/jet-engine.git jet_engine
cd jet_engine

# Install in development mode
pip install -e .

# Or with all optional dependencies
pip install -e ".[all]"
```

### Configuration

```yaml
# agents/my-agent/config.yaml
agent_id: "my-agent"
name: "My Agent"
system_instructions: "You are a helpful AI assistant."
default_provider: "openai"
default_model: "gpt-4o"

providers:
  openai:
    api_key_env: "OPENAI_API_KEY"
    default_model: "gpt-4o"

tools:
  enabled: true
  categories: ["file", "utility", "data"]

memory:
  namespace: "my_agent"
  persistence: "file"
  path: "data/memory"

session:
  persistence: "file"
  path: "data/sessions"
  ttl_hours: 24

security:
  policy: "balanced"
  approval_required: ["file_write", "command_run"]
  workspace_root: "./workspace"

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
OPENAI_API_KEY=sk-your-key
WORKSPACE_ROOT=./workspace
AUDIT_DB_PATH=./data/audit.db
```

### Usage

```python
import asyncio
from jet_engine import Agent, create_agent_config
from jet_engine.config import load_config

async def main():
    # Load from config file
    config = load_config("agents/my-agent/config.yaml")
    agent = Agent(config)
    
    # Run conversation
    response = await agent.run("Hello, world!")
    print(f"Agent: {response.content}")
    
    # Autonomous mode (Phase 2)
    result = await agent.run_autonomous(
        task="Research and summarize the latest AI developments",
        max_iterations=10,
        max_cost_usd=5.0,
    )
    print(f"Completed: {result.completed}")
    print(f"Total cost: ${result.total_cost_usd:.4f}")
    
    # Streaming
    async for chunk in agent.run_stream("Tell me a story"):
        print(chunk.content, end="", flush=True)
    print()
    
    await agent.close()

asyncio.run(main())
```

### API Server

```bash
# Start REST API server
jet-engine-server

# Or programmatically
from jet_engine.api import run_server
run_server(host="127.0.0.1", port=8000)
```

---

## Four Independent Agents

### LUMA — Trading Agent
- **Provider**: OpenAI (GPT-4o)
- **Tools**: Forex, crypto, stock analysis
- **Memory**: Trading patterns, risk parameters
- **Gateway**: Telegram
- **Security**: Paper trading only, manual approval
- **Config**: `agents/luma/config.yaml`

### INKLING — Marketing Agent
- **Provider**: Anthropic (Claude 3 Opus)
- **Tools**: Content creation, social media, campaigns
- **Memory**: Brand guidelines, campaign history
- **Gateway**: Discord
- **Security**: Approval required for publishing
- **Config**: `agents/inkling/config.yaml`

### LEXI — Coding Agent
- **Provider**: OpenAI (GPT-4o)
- **Tools**: Terminal, Git, file operations
- **Memory**: Code patterns, repository knowledge
- **Gateway**: GitHub
- **Security**: Workspace restrictions, approval for writes
- **Config**: `agents/lexi/config.yaml`

### MIDZERO — Personal Assistant
- **Provider**: Google (Gemini Pro)
- **Tools**: Browser, computer-use, scheduling
- **Memory**: Preferences, personal facts
- **Gateway**: WhatsApp
- **Security**: Strict privacy mode, local-only
- **Config**: `agents/midzero/config.yaml`

Each agent gets its own complete JET ENGINE installation with isolated memory, sessions, and credentials.

---

## Phase 2: Autonomous Runtime (v0.2.0)

### 2.1 Autonomous Agent Loop
- **Planning** — LLM-driven task decomposition into steps
- **Execution** — Iterative turn-based execution with tool calls
- **Completion Detection** — Automatic task completion recognition
- **Error Recovery** — Replanning on failures (configurable)
- **Budgets** — Token, cost, duration, and iteration limits
- **Cancellation** — Graceful interruption with cleanup
- **Execution Traces** — Full audit trail of every turn

### 2.2 Multi-Provider Router
- **Smart Routing** — Cost, latency, capability, priority strategies
- **Health Monitoring** — Continuous provider health checks
- **Fallback** — Automatic failover on errors
- **Usage Tracking** — Token counts, costs, per-agent/provider breakdown
- **5 Providers** — OpenAI, Anthropic, Google, NVIDIA, OpenRouter

### 2.3 Persistent Memory Engine
- **Episodic Memory** — Time-ordered experiences with full context
- **Semantic Memory** — Fact-based knowledge with vector search
- **Namespaces** — Per-agent isolation (e.g., `luma_trading`)
- **Summarization** — Conversation, episode, and fact compression
- **Retention** — TTL-based cleanup with importance scoring
- **Stores** — In-memory, file, SQLite, vector (FAISS/Chroma), hybrid

### 2.4 Unified Tool & MCP Registry
- **10 Built-in Tools** — read_file, write_file, list_files, run_command, http_get, http_post, json_parse, json_stringify, current_time, calculate
- **Categories** — file, system, network, data, utility
- **MCP Client** — stdio, SSE, HTTP transports
- **MCP Auth** — Bearer token, API key, OAuth2, Certificate
- **Health Monitoring** — Server health, tool availability
- **Permissions** — Category-based, approval workflows

### 2.5 Skills Engine
- **Definitions** — Skill metadata, parameters, schemas
- **Loader** — From manifests (skill.json) or Python decorators
- **Installer** — Local paths, GitHub, marketplace URLs
- **Validator** — Schema validation, dependency checks, sandboxing
- **Marketplace** — Search, install, update skills
- **Registry** — Execution with context, async support

### 2.6 Background Task Manager
- **Persistent Tasks** — Survive restarts with checkpointing
- **Checkpointing** — Periodic state saves (file/SQLite)
- **Resumption** — Multiple strategies (default, idempotent, compensating)
- **Idempotency** — Duplicate prevention with keys
- **History** — Event sourcing for audit and debugging
- **CLI** — List, status, cancel commands

### 2.7 Agent-to-Agent Communication
- **Registry** — Agent discovery with capabilities
- **Communicator** — Typed messages, priorities, routing
- **Permissions** — Per-source/target delegation rules
- **Loop Prevention** — Graph-based cycle detection
- **Audit** — Full delegation trail with timestamps
- **Delegation** — Task assignment with callbacks
- **Workflows** — Multi-step orchestration with DAGs

---

## Features

### Core Engine
- Agent initialization and autonomous execution
- Multi-turn conversations with context management
- Streaming responses
- Cancellation and timeouts
- Error recovery

### Provider System
- OpenAI, Anthropic, Google, NVIDIA, OpenRouter
- Provider registration and model discovery
- Model switching and streaming
- Tool calling support
- Configurable retries and timeouts

### Tool Engine
- Unified tool registry with JSON Schema
- Tool discovery and execution
- Permission enforcement and approval workflows
- Execution logs with secret redaction
- Parallel and sequential modes

### Memory Engine
- Persistent memory with namespaces
- Conversation memory and user-defined facts
- Semantic search (extensible to vector/RAG)
- SQLite and file persistence

### Security
- **Secret Redaction** — Automatic removal of API keys, tokens, passwords from logs, errors, API responses
- **Audit Logging** — Persistent SQLite audit trail with tamper-evident structure
- **Input Validation** — SQL injection, XSS, path traversal, command injection detection
- **Approval Workflows** — Human-in-the-loop for sensitive operations
- **Workspace Boundaries** — Filesystem operations restricted to project directory

### Skills & Delegation
- Skill creation, installation, and execution
- Subagent delegation with lifecycle management
- Workflow orchestration

### Scheduler
- Cron-based scheduled tasks
- Task persistence and job management

### MCP Integration
- MCP server connections
- Tool discovery and execution
- Multiple server support

---

## CLI Reference (v0.2.0)

### Agent Commands
```bash
# Run agent with message (supports autonomous mode)
jet agent run "Your task" --agent luma-trading --discover
jet agent run "Autonomous task" --agent luma-trading --discover --autonomous --max-iterations 10 --max-cost 5.0

# Show agent status
jet agent status --discover
jet agent status --agent luma-trading --discover
```

### Provider Commands
```bash
# List all providers (5 available classes)
jet providers list

# List models for a provider
jet providers models openai

# Health checks
jet providers health

# Usage and costs
jet providers usage --agent luma-trading --hours 24
```

### Memory Commands
```bash
# Search memory
jet memory search "query" --agent luma-trading --type episodic --limit 10

# Summarize
jet memory summarize --agent luma-trading --type conversation
```

### Tool Commands
```bash
# List all tools (10 built-in)
jet tools list

# Include MCP tools (when configured)
jet tools list --mcp
```

### Skill Commands
```bash
# List skills
jet skills list --category general

# Install skill
jet skills install ./my-skill --skill-id custom-skill

# Enable skill
jet skills enable skill-id --agent luma-trading
```

### MCP Commands
```bash
# List MCP servers
jet mcp list

# Connect to server
jet mcp connect my-server http://localhost:8000 --transport http

# Health check
jet mcp health
```

### Task Commands
```bash
# List background tasks
jet tasks list --agent luma-trading --state running

# Show task status
jet tasks status task-id

# Cancel task
jet tasks cancel task-id
```

### System Diagnostics
```bash
# Full system check
jet doctor --discover
```

---

## Testing

```bash
# Run all tests
python -m pytest tests/ -v

# Run specific suite
python -m pytest tests/test_agent_runtime.py -v
python -m pytest tests/test_security.py -v
python -m pytest tests/test_integration_isolation.py -v

# With coverage
python -m pytest tests/ --cov=jet_engine --cov-report=html
```

**Current Status**: 232 tests passing, 2 skipped (optional real provider connectivity)

---

## Documentation

- [Architecture](JET-ENGINE-ARCHITECTURE.md) — Package structure, data flow, extension points
- [Installation](JET-ENGINE-INSTALLATION.md) — Platform-specific setup, troubleshooting
- [Provider Guide](JET-ENGINE-PROVIDER-GUIDE.md) — Provider configuration, model selection
- [MCP Guide](JET-ENGINE-MCP-GUIDE.md) — MCP server integration
- [Security Report](JET-ENGINE-SECURITY-REPORT.md) — Threat model, controls, audit
- [Cloning Guide](JET-ENGINE-CLONING-GUIDE.md) — Independent installation for four agents
- [Phase 2 Integration Report](JET-ENGINE-PHASE-2-INTEGRATION-REPORT.md) — Complete verification results

---

## License

MIT License — see [LICENSE](LICENSE) for details.

This project incorporates code from [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research, used under MIT License. Copyright (c) 2025 Nous Research.

---

## Third-Party Licenses

See [NOTICE](NOTICE) for third-party license attributions.

---

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests: `python -m pytest tests/`
5. Submit a pull request

---

## Support

- Issues: [GitHub Issues](https://github.com/jet-engine/jet-engine/issues)
- Documentation: [Read the Docs](https://jet-engine.readthedocs.io)