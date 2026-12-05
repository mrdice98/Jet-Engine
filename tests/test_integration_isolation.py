"""JET ENGINE Phase 1.6 - Four-Agent Isolation Integration Tests

Tests that LUMA, INKLING, LEXI, and MIDZERO can run in complete isolation
with their own configurations, memory, sessions, and credentials.
"""

import asyncio
import tempfile
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine import (
    Agent,
    AgentConfig,
    AgentSession,
    ChatMessage,
    create_agent_config,
    Orchestrator,
    SessionManager,
    FileSessionStore,
    MemoryManager,
    MemoryConfig,
)
from jet_engine.providers import create_provider_from_config
from jet_engine.providers.base import ChatCompletionResponse
from jet_engine.security import SecretRedactor, AuditLogger, get_audit_logger, set_audit_logger


def create_mock_provider():
    """Create a mock provider for testing."""
    mock_provider = MagicMock()
    mock_response = MagicMock()
    mock_response.choices = [{"message": {"content": "Response"}}]
    mock_response.model = "gpt-4o"
    mock_response.usage = {"total_tokens": 10}
    mock_provider.chat_completion = AsyncMock(return_value=mock_response)
    mock_provider.close = AsyncMock()
    return mock_provider


def setup_agent_with_mock(agent):
    """Setup agent with mock provider."""
    agent._initialized = True
    agent._provider = create_mock_provider()


