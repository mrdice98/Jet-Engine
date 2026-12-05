# JET ENGINE Phase 2 Implementation Plan

## Overview

Transform JET ENGINE v0.1.0 into a production-quality autonomous agent runtime (v0.2.0) supporting four independent products:
- LUMA (Trading Intelligence)
- INKLING (Marketing Intelligence)
- LEXI (Software Engineering Intelligence)
- MIDZERO (Personal Assistant Intelligence)

## Architecture Evolution

### Current v0.1.0 Structure
```
jet_engine/
├── agent.py              # Main Agent class
├── config.py             # Configuration system
├── core/
│   ├── loop.py           # ConversationLoop
│   ├── session.py        # Session management
│   ├── context.py        # Context window management
│   ├── orchestrator.py   # Multi-agent orchestrator
│   └── turn.py           # Turn management
├── providers/            # LLM providers (OpenAI, Anthropic, Google, NVIDIA, OpenRouter)
├── tools/                # Tool registry, executor, guardrails, builtins
├── memory/               # Basic memory (conversation, fact, episodic)
├── skills/               # Skill registry, executor
├── delegation/           # Agent delegation, workflows
├── persistence/          # SQLite, file, memory backends
├── scheduler/            # Background task scheduling
├── security/             # Validation, sanitization, redaction, audit
├── credentials/          # Credential management
├── telemetry/            # Logging, tracing, health checks
├── api/                  # FastAPI server
└── browser/              # Browser automation
```

### Target v0.2.0 Structure
```
jet_engine/
├── agent.py              # Enhanced Agent with autonomous loop
├── config.py             # Extended configuration
├── runtime/              # NEW: Autonomous runtime
│   ├── loop.py           # AutonomousAgentLoop (extends ConversationLoop)
│   ├── planner.py        # Task planner
│   ├── executor.py       # Plan executor
│   ├── budgets.py        # Token/cost/iteration budgets
│   ├── cancellation.py   # Cancellation tokens
│   └── traces.py         # Execution traces
├── providers/            # Enhanced with router
│   ├── base.py           # BaseProvider
│   ├── router.py         # NEW: ProviderRouter
│   ├── fallback.py       # NEW: FallbackStrategy
│   ├── health.py         # NEW: ProviderHealthMonitor
│   ├── usage.py          # NEW: UsageTracker
│   ├── openai.py
│   ├── anthropic.py
│   ├── google.py
│   ├── nvidia.py
│   ├── openrouter.py
│   └── registry.py
├── memory/               # Enhanced persistent memory
│   ├── stores/
│   │   ├── base.py       # MemoryStore
│   │   ├── sqlite.py     # SQLiteStore
│   │   ├── vector.py     # NEW: VectorStore (ChromaDB, Qdrant)
│   │   └── hybrid.py     # NEW: HybridStore
│   ├── episodic.py       # NEW: EpisodicMemory
│   ├── semantic.py       # NEW: SemanticMemory
│   ├── namespaces.py     # NEW: NamespaceManager
│   ├── summarizer.py     # NEW: ContextSummarizer
│   └── retention.py      # NEW: RetentionPolicy
├── tools/                # Extended with MCP
│   ├── registry.py       # ToolRegistry
│   ├── executor.py       # ToolExecutor
│   ├── mcp/
│   │   ├── client.py     # NEW: MCPClient
│   │   ├── registry.py   # NEW: MCPRegistry
│   │   ├── transport.py  # NEW: MCPTransport (stdio, SSE, HTTP)
│   │   ├── auth.py       # NEW: MCPAuth
│   │   └── health.py     # NEW: MCPHealthMonitor
│   ├── builtin.py
│   ├── guardrails.py
│   └── dispatch.py
├── skills/               # Enhanced skills engine
│   ├── registry.py       # SkillRegistry
│   ├── loader.py         # NEW: SkillLoader
│   ├── installer.py      # NEW: SkillInstaller
│   ├── validator.py      # NEW: SkillValidator
│   ├── executor.py       # SkillExecutor
│   └── marketplace.py    # NEW: SkillMarketplace
├── tasks/                # NEW: Background Task Manager
│   ├── manager.py        # TaskManager
│   ├── record.py         # TaskRecord
│   ├── checkpoint.py     # CheckpointManager
│   ├── resumption.py     # ResumptionStrategy
│   ├── idempotency.py    # IdempotencyKey
│   └── history.py        # TaskHistory
├── agents/               # NEW: Agent Communication
│   ├── registry.py       # AgentRegistry
│   ├── communicator.py   # AgentCommunicator
│   ├── delegation.py     # Enhanced DelegationManager
│   ├── permissions.py    # DelegationPermissions
│   ├── loop_prevention.py # LoopPrevention
│   └── audit.py          # DelegationAudit
├── persistence/          # Existing backends
├── scheduler/            # Existing scheduler
├── security/             # Existing security
├── credentials/          # Existing credentials
├── telemetry/            # Existing telemetry
├── api/                  # Existing API
└── browser/              # Existing browser
```

