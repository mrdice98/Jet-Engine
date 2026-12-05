"""JET ENGINE Phase 1.5 - Agent Runtime Integration Tests"""

import asyncio
import tempfile
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine import (
    Agent,
    AgentConfig,
    AgentResponse,
    AgentSession,
    ChatMessage,
    load_config,
    create_agent_config,
    Orchestrator,
    ConversationLoop,
    LoopConfig,
    ContextManager,
    SessionManager,
    SessionStore,
    InMemorySessionStore,
    FileSessionStore,
    setup_logging,
    get_logger,
    trace_event,
)
from jet_engine.config import (
    ProviderConfig,
    ToolConfig,
    MemoryConfig,
    LoggingConfig,
    SecurityConfig,
    SessionConfig,
    ContextConfig,
    OrchestratorConfig,
)
from jet_engine.exceptions import (
    ConfigurationError,
    ProviderError,
    AgentInitializationError,
    AgentRuntimeError,
    ToolExecutionError,
)


class TestAgentInitialization:
    """Test agent initialization from various config formats."""

    def test_agent_from_yaml_config(self):
        """Test agent creation from YAML config."""
        yaml_content = """
agent_id: "test-yaml"
name: "Test YAML Agent"
system_instructions: "You are a test agent."
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "TEST_API_KEY"
    default_model: "gpt-4o"
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_content)
            temp_path = f.name

        try:
            os.environ["TEST_API_KEY"] = "test-key"
            config = load_config(temp_path)
            assert config.agent_id == "test-yaml"
            assert config.name == "Test YAML Agent"
            assert config.default_provider == "openai"
            assert "openai" in config.providers
        finally:
            os.unlink(temp_path)
            os.environ.pop("TEST_API_KEY", None)

    def test_agent_from_toml_config(self):
        """Test agent creation from TOML config."""
        toml_content = '''
agent_id = "test-toml"
name = "Test TOML Agent"
system_instructions = "You are a test agent."
default_provider = "anthropic"
default_model = "claude-3-5-sonnet-20241022"

[providers.anthropic]
api_key_env = "TEST_API_KEY"
default_model = "claude-3-5-sonnet-20241022"
'''
        with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
            f.write(toml_content)
            temp_path = f.name

        try:
            os.environ["TEST_API_KEY"] = "test-key"
            config = load_config(temp_path)
            assert config.agent_id == "test-toml"
            assert config.name == "Test TOML Agent"
            assert config.default_provider == "anthropic"
            assert "anthropic" in config.providers
        finally:
            os.unlink(temp_path)
            os.environ.pop("TEST_API_KEY", None)

    def test_agent_from_programmatic_config(self):
        """Test agent creation from programmatic config."""
        config = create_agent_config(
            agent_id="prog-test",
            name="Programmatic Test",
            system_instructions="Test agent",
            default_provider="openai",
            default_model="gpt-4o",
        )
        assert config.agent_id == "prog-test"
        assert config.default_provider == "openai"
        assert "openai" in config.providers

    def test_agent_initialization_with_provider(self):
        """Test agent initialization with provider registry."""
        config = create_agent_config(
            agent_id="init-test",
            name="Init Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        
        # This should not raise even without real API key
        agent = Agent(config)
        assert agent.config.agent_id == "init-test"
        assert not agent._initialized


class TestProviderInitialization:
    """Test provider initialization and switching."""

    @pytest.mark.asyncio
    async def test_openai_provider_creation(self):
        """Test OpenAI provider can be created."""
        from jet_engine.providers import get_provider_registry, create_provider_from_config
        
        registry = get_provider_registry()
        provider = await create_provider_from_config("openai", {
            "api_key": "test-key",
            "timeout": 30,
        })
        assert provider is not None
        assert provider.name == "openai"

    @pytest.mark.asyncio
    async def test_anthropic_provider_creation(self):
        """Test Anthropic provider can be created."""
        from jet_engine.providers import create_provider_from_config
        
        provider = await create_provider_from_config("anthropic", {
            "api_key": "test-key",
        })
        assert provider is not None
        assert provider.name == "anthropic"

    @pytest.mark.asyncio
    async def test_google_provider_creation(self):
        """Test Google provider can be created."""
        from jet_engine.providers import create_provider_from_config
        
        provider = await create_provider_from_config("google", {
            "api_key": "test-key",
        })
        assert provider is not None
        assert provider.name == "google"

    @pytest.mark.asyncio
    async def test_nvidia_provider_creation(self):
        """Test NVIDIA provider can be created."""
        from jet_engine.providers import create_provider_from_config
        
        provider = await create_provider_from_config("nvidia", {
            "api_key": "test-key",
        })
        assert provider is not None
        assert provider.name == "nvidia"

    @pytest.mark.asyncio
    async def test_openrouter_provider_creation(self):
        """Test OpenRouter provider can be created."""
        from jet_engine.providers import create_provider_from_config
        
        provider = await create_provider_from_config("openrouter", {
            "api_key": "test-key",
        })
        assert provider is not None
        assert provider.name == "openrouter"

    def test_provider_switching(self):
        """Test agent can switch providers."""
        config = create_agent_config(
            agent_id="switch-test",
            name="Switch Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Verify provider is set
        assert agent.config.default_provider == "openai"
        
        # Switch to anthropic
        agent.config.providers["anthropic"] = ProviderConfig(
            name="anthropic",
            default_model="claude-3-5-sonnet-20241022",
        )
        agent.config.default_provider = "anthropic"
        assert agent.config.default_provider == "anthropic"


class TestSystemPromptLoading:
    """Test system prompt loading and management."""

    def test_system_prompt_in_config(self):
        """Test system prompt is loaded from config."""
        config = create_agent_config(
            agent_id="prompt-test",
            name="Prompt Test",
            system_instructions="You are a helpful assistant.",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        assert agent.config.system_instructions == "You are a helpful assistant."

    def test_system_prompt_update(self):
        """Test system prompt can be updated at runtime."""
        config = create_agent_config(
            agent_id="prompt-update",
            name="Prompt Update",
            system_instructions="Original prompt.",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        agent.set_system_instructions("Updated prompt.")
        assert agent.config.system_instructions == "Updated prompt."
        assert agent.session.messages[0].content == "Updated prompt."


class TestMultiTurnConversations:
    """Test multi-turn conversation handling."""

    @pytest.mark.asyncio
    async def test_conversation_loop_single_turn(self):
        """Test single turn conversation."""
        config = create_agent_config(
            agent_id="conv-test-1",
            name="Conversation Test 1",
            system_instructions="You are a test agent.",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Mock provider response
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Hello!"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"total_tokens": 10}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        # Properly initialize - add system message manually since we're not calling initialize()
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        agent._initialized = True
        agent._provider = mock_provider
        
        response = await agent.run("Hello")
        assert response.content == "Hello!"
        assert len(agent.session.messages) == 3  # system + user + assistant

    @pytest.mark.asyncio
    async def test_conversation_loop_multi_turn(self):
        """Test multi-turn conversation."""
        config = create_agent_config(
            agent_id="conv-test-2",
            name="Conversation Test 2",
            system_instructions="You are a test agent.",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Response 1"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"total_tokens": 10}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        agent._initialized = True
        agent._provider = mock_provider
        
        await agent.run("Message 1")
        await agent.run("Message 2")
        await agent.run("Message 3")
        
        # Should have system + 3 user + 3 assistant = 7 messages
        assert len(agent.session.messages) == 7

    @pytest.mark.asyncio
    async def test_conversation_loop_with_tools(self):
        """Test conversation loop with tool calls."""
        config = create_agent_config(
            agent_id="tool-conv-test",
            name="Tool Conversation Test",
            system_instructions="You are a test agent with tools.",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        from jet_engine.providers import ChatCompletionResponse
        from jet_engine.tools import ToolRegistry, ToolExecutor
        
        # Create tool registry with a simple tool
        registry = ToolRegistry()
        
        def test_tool(query: str) -> str:
            return f"Result for: {query}"
        
        registry.register_function(test_tool, name="test_tool", description="A test tool")
        
        # Mock provider to return tool call then final response
        call_count = [0]
        
        async def mock_chat_completion(request):
            call_count[0] += 1
            if call_count[0] == 1:
                return ChatCompletionResponse(
                    id="test",
                    model="gpt-4o",
                    choices=[{
                        "message": {
                            "content": "",
                            "tool_calls": [{
                                "id": "call_1",
                                "function": {"name": "test_tool", "arguments": '{"query": "test query"}'}
                            }]
                        }
                    }],
                    usage={"total_tokens": 20}
                )
            else:
                return ChatCompletionResponse(
                    id="test",
                    model="gpt-4o",
                    choices=[{"message": {"content": "Final response"}}],
                    usage={"total_tokens": 15}
                )
        
        mock_provider = MagicMock()
        mock_provider.chat_completion = AsyncMock(side_effect=mock_chat_completion)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        agent._initialized = True
        agent._provider = mock_provider
        
        # Create loop with tools
        loop = ConversationLoop(agent, tool_registry=registry)
        result = await loop.run("Use the test tool")
        
        assert result.final_response == "Final response"
        assert len(result.turns) == 2  # Tool call turn + final response turn


class TestStreamingResponses:
    """Test streaming response handling."""

    @pytest.mark.asyncio
    async def test_streaming_response(self):
        """Test streaming response collection."""
        config = create_agent_config(
            agent_id="stream-test",
            name="Stream Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        async def mock_stream(request):
            for chunk in ["Hel", "lo", " ", "Wor", "ld"]:
                yield MagicMock(choices=[{"delta": {"content": chunk}}])
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_provider.chat_completion_stream = mock_stream
        agent._initialized = True
        agent._provider = mock_provider
        
        response = await agent.run("Test", stream=True)
        assert response.content == "Hello World"

    @pytest.mark.asyncio
    async def test_streaming_yield(self):
        """Test streaming yields chunks."""
        config = create_agent_config(
            agent_id="stream-yield-test",
            name="Stream Yield Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        async def mock_stream(request):
            for chunk in ["A", "B", "C"]:
                yield MagicMock(choices=[{"delta": {"content": chunk}}])
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_provider.chat_completion_stream = mock_stream
        agent._initialized = True
        agent._provider = mock_provider
        
        chunks = []
        async for chunk in agent.run_stream("Test"):
            chunks.append(chunk)
        
        assert chunks == ["A", "B", "C"]


class TestCancellationAndTimeouts:
    """Test cancellation and timeout handling."""

    @pytest.mark.asyncio
    async def test_tool_timeout(self):
        """Test tool execution timeout."""
        from jet_engine.tools import ToolExecutor, ToolRegistry
        
        registry = ToolRegistry()
        
        async def slow_tool(delay: float = 10.0) -> str:
            await asyncio.sleep(delay)
            return "done"
        
        registry.register_function(slow_tool, name="slow_tool", description="Slow tool")
        
        executor = ToolExecutor(registry, default_timeout=0.1)
        
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "slow_tool", "arguments": '{"delay": 1.0}'}
        })
        
        assert not result.success
        assert "timed out" in result.error.lower()

    @pytest.mark.asyncio
    async def test_agent_timeout_handling(self):
        """Test agent handles provider timeouts."""
        config = create_agent_config(
            agent_id="timeout-test",
            name="Timeout Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_provider.chat_completion = AsyncMock(side_effect=asyncio.TimeoutError("Request timed out"))
        agent._initialized = True
        agent._provider = mock_provider
        
        with pytest.raises(AgentRuntimeError):
            await agent.run("Test")


class TestStructuredExecutionResults:
    """Test structured execution results."""

    @pytest.mark.asyncio
    async def test_response_structure(self):
        """Test response has all required fields."""
        config = create_agent_config(
            agent_id="struct-test",
            name="Struct Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Test response"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        agent._initialized = True
        agent._provider = mock_provider
        
        response = await agent.run("Test")
        
        assert isinstance(response, AgentResponse)
        assert response.content == "Test response"
        assert response.model == "gpt-4o"
        assert response.provider == "openai"
        assert response.usage == {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}
        assert response.session_id == agent.session.session_id

    @pytest.mark.asyncio
    async def test_loop_result_structure(self):
        """Test loop result has all required fields."""
        config = create_agent_config(
            agent_id="loop-result-test",
            name="Loop Result Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Loop response"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"total_tokens": 10}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        agent._initialized = True
        agent._provider = mock_provider
        
        loop = ConversationLoop(agent)
        result = await loop.run("Test")
        
        assert hasattr(result, 'session')
        assert hasattr(result, 'turns')
        assert hasattr(result, 'final_response')
        assert hasattr(result, 'total_tokens')
        assert hasattr(result, 'total_duration_ms')
        assert isinstance(result.turns, list)


class TestErrorRecovery:
    """Test error recovery and resilience."""

    @pytest.mark.asyncio
    async def test_provider_error_recovery(self):
        """Test agent can recover from provider errors."""
        config = create_agent_config(
            agent_id="recovery-test",
            name="Recovery Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        call_count = [0]
        
        async def mock_with_error(request):
            call_count[0] += 1
            if call_count[0] == 1:
                raise ProviderError("Temporary error", provider="openai")
            mock_resp = MagicMock()
            mock_resp.choices = [{"message": {"content": "Recovered"}}]
            mock_resp.model = "gpt-4o"
            mock_resp.usage = {"total_tokens": 10}
            return mock_resp
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_provider.chat_completion = AsyncMock(side_effect=mock_with_error)
        agent._initialized = True
        agent._provider = mock_provider
        
        # First call should fail
        with pytest.raises(AgentRuntimeError):
            await agent.run("Test 1")
        
        # Second call should succeed (if retry logic exists)
        # Note: Current implementation doesn't auto-retry, so this documents behavior
        response = await agent.run("Test 2")
        assert response.content == "Recovered"

    @pytest.mark.asyncio
    async def test_invalid_config_handled(self):
        """Test invalid configuration is caught."""
        with pytest.raises(ConfigurationError):
            load_config("nonexistent.yaml")

    @pytest.mark.asyncio
    async def test_empty_message_handled(self):
        """Test empty message handling."""
        config = create_agent_config(
            agent_id="empty-test",
            name="Empty Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Response to empty"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"total_tokens": 5}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        agent._initialized = True
        agent._provider = mock_provider
        
        response = await agent.run("")
        assert response is not None


class TestContextManager:
    """Test context management."""

    def test_context_window_building(self):
        """Test context window building."""
        manager = ContextManager()
        messages = [
            ChatMessage(role="system", content="System prompt"),
            ChatMessage(role="user", content="Hello"),
            ChatMessage(role="assistant", content="Hi there"),
            ChatMessage(role="user", content="How are you?"),
        ]
        
        window = manager.build_context_window(messages, max_tokens=1000)
        assert len(window.messages) <= len(messages)
        assert window.total_tokens > 0

    def test_context_compression(self):
        """Test context compression."""
        manager = ContextManager()
        messages = [
            ChatMessage(role="user", content="Message " + "x" * 1000) for _ in range(10)
        ]
        
        compressed = manager.compress_context(messages, max_tokens=500)
        assert len(compressed) < len(messages)


class TestSessionManager:
    """Test session management."""

    def test_session_creation(self):
        """Test session creation."""
        manager = SessionManager()
        session = manager.create_session("agent-1")
        assert session.session_id is not None
        assert session.agent_id == "agent-1"
        assert session.state.value == "created"

    def test_session_lifecycle(self):
        """Test session lifecycle."""
        manager = SessionManager()
        session = manager.create_session("agent-1")
        
        manager.set_active_session(session.session_id)
        assert manager.get_active_session().session_id == session.session_id
        
        manager.update_session(session.session_id, message_count=5, tokens_used=100)
        assert session.message_count == 5
        assert session.total_tokens == 100
        
        manager.close_session(session.session_id)
        assert session.state.value == "closed"

    @pytest.mark.asyncio
    async def test_session_persistence(self):
        """Test session persistence to file store."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = FileSessionStore(tmpdir)
            session = AgentSession(
                session_id="test-session",
                agent_id="test-agent",
                messages=[ChatMessage(role="user", content="Hello")],
            )
            
            await store.save(session)
            loaded = await store.load("test-session")
            
            assert loaded is not None
            assert loaded.session_id == "test-session"
            assert len(loaded.messages) == 1
            assert loaded.messages[0].content == "Hello"


class TestOrchestrator:
    """Test orchestrator functionality."""

    @pytest.mark.asyncio
    async def test_orchestrator_run(self):
        """Test orchestrator can run agent."""
        orchestrator = Orchestrator()
        
        config = create_agent_config(
            agent_id="orch-test",
            name="Orch Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        orchestrator.register_agent(agent)
        
        # Properly initialize
        agent.session.messages.insert(0, ChatMessage(
            role="system",
            content=config.system_instructions,
        ))
        mock_provider = MagicMock()
        mock_response = MagicMock()
        mock_response.choices = [{"message": {"content": "Orch response"}}]
        mock_response.model = "gpt-4o"
        mock_response.usage = {"total_tokens": 10}
        mock_provider.chat_completion = AsyncMock(return_value=mock_response)
        
        agent._initialized = True
        agent._provider = mock_provider
        
        response = await orchestrator.run("orch-test", "Test message")
        assert response.content == "Orch response"

    @pytest.mark.asyncio
    async def test_orchestrator_stats(self):
        """Test orchestrator tracks stats."""
        orchestrator = Orchestrator()
        stats = orchestrator.get_stats()
        assert stats.total_runs == 0
        assert stats.total_tokens == 0
        assert stats.active_sessions == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])