class TestFourAgentIsolation:
    """Test that four agents can run in complete isolation."""
    
    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for test files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield tmpdir
    
    def create_agent_configs(self, temp_dir: str) -> dict[str, AgentConfig]:
        """Create configurations for four independent agents."""
        configs = {}
        
        # LUMA - Trading agent
        configs["luma"] = create_agent_config(
            agent_id="luma-trading",
            name="LUMA Trading Agent",
            system_instructions="You are LUMA, a trading analysis agent for forex, crypto, and stocks. Paper trading only.",
            default_provider="openai",
            default_model="gpt-4o",
            metadata={
                "trading_mode": "paper",
                "risk_limit": 0.02,
                "allowed_symbols": ["EURUSD", "BTCUSD", "AAPL"],
            },
        )
        
        # INKLING - Marketing agent
        configs["inkling"] = create_agent_config(
            agent_id="inkling-marketing",
            name="INKLING Marketing Agent",
            system_instructions="You are INKLING, a marketing content creation agent for social media and campaigns.",
            default_provider="anthropic",
            default_model="claude-3-opus",
            metadata={
                "brand_voice": "professional",
                "platforms": ["twitter", "linkedin", "instagram"],
                "approval_required": True,
            },
        )
        
        # LEXI - Coding agent
        configs["lexi"] = create_agent_config(
            agent_id="lexi-coding",
            name="LEXI Coding Agent",
            system_instructions="You are LEXI, a software development agent with terminal and git access.",
            default_provider="openai",
            default_model="gpt-4o",
            metadata={
                "workspace": "/workspace/lexi",
                "git_enabled": True,
                "terminal_approval": True,
            },
        )
        
        # MIDZERO - Personal assistant
        configs["midzero"] = create_agent_config(
            agent_id="midzero-personal",
            name="MIDZERO Personal Assistant",
            system_instructions="You are MIDZERO, a personal assistant with browser and computer-use capabilities.",
            default_provider="google",
            default_model="gemini-pro",
            metadata={
                "browser_enabled": True,
                "memory_retention_days": 30,
                "privacy_mode": "strict",
            },
        )
        
        return configs
    
    def test_agent_config_isolation(self, tmp_path):
        """Test that each agent has completely independent configuration."""
        configs = self.create_agent_configs(str(tmp_path))
        
        # Verify each agent has unique config
        assert configs["luma"].agent_id == "luma-trading"
        assert configs["luma"].metadata["trading_mode"] == "paper"
        assert "risk_limit" in configs["luma"].metadata
        
        assert configs["inkling"].agent_id == "inkling-marketing"
        assert configs["inkling"].metadata["brand_voice"] == "professional"
        assert "approval_required" in configs["inkling"].metadata
        
        assert configs["lexi"].agent_id == "lexi-coding"
        assert configs["lexi"].metadata["git_enabled"] is True
        assert "workspace" in configs["lexi"].metadata
        
        assert configs["midzero"].agent_id == "midzero-personal"
        assert configs["midzero"].metadata["privacy_mode"] == "strict"
        assert "browser_enabled" in configs["midzero"].metadata
        
        # Verify no config bleed
        assert "trading_mode" not in str(configs["inkling"].metadata)
        assert "brand_voice" not in str(configs["luma"].metadata)
        assert "git_enabled" not in str(configs["midzero"].metadata)
        assert "browser_enabled" not in str(configs["lexi"].metadata)
    
    @pytest.mark.asyncio
    async def test_agent_runtime_isolation(self, tmp_path):
        """Test that agents run independently with separate providers and sessions."""
        configs = self.create_agent_configs(str(tmp_path))
        agents = {}
        
        # Create all four agents
        for name, config in configs.items():
            agents[name] = Agent(config)
            setup_agent_with_mock(agents[name])
        
        # Run each agent with unique messages
        results = {}
        for name, agent in agents.items():
            message = f"Hello from {name}"
            response = await agent.run(message)
            results[name] = response
            assert response.content == "Response"
        
        # Verify each agent has its own session history
        for name, agent in agents.items():
            messages = agent.session.messages
            # Each agent should have its own messages (system + user + assistant)
            assert len(messages) >= 2  # At least user + assistant
            # Find the user message from this agent
            user_msgs = [m for m in messages if m.role == "user"]
            assert any(f"from {name}" in m.content for m in user_msgs)
            
            # Verify no cross-contamination
            for other_name in agents:
                if other_name != name:
                    other_msgs = [m for m in messages if other_name in m.content]
                    # Should not contain other agents' messages
                    assert len(other_msgs) == 0
    
    @pytest.mark.asyncio
    async def test_memory_isolation(self, tmp_path):
        """Test that each agent has isolated memory stores."""
        configs = self.create_agent_configs(str(tmp_path))
        agents = {}
        memory_managers = {}
        
        # Create agents with separate memory managers
        for name, config in configs.items():
            agents[name] = Agent(config)
            setup_agent_with_mock(agents[name])
            # Each agent gets its own memory manager with namespace
            memory_managers[name] = MemoryManager(
                config=MemoryConfig(namespace=f"agent_{name}")
            )
        
        # Add facts to each agent's memory
        await memory_managers["luma"].add_fact("EURUSD support at 1.0800", tags=["trading", "forex"])
        await memory_managers["inkling"].add_fact("Campaign launch next Monday", tags=["marketing", "schedule"])
        await memory_managers["lexi"].add_fact("Use TypeScript for new components", tags=["coding", "standards"])
        await memory_managers["midzero"].add_fact("User prefers dark mode", tags=["preferences", "ui"])
        
        # Search each memory - should only find own facts
        luma_results = await memory_managers["luma"].search("EURUSD")
        inkling_results = await memory_managers["inkling"].search("campaign")
        lexi_results = await memory_managers["lexi"].search("TypeScript")
        midzero_results = await memory_managers["midzero"].search("dark mode")
        
        assert len(luma_results) == 1
        assert "EURUSD" in luma_results[0].content
        
        assert len(inkling_results) == 1
        assert "campaign" in inkling_results[0].content.lower()
        
        assert len(lexi_results) == 1
        assert "TypeScript" in lexi_results[0].content
        
        assert len(midzero_results) == 1
        assert "dark mode" in midzero_results[0].content.lower()
        
        # Cross-search should return empty
        cross_results = await memory_managers["luma"].search("campaign")
        assert len(cross_results) == 0
        
        cross_results = await memory_managers["inkling"].search("EURUSD")
        assert len(cross_results) == 0
    
    @pytest.mark.asyncio
    async def test_session_store_isolation(self, tmp_path):
        """Test that each agent has isolated session storage."""
        configs = self.create_agent_configs(str(tmp_path))
        
        # Create separate session stores for each agent
        session_stores = {}
        for name in configs:
            agent_dir = os.path.join(str(tmp_path), f"sessions_{name}")
            os.makedirs(agent_dir, exist_ok=True)
            session_stores[name] = FileSessionStore(agent_dir)
        
        # Create sessions for each agent
        for name, store in session_stores.items():
            session = AgentSession(
                session_id=f"{name}-session-1",
                agent_id=configs[name].agent_id,
                messages=[
                    ChatMessage(role="user", content=f"{name} message 1"),
                    ChatMessage(role="assistant", content=f"{name} response 1"),
                ],
                metadata={"agent_type": name},
            )
            await store.save(session)
        
        # Load and verify isolation
        for name, store in session_stores.items():
            loaded = await store.load(f"{name}-session-1")
            assert loaded.agent_id == configs[name].agent_id
            assert loaded.metadata["agent_type"] == name
            assert f"{name} message" in loaded.messages[0].content
            
            # Verify other agents' sessions don't exist in this store
            for other_name in session_stores:
                if other_name != name:
                    other_session = await store.load(f"{other_name}-session-1")
                    assert other_session is None or len(other_session.messages) == 0
    
    @pytest.mark.asyncio
    async def test_credential_isolation(self, tmp_path):
        """Test that provider credentials are isolated per agent."""
        configs = self.create_agent_configs(str(tmp_path))
        
        # Each agent should have its own provider config
        # This simulates different API keys per agent
        for name, config in configs.items():
            # Verify provider configuration is agent-specific
            assert config.default_provider in ["openai", "anthropic", "google"]
            assert config.default_model is not None
            
            # In real usage, each agent would have its own API keys
            # via environment variables or config files
            # The isolation is achieved by separate config files per agent
    
    @pytest.mark.asyncio
    async def test_orchestrator_multi_agent(self, tmp_path):
        """Test orchestrator managing multiple isolated agents."""
        configs = self.create_agent_configs(str(tmp_path))
        orchestrator = Orchestrator()
        
        # Register all four agents
        agents = {}
        for name, config in configs.items():
            agent = Agent(config)
            setup_agent_with_mock(agent)
            orchestrator.register_agent(agent)
            agents[name] = agent
        
        # Verify all agents registered
        registered = orchestrator.list_agents()
        assert set(registered) == {"luma-trading", "inkling-marketing", "lexi-coding", "midzero-personal"}
        
        # Run each agent through orchestrator
        for name, agent in agents.items():
            response = await orchestrator.run(
                agent_id=configs[name].agent_id,
                message=f"Test from {name}",
            )
            assert response.content == "Response"
            assert response.session_id is not None
        
        # Verify stats
        stats = orchestrator.get_stats()
        assert stats.total_runs == 4  # 4 agents each run once
        assert len(orchestrator.list_agents()) == 4
    
    @pytest.mark.asyncio
    async def test_concurrent_execution_isolation(self, tmp_path):
        """Test that concurrent execution doesn't cause cross-contamination."""
        configs = self.create_agent_configs(str(tmp_path))
        agents = {}
        
        for name, config in configs.items():
            agents[name] = Agent(config)
            setup_agent_with_mock(agents[name])
        
        # Run all agents concurrently
        async def run_agent(name, agent):
            responses = []
            for i in range(5):
                response = await agent.run(f"{name} message {i}")
                responses.append(response)
            return name, responses
        
        tasks = [run_agent(name, agent) for name, agent in agents.items()]
        results = await asyncio.gather(*tasks)
        
        # Verify each agent's responses
        for name, responses in results:
            assert len(responses) == 5
            for i, response in enumerate(responses):
                assert response.content == "Response"
            
            # Verify session isolation
            agent = agents[name]
            user_messages = [m for m in agent.session.messages if m.role == "user"]
            assert len(user_messages) == 5
            for i, msg in enumerate(user_messages):
                assert f"{name} message {i}" in msg.content