## Phase 2.1: Autonomous Agent Loop

### Requirements
- User request ingestion
- Context construction
- LLM reasoning
- Task planning
- Tool selection
- Tool execution
- Result observation
- Iterative reasoning
- Completion detection
- Error recovery
- Maximum iteration limits
- Token and cost budgets
- Cancellation
- Execution traces

### Key Components

#### 1. AutonomousAgentLoop (runtime/loop.py)
Extends ConversationLoop with:
- Planning phase before execution
- Iterative reasoning with explicit phases
- Completion detection (task done vs needs clarification vs failed)
- Error recovery strategies
- Budget enforcement (tokens, cost, iterations, time)
- Cancellation support
- Detailed execution traces

#### 2. TaskPlanner (runtime/planner.py)
- Decomposes user request into subtasks
- Identifies required tools and capabilities
- Creates execution plan with dependencies
- Supports replanning on failure

#### 3. PlanExecutor (runtime/executor.py)
- Executes plan steps
- Handles tool calls and results
- Manages parallel/sequential execution
- Tracks progress and updates plan

#### 4. BudgetManager (runtime/budgets.py)
- Token budget (input + output)
- Cost budget (USD)
- Iteration budget (max turns)
- Time budget (wall clock)
- Automatic enforcement with callbacks

#### 5. CancellationToken (runtime/cancellation.py)
- Cooperative cancellation
- Checkpoints during execution
- Graceful cleanup

#### 6. ExecutionTrace (runtime/traces.py)
- Full execution history
- Per-turn details
- Tool calls and results
- Decisions and reasoning
- Exportable for debugging

### Integration Points
- Agent class gets new `run_autonomous()` method
- ConversationLoop extended, not replaced
- Existing tool, provider, memory systems reused
- CLI command: `jet-engine agent run --autonomous`

## Phase 2.2: Multi-Provider Router

### Requirements
- Provider discovery
- Model listing
- Model selection
- Streaming
- Tool calling
- Authentication
- Retry and timeout policies
- Rate-limit handling
- Provider health checks
- Fallback routing
- Usage and cost tracking

### Key Components

#### 1. ProviderRouter (providers/router.py)
- Routes requests to best available provider
- Considers model capabilities, cost, latency
- Implements fallback chains
- Load balancing across providers

#### 2. FallbackStrategy (providers/fallback.py)
- Configurable fallback rules
- Automatic failover on errors
- Circuit breaker pattern
- Health-based routing

#### 3. ProviderHealthMonitor (providers/health.py)
- Periodic health checks
- Latency tracking
- Error rate monitoring
- Automatic degradation/recovery

#### 4. UsageTracker (providers/usage.py)
- Token counting per request
- Cost calculation per model
- Per-agent usage aggregation
- Budget alerts

#### 5. Secure Credential Handling
- API keys never in logs
- Redacted in traces
- Secure storage via credentials module

### Integration Points
- ProviderRegistry extended with router
- Agent uses router instead of direct provider
- CLI: `jet-engine providers health`, `jet-engine providers usage`

## Phase 2.3: Persistent Memory Engine

### Requirements
- Short-term conversation memory
- Long-term agent memory
- Episodic memory
- Semantic retrieval
- Memory namespaces
- Memory search
- Memory update and deletion
- Context summarization
- Memory retention policies

### Key Components

#### 1. EpisodicMemory (memory/episodic.py)
- Event-based memory with timestamps
- Context-rich episodes
- Temporal queries
- Episode linking

#### 2. SemanticMemory (memory/semantic.py)
- Fact extraction from conversations
- Embedding-based retrieval
- Knowledge graph concepts
- Confidence scoring

#### 3. NamespaceManager (memory/namespaces.py)
- Per-agent isolation (LUMA, INKLING, LEXI, MIDZERO)
- Cross-agent sharing with permissions
- Namespace quotas

