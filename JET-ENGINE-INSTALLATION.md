# JET ENGINE Installation Guide

## Quick Start

### Prerequisites
- Python 3.11+
- pip
- Git (for cloning)

### Option 1: Clone and Install (Recommended)

```bash
# Clone into your project
git clone https://github.com/your-org/jet-engine.git jet_engine
cd jet_engine

# Install in development mode
pip install -e .

# Or install directly
pip install .
```

### Option 2: Vendor Copy (No Git Dependency)

```bash
# Copy the engine directly
cp -r /path/to/jet-engine/jet_engine /path/to/your/project/
cd /path/to/your/project

# Install dependencies
pip install pydantic pydantic-settings pyyaml tomli fastapi uvicorn openai anthropic google-generativeai
```

---

## Platform-Specific Instructions

### Windows (PowerShell)

```powershell
# Clone
git clone https://github.com/your-org/jet-engine.git jet_engine
cd jet_engine

# Create virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install
pip install -e .

# Verify
python -c "import jet_engine; print('JET ENGINE version:', jet_engine.__version__)"
```

### Linux/macOS

```bash
git clone https://github.com/your-org/jet-engine.git jet_engine
cd jet_engine

python3 -m venv .venv
source .venv/bin/activate

pip install -e .

python -c "import jet_engine; print('JET ENGINE version:', jet_engine.__version__)"
```

---

## Dependencies

### Core (Required)
```
pydantic>=2.0
pydantic-settings>=2.0
pyyaml>=6.0
tomli>=2.0 (Python <3.11)
```

### API Server (Required for API)
```
fastapi>=0.100
uvicorn>=0.23
httpx>=0.24
```

### Providers (Choose at least one)
```
openai>=1.0          # OpenAI, NVIDIA, OpenRouter
anthropic>=0.7       # Anthropic Claude
google-generativeai>=0.3  # Google Gemini
```

### Optional
```
aiofiles>=23.0       # Async file operations
pytest>=7.0          # Testing
pytest-asyncio>=0.21 # Async testing
```

### Install All
```bash
pip install -e ".[api,providers,dev]"
```

Or with requirements file:
```bash
pip install -r requirements.txt
```

---

## Configuration

### 1. Create Agent Configuration

**config/agent.yaml**
```yaml
agent_id: "my-agent"
name: "My Agent"
description: "Custom agent description"
system_instructions: |
  You are a helpful AI assistant.
  Follow the user's instructions carefully.
default_provider: "openai"
default_model: "gpt-4o"

providers:
  openai:
    api_key_env: "MY_OPENAI_KEY"
    default_model: "gpt-4o"
    timeout: 30
    max_retries: 3

tools:
  enabled: true
  categories: ["file", "utility", "data"]
  default_timeout: 30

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

logging:
  level: "INFO"
  format: "json"
```

### 2. Create Environment File

**.env**
```bash
# Provider API Keys
MY_OPENAI_KEY=sk-your-openai-key-here
# MY_ANTHROPIC_KEY=sk-ant-your-key
# MY_GOOGLE_KEY=your-google-key

# Workspace
WORKSPACE_ROOT=./workspace

# Audit
AUDIT_DB_PATH=./data/audit.db

# Server (if using API)
API_HOST=127.0.0.1
API_PORT=8000
```

### 3. Initialize Workspace

```bash
# Create workspace directory
mkdir -p workspace data/sessions data/memory data/audit

# Set permissions (Unix)
chmod 700 workspace data/sessions data/memory data/audit
```

---

## Running the Engine

### Direct Python Usage

```python
import asyncio
from jet_engine import Agent, create_agent_config
from jet_engine.config import load_config

async def main():
    # Option 1: Programmatic config
    config = create_agent_config(
        agent_id="test-agent",
        name="Test Agent",
        system_instructions="You are a test agent.",
        default_provider="openai",
        default_model="gpt-4o",
    )
    
    # Option 2: Load from file
    # config = load_config("config/agent.yaml")
    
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
# Using CLI (after installing)
jet server

# Or directly
python -m jet_engine.api

# Or programmatically
from jet_engine.api import run_server
run_server(host="127.0.0.1", port=8000)
```

**API Endpoints:**
- `GET /health` - Health check (public)
- `POST /agents` - Create agent (auth: `agent:write`)
- `GET /agents` - List agents (auth: `agent:read`)
- `GET /agents/{id}` - Get agent (auth: `agent:read`)
- `POST /agents/{id}/run` - Execute (auth: `agent:execute`)
- `POST /agents/{id}/run/stream` - Stream execute (auth: `agent:execute`)
- `POST /auth/keys` - Create API key (auth: `admin`)

### Generate API Key