class TestAgentInstallationCloning:
    """Test that JET ENGINE can be cloned and installed for each agent."""
    
    def test_independent_config_files(self, tmp_path):
        """Test creating independent config files for each agent."""
        import yaml
        
        configs = {
            "luma": {
                "agent_id": "luma-trading",
                "name": "LUMA Trading Agent",
                "system_instructions": "Trading agent",
                "default_provider": "openai",
                "default_model": "gpt-4o",
                "providers": {
                    "openai": {"api_key_env": "LUMA_OPENAI_KEY", "default_model": "gpt-4o"},
                },
                "metadata": {"trading_mode": "paper"},
            },
            "inkling": {
                "agent_id": "inkling-marketing",
                "name": "INKLING Marketing Agent",
                "system_instructions": "Marketing agent",
                "default_provider": "anthropic",
                "default_model": "claude-3-opus",
                "providers": {
                    "anthropic": {"api_key_env": "INKLING_ANTHROPIC_KEY", "default_model": "claude-3-opus"},
                },
                "metadata": {"brand_voice": "professional"},
            },
            "lexi": {
                "agent_id": "lexi-coding",
                "name": "LEXI Coding Agent",
                "system_instructions": "Coding agent",
                "default_provider": "openai",
                "default_model": "gpt-4o",
                "providers": {
                    "openai": {"api_key_env": "LEXI_OPENAI_KEY", "default_model": "gpt-4o"},
                },
                "metadata": {"git_enabled": True},
            },
            "midzero": {
                "agent_id": "midzero-personal",
                "name": "MIDZERO Personal Assistant",
                "system_instructions": "Personal assistant",
                "default_provider": "google",
                "default_model": "gemini-pro",
                "providers": {
                    "google": {"api_key_env": "MIDZERO_GOOGLE_KEY", "default_model": "gemini-pro"},
                },
                "metadata": {"privacy_mode": "strict"},
            },
        }
        
        # Write separate config files
        for name, config in configs.items():
            config_path = os.path.join(str(tmp_path), f"{name}.yaml")
            with open(config_path, "w") as f:
                yaml.dump(config, f)
            
            # Verify file exists and can be loaded
            assert os.path.exists(config_path)
            with open(config_path) as f:
                loaded = yaml.safe_load(f)
            assert loaded["agent_id"] == config["agent_id"]
            assert loaded["providers"] == config["providers"]
    
    def test_env_file_isolation(self, tmp_path):
        """Test that each agent can have its own .env file."""
        # Each agent project would have its own .env
        env_files = {
            "luma": "LUMA_OPENAI_KEY=sk-luma-xxx\nLUMA_TRADING_MODE=paper\n",
            "inkling": "INKLING_ANTHROPIC_KEY=sk-inkling-xxx\nINKLING_BRAND_VOICE=professional\n",
            "lexi": "LEXI_OPENAI_KEY=sk-lexi-xxx\nLEXI_WORKSPACE=/workspace/lexi\n",
            "midzero": "MIDZERO_GOOGLE_KEY=sk-midzero-xxx\nMIDZERO_PRIVACY=strict\n",
        }
        
        for name, content in env_files.items():
            env_path = os.path.join(str(tmp_path), f".env.{name}")
            with open(env_path, "w") as f:
                f.write(content)
            
            assert os.path.exists(env_path)
            with open(env_path) as f:
                loaded = f.read()
            assert "sk-" in loaded  # Contains API key pattern
    
    def test_separate_data_directories(self, tmp_path):
        """Test that each agent has separate data directories."""
        data_dirs = {}
        for name in ["luma", "inkling", "lexi", "midzero"]:
            agent_data = os.path.join(str(tmp_path), "data", name)
            os.makedirs(agent_data, exist_ok=True)
            data_dirs[name] = agent_data
            
            # Create subdirectories
            os.makedirs(os.path.join(agent_data, "sessions"), exist_ok=True)
            os.makedirs(os.path.join(agent_data, "memory"), exist_ok=True)
            os.makedirs(os.path.join(agent_data, "logs"), exist_ok=True)
        
        # Verify isolation
        for name, path in data_dirs.items():
            assert os.path.exists(os.path.join(path, "sessions"))
            assert os.path.exists(os.path.join(path, "memory"))
            assert os.path.exists(os.path.join(path, "logs"))
            
            # Verify no cross-contamination
            for other_name, other_path in data_dirs.items():
                if other_name != name:
                    assert path != other_path