#### 4. ContextSummarizer (memory/summarizer.py)
- LLM-based summarization
- Incremental updates
- Token budget awareness
- Preserves key decisions

#### 5. RetentionPolicy (memory/retention.py)
- TTL-based expiration
- Importance-based retention
- Archival to cold storage
- GDPR compliance support

#### 6. VectorStore (memory/stores/vector.py)
- ChromaDB backend
- Qdrant backend
- Embedding management
- Hybrid search (keyword + vector)

#### 7. HybridStore (memory/stores/hybrid.py)
- Combines SQLite + Vector
- Automatic routing
- Consistent interface

### Integration Points
- MemoryManager extended with new stores
- Agent gets `memory` property with namespace
- CLI: `jet-engine memory search`, `jet-engine memory summarize`

## Phase 2.4: Unified Tool and MCP Registry

### Requirements
- Tool registration and discovery
- Tool schemas and validation
- Tool execution
- MCP server connections
- MCP discovery
- MCP authentication
- MCP connection health
- Tool permissions
- Execution timeouts
- Error handling
- Tool audit logs

### Key Components

#### 1. MCPClient (tools/mcp/client.py)
- MCP protocol implementation
- Multiple transport support (stdio, SSE, HTTP)
- Session management
- Capability negotiation

#### 2. MCPRegistry (tools/mcp/registry.py)
- Discovers MCP servers
- Registers MCP tools locally
- Maps MCP tools to internal tools
- Health monitoring

#### 3. MCPTransport (tools/mcp/transport.py)
- StdioTransport for local servers
- SSETransport for remote servers
- HTTPTransport for HTTP-based MCP
- Connection pooling

#### 4. MCPAuth (tools/mcp/auth.py)
- OAuth2 for remote MCP
- API key authentication
- Certificate-based auth
- Token refresh

#### 5. MCPHealthMonitor (tools/mcp/health.py)
- Connection liveness
- Tool availability
- Latency tracking
- Automatic reconnection

#### 6. ToolPermissionManager
- Per-agent tool allow/deny lists
- Approval workflows
- Audit logging for sensitive tools

### Integration Points
- ToolRegistry extended with MCP tools
- ToolExecutor handles MCP calls
- CLI: `jet-engine mcp list`, `jet-engine mcp connect`, `jet-engine tools list --mcp`

## Phase 2.5: Skills Engine

### Requirements
- Unique identifier
- Name and description
- Instructions
- Required tools
- Required permissions
- Input schema
- Output schema
- Dependencies
- Versioning
- Installation
- Enable/disable
- Agent-specific availability

### Key Components

#### 1. SkillLoader (skills/loader.py)
- Loads skills from files/directories
- Validates skill manifests
- Handles dependencies
- Hot reload support

#### 2. SkillInstaller (skills/installer.py)
- Installs skills from marketplace/local
- Manages versions
- Handles conflicts
- Transactional installs

#### 3. SkillValidator (skills/validator.py)
- Validates skill definitions
- Checks permissions
- Verifies tool availability
- Sandbox testing

#### 4. SkillMarketplace (skills/marketplace.py)
- Built-in skill catalog
- Version management
- Dependency resolution
- Security scanning

#### 5. SkillDefinition (enhanced)
- Input/output JSON schemas
- Required permissions
- Agent restrictions
- Lifecycle hooks

### Integration Points
- SkillRegistry extended
- Agent gets skill access via config
- CLI: `jet-engine skills list`, `jet-engine skills install`, `jet-engine skills enable`

## Phase 2.6: Background Task Manager

### Requirements
- Persistent task records
- Background execution
- Task status and progress
- Cancellation
- Timeouts
- Retry policies
- Checkpointing
- Safe resumption
- Task history
- Idempotency

### Key Components

#### 1. TaskManager (tasks/manager.py)
- Task lifecycle management
- Queue with priorities
- Worker pool
- Status tracking

#### 2. TaskRecord (tasks/record.py)
- Persistent task state
- Input/output serialization
- Progress events
- Metadata

#### 3. CheckpointManager (tasks/checkpoint.py)
- Periodic state snapshots
- Serializable checkpoints
- Incremental updates
- Storage abstraction

#### 4. ResumptionStrategy (tasks/resumption.py)
- Idempotent operation detection
- Side-effect analysis
- Safe replay logic
- Compensation actions

