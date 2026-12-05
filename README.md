<p align="center">
  <img src="https://raw.githubusercontent.com/jet-engine/jet-engine/main/assets/banner.png" alt="JET ENGINE" width="100%">
</p>

# JET ENGINE

**A standalone, reusable AI agent engine for independent agent projects.**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/tests-232%20passed-brightgreen.svg)]()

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
├── config/luma.yaml      # Trading configuration
├── .env                  # LUMA_OPENAI_KEY, etc.
├── data/luma/
│   ├── sessions/         # Session persistence
│   ├── memory/           # Trading facts
│   └── audit.db          # Audit log
└── workspace/            # File operations

Project INKLING/
├── jet_engine/           # Complete engine copy
├── config/inkling.yaml   # Marketing configuration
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
# config/agent.yaml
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
    config = load_config("config/agent.yaml")
    agent = Agent(config)
    
    # Run conversation
    response = await agent.run("Hello, world!")
    print(f"Agent: {response.content}")
    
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

### INKLING — Marketing Agent
- **Provider**: Anthropic (Claude 3 Opus)
- **Tools**: Content creation, social media, campaigns
- **Memory**: Brand guidelines, campaign history
- **Gateway**: Discord
- **Security**: Approval required for publishing

### LEXI — Coding Agent
- **Provider**: OpenAI (GPT-4o)
- **Tools**: Terminal, Git, file operations
- **Memory**: Code patterns, repository knowledge
- **Gateway**: GitHub
- **Security**: Workspace restrictions, approval for writes

### MIDZERO — Personal Assistant
- **Provider**: Google (Gemini Pro)
- **Tools**: Browser, computer-use, scheduling
- **Memory**: Preferences, personal facts
- **Gateway**: WhatsApp
- **Security**: Strict privacy mode, local-only

Each agent gets its own complete JET ENGINE installation.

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