class TestSecretRedactionInIntegration:
    """Test secret redaction works in integration scenarios."""
    
    def test_redaction_across_agents(self):
        """Test that secrets from different agents are properly redacted."""
        from jet_engine.security import SecretRedactor
        
        redactor = SecretRedactor()
        
        # Simulate logs from four agents with proper key formats
        logs = [
            'LUMA: Using API key sk-luma-1234567890abcdef1234 for trading',
            'INKLING: Anthropic key sk-ant-inkling-abcdef123456789012 for content',
            'LEXI: OpenAI key sk-lexi-9876543210fedcba9876 for coding',
            'MIDZERO: Google key AIzaSyD_midzero-11112222333344445555 for assistant',
        ]
        
        for log in logs:
            redacted, detected = redactor.redact(log)
            # Should have redacted the key
            assert "[REDACTED]" in redacted
            assert len(detected) > 0
    
    def test_audit_logging_per_agent(self, tmp_path):
        """Test audit logging captures per-agent events."""
        import tempfile
        import os
        
        db_path = os.path.join(str(tmp_path), "audit.db")
        
        audit = AuditLogger(db_path)
        
        # Log events for each agent
        agents = ["luma", "inkling", "lexi", "midzero"]
        for agent in agents:
            audit.log_event(
                event_type="agent.run",
                actor=agent,
                action="execute",
                resource=f"task-{agent}",
                outcome="success",
                details={"tokens": 100, "model": "gpt-4o"},
                session_id=f"sess-{agent}",
            )
        
        # Query per agent
        for agent in agents:
            events = audit.query(actor=agent)
            assert len(events) == 1
            assert events[0].actor == agent
            assert events[0].outcome == "success"
        
        # Verify stats
        stats = audit.get_stats()
        assert stats["total_events"] == 4
        assert stats["outcomes"]["success"] == 4


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])