```bash
# Via API (requires admin key)
curl -X POST http://127.0.0.1:8000/auth/keys \
  -H "X-API-Key: your-admin-key" \
  -H "Content-Type: application/json" \
  -d '{"name": "my-app", "scopes": ["agent:read", "agent:execute"]}'

# Response: {"key": "jet_xxx...", "name": "my-app", "message": "Store this key securely..."}
```

---

## Project Structure for Each Agent

```
your-agent-project/
├── jet_engine/              # Cloned engine (or pip installed)
├── config/
│   └── agent.yaml           # Agent configuration
├── .env                     # Environment variables (never commit!)
├── .env.example             # Template for environment
├── data/
│   ├── sessions/            # Session persistence
│   ├── memory/              # Memory facts
│   └── audit.db             # Audit log
├── workspace/               # File operation workspace
├── logs/                    # Application logs
├── skills/                  # Custom skills (optional)
├── mcp/                     # MCP server configs (optional)
├── main.py                  # Entry point
├── requirements.txt         # Dependencies
└── README.md                # Project docs
```

---

## Example: LUMA Trading Agent

```bash
# Create project
mkdir luma-trading && cd luma-trading

# Clone engine
git clone https://github.com/your-org/jet-engine.git jet_engine
cd jet_engine && pip install -e . && cd ..

# Config
cat > config/luma.yaml << 'EOF'
agent_id: "luma-trading"
name: "LUMA Trading Agent"
system_instructions: |
  You are LUMA, a professional trading analysis agent.
  Paper trading mode only. Never execute live trades without approval.
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "LUMA_OPENAI_KEY"
tools:
  categories: ["file", "utility", "data", "network"]
memory:
  namespace: "luma_trading"
security:
  policy: "strict"
  approval_required: ["command_run", "file_write", "http_post"]
EOF

# Environment
cat > .env << 'EOF'
LUMA_OPENAI_KEY=sk-your-key
WORKSPACE_ROOT=./workspace
AUDIT_DB_PATH=./data/audit.db
EOF

# Run
python main.py
```

---

## Verification

### Doctor Command

```bash
# Check installation health
python -c "
from jet_engine import Agent, create_agent_config
from jet_engine.config import load_config
from jet_engine.providers import get_provider_registry
print('✓ Core imports OK')

# Check providers
reg = get_provider_registry()
print(f'✓ Providers: {reg.list_providers()}')

# Check tools
from jet_engine.tools import get_tool_registry
tools = get_tool_registry().list_tools()
print(f'✓ Tools: {len(tools)} registered')

print('JET ENGINE installation verified!')
"
```

### Test Suite

```bash
# Run all tests
cd jet_engine
python -m pytest tests/ -v

# Run specific suite
python -m pytest tests/test_agent_runtime.py -v
python -m pytest tests/test_security.py -v
python -m pytest tests/test_integration_isolation.py -v
```

---

## Troubleshooting

### Common Issues

**ImportError: No module named 'jet_engine'**
```bash
# Ensure installed in current environment
pip install -e /path/to/jet_engine
# Or add to PYTHONPATH
export PYTHONPATH=/path/to/jet_engine:$PYTHONPATH
```

**Provider API Key Not Found**
```bash
# Check environment variable name matches config
# config: api_key_env: "MY_KEY"
# env: MY_KEY=sk-...
echo $MY_KEY  # Verify set
```

**Permission Denied: File Write**
```bash
# Set approval callback or workspace
from jet_engine.tools.builtin import set_approval_callback, set_workspace_root
set_approval_callback(lambda op, details: True)  # Allow all (dev only)
set_workspace_root("/allowed/path")
```

**Port Already in Use**
```bash
# Change API port
run_server(port=8001)
# Or kill existing process
lsof -ti:8000 | xargs kill -9
```

**Tests Failing**
```bash
# Ensure test dependencies installed
pip install pytest pytest-asyncio httpx

# Run with verbose output
python -m pytest tests/ -v --tb=long
```

---

## Upgrading

```bash
# If cloned via git
cd jet_engine
git pull origin main
pip install -e .

# If vendored
# Replace jet_engine/ directory with new version
# Reinstall dependencies
pip install -r requirements.txt
```

**Breaking Changes:** Check CHANGELOG.md for migration guide.

---

## Security Checklist

Before production deployment:

- [ ] All API keys in `.env` (not in config files)
- [ ] `.env` in `.gitignore`
- [ ] Workspace root set to restricted directory
- [ ] Approval callback implemented for sensitive ops
- [ ] Audit logging enabled (`AUDIT_DB_PATH` set)
- [ ] API server bound to `127.0.0.1` (not `0.0.0.0`)
- [ ] API keys generated with minimal scopes
- [ ] Rate limiting configured
- [ ] TLS termination in front of API (if exposed)
- [ ] Regular audit log review process