#### 5. IdempotencyKey (tasks/idempotency.py)
- Unique keys for operations
- Deduplication
- Result caching

#### 6. TaskHistory (tasks/history.py)
- Audit trail
- Query interface
- Analytics

### Integration Points
- Scheduler extended with task manager
- Agent can spawn background tasks
- CLI: `jet-engine tasks list`, `jet-engine tasks status`, `jet-engine tasks cancel`

## Phase 2.7: Agent-to-Agent Communication

### Requirements
- Agent identity
- Task delegation
- Message passing
- Shared task status
- Explicit access permissions
- Isolated memory
- Audit trail
- Delegation limits
- Loop prevention
- Human approval for sensitive operations

### Key Components

#### 1. AgentRegistry (agents/registry.py)
- Registers available agents
- Health/status monitoring
- Capability advertisement
- Discovery

#### 2. AgentCommunicator (agents/communicator.py)
- Message routing
- Protocol handling
- Serialization
- Encryption option

#### 3. DelegationManager (enhanced)
- Controlled delegation
- Permission checking
- Resource limits

#### 4. DelegationPermissions (agents/permissions.py)
- Per-agent delegation policies
- Allowed target agents
- Allowed task types
- Approval requirements

#### 5. LoopPrevention (agents/loop_prevention.py)
- Delegation graph tracking
- Cycle detection
- Depth limits
- Rate limiting

#### 6. DelegationAudit (agents/audit.py)
- Full delegation trail
- Decision logging
- Compliance reporting

### Integration Points
- DelegationManager enhanced
- Orchestrator uses communicator
- CLI: `jet-engine agents list`, `jet-engine agents delegate`

## CLI Extensions

### New Commands
```
jet-engine agent run --autonomous --config config.yaml "Task description"
jet-engine agent status --agent LUMA
jet-engine providers list
jet-engine providers models <provider>
jet-engine providers health
jet-engine providers usage --agent LUMA
jet-engine memory search --agent LUMA --query "market trends"
jet-engine memory summarize --agent LUMA --session <id>
jet-engine tools list [--mcp]
jet-engine mcp list
jet-engine mcp connect <server-url>
jet-engine mcp health
jet-engine skills list [--agent LUMA]
jet-engine skills install <skill-name>
jet-engine skills enable <skill-name> --agent LUMA
jet-engine tasks list [--agent LUMA]
jet-engine tasks status <task-id>
jet-engine tasks cancel <task-id>
jet-engine doctor
```

## Testing Strategy

### Unit Tests
- Each new module
- Edge cases and failure modes
- Mock external dependencies

### Integration Tests
- Full agent loops
- Provider failover
- Memory persistence
- MCP connections
- Skill execution
- Task resumption
- Agent delegation

### Regression Tests
- All v0.1.0 tests must pass
- Existing agent configs work
- CLI commands unchanged

### Security Tests
- Secret redaction
- Permission enforcement
- Input validation
- Audit logging

## Security Checklist

- [ ] All secrets redacted in logs/traces
- [ ] Per-agent permission enforcement
- [ ] Tool input validation
- [ ] Audit sensitive actions
- [ ] Infinite loop prevention
- [ ] Execution budgets enforced
- [ ] Approval checkpoints for mutating tools
- [ ] Paper trading default for LUMA
- [ ] No destructive operations without authorization

## Timeline Estimate

| Phase | Duration | Dependencies |
|-------|----------|--------------|
| 2.1 Autonomous Loop | 3-4 days | Core runtime |
| 2.2 Provider Router | 2-3 days | Providers |
| 2.3 Memory Engine | 3-4 days | Persistence |
| 2.4 Tool/MCP Registry | 3-4 days | Tools |
| 2.5 Skills Engine | 2-3 days | Skills |
| 2.6 Task Manager | 2-3 days | Scheduler |
| 2.7 Agent Communication | 2-3 days | Delegation |
| CLI Extensions | 1-2 days | All phases |
| Testing | 3-4 days | All phases |
| **Total** | **~23-30 days** | |

## Success Criteria

1. All four agents run autonomously on complex tasks
2. Provider failover works seamlessly
3. Memory persists across restarts with namespace isolation
4. MCP tools work alongside local tools
5. Skills install and execute with proper permissions
6. Background tasks resume safely after interruption
7. Agents delegate with proper audit trail
8. All v0.1.0 tests still pass
9. New test coverage >80%
10. Security audit passes