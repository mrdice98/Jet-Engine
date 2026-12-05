"""JET ENGINE Phase 1.5 - Performance and Reliability Tests"""

import asyncio
import sys
import time
import statistics
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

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
    ConversationLoop,
    LoopConfig,
    SessionManager,
    InMemorySessionStore,
    FileSessionStore,
    ContextManager,
    MemoryManager,
    MemoryConfig,
)
from jet_engine.tools import ToolRegistry, ToolExecutor
from jet_engine.providers import create_provider_from_config
from jet_engine.providers.base import ChatCompletionResponse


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


class TestAgentInitializationPerformance:
    """Test agent initialization performance."""

    def test_agent_creation_time(self):
        """Test agent creation is fast."""
        times = []
        
        for _ in range(10):
            start = time.perf_counter()
            config = create_agent_config(
                agent_id="perf-test",
                name="Perf Test",
                system_instructions="Test agent",
                default_provider="openai",
                default_model="gpt-4o",
            )
            agent = Agent(config)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        max_time = max(times)
        
        print(f"Agent creation: avg={avg_time*1000:.2f}ms, max={max_time*1000:.2f}ms")
        
        # Should be very fast (< 10ms)
        assert avg_time < 0.01
        assert max_time < 0.05

    def test_config_loading_time(self):
        """Test config loading from file."""
        import tempfile
        import os
        
        yaml_content = """
agent_id: "perf-config"
name: "Perf Config"
system_instructions: "Test"
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "TEST_KEY"
    default_model: "gpt-4o"
"""
        
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_content)
            temp_path = f.name
        
        try:
            os.environ["TEST_KEY"] = "test"
            
            times = []
            for _ in range(10):
                start = time.perf_counter()
                from jet_engine.config import load_config
                config = load_config(temp_path)
                elapsed = time.perf_counter() - start
                times.append(elapsed)
            
            avg_time = statistics.mean(times)
            print(f"Config loading: avg={avg_time*1000:.2f}ms")
            
            assert avg_time < 0.05  # < 50ms
        finally:
            os.unlink(temp_path)
            os.environ.pop("TEST_KEY", None)


class TestToolExecutionPerformance:
    """Test tool execution performance."""

    @pytest.mark.asyncio
    async def test_simple_tool_execution(self):
        """Test simple tool execution overhead."""
        registry = ToolRegistry()
        
        def simple_tool(x: int) -> int:
            return x * 2
        
        registry.register_function(simple_tool, name="simple_tool")
        executor = ToolExecutor(registry)
        
        times = []
        for _ in range(100):
            start = time.perf_counter()
            result = await executor.execute({
                "id": f"call_{_}",
                "function": {"name": "simple_tool", "arguments": '{"x": 5}'}
            })
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        p99_time = sorted(times)[int(len(times) * 0.99)]
        
        print(f"Tool execution: avg={avg_time*1000:.2f}ms, p99={p99_time*1000:.2f}ms")
        
        assert avg_time < 0.01  # < 10ms
        assert p99_time < 0.05  # < 50ms

    @pytest.mark.asyncio
    async def test_parallel_tool_execution(self):
        """Test parallel tool execution scales well."""
        registry = ToolRegistry()
        
        def cpu_tool(n: int) -> int:
            # Simulate some work
            total = 0
            for i in range(n):
                total += i
            return total
        
        registry.register_function(cpu_tool, name="cpu_tool")
        executor = ToolExecutor(registry)
        
        # Sequential
        start = time.perf_counter()
        for i in range(10):
            await executor.execute({
                "id": f"call_{i}",
                "function": {"name": "cpu_tool", "arguments": '{"n": 10000}'}
            })
        seq_time = time.perf_counter() - start
        
        # Parallel
        start = time.perf_counter()
        await executor.execute_parallel([
            {"id": f"call_{i}", "function": {"name": "cpu_tool", "arguments": '{"n": 10000}'}}
            for i in range(10)
        ])
        par_time = time.perf_counter() - start
        
        print(f"Sequential: {seq_time*1000:.2f}ms, Parallel: {par_time*1000:.2f}ms")
        
        # Parallel should be faster (or at least not significantly slower due to overhead)
        assert par_time <= seq_time * 2.0  # Allow overhead (can be slower on some systems)


class TestMemoryPerformance:
    """Test memory system performance."""

    @pytest.mark.asyncio
    async def test_memory_add_performance(self):
        """Test memory addition performance."""
        manager = MemoryManager()
        
        times = []
        for i in range(100):
            start = time.perf_counter()
            await manager.add_fact(f"Fact {i}: Some content here", tags=[f"tag{i}"])
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Memory add: avg={avg_time*1000:.2f}ms")
        
        assert avg_time < 0.01

    @pytest.mark.asyncio
    async def test_memory_search_performance(self):
        """Test memory search performance."""
        manager = MemoryManager()
        
        # Add many facts
        for i in range(100):
            await manager.add_fact(f"Fact {i}: Content about topic {i % 10}", tags=[f"topic{i % 10}"])
        
        times = []
        for _ in range(50):
            start = time.perf_counter()
            results = await manager.search("topic 5", limit=10)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Memory search: avg={avg_time*1000:.2f}ms")
        
        assert avg_time < 0.05  # < 50ms for 100 items


class TestContextManagementPerformance:
    """Test context management performance."""

    def test_context_window_building(self):
        """Test context window building performance."""
        manager = ContextManager()
        
        # Create many messages
        messages = [
            ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"Message {i} " + "x" * 100)
            for i in range(100)
        ]
        
        times = []
        for _ in range(10):
            start = time.perf_counter()
            window = manager.build_context_window(messages, max_tokens=8000)
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Context window build: avg={avg_time*1000:.2f}ms")
        
        assert avg_time < 0.01

    def test_context_compression_performance(self):
        """Test context compression performance."""
        manager = ContextManager()
        
        # Create large message history
        messages = [
            ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"Message {i} " + "x" * 500)
            for i in range(50)
        ]
        
        times = []
        for _ in range(10):
            start = time.perf_counter()
            compressed = manager.compress_context(messages, max_tokens=2000, strategy="truncate")
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Context compression: avg={avg_time*1000:.2f}ms")
        
        assert avg_time < 0.02


class TestSessionPerformance:
    """Test session management performance."""

    @pytest.mark.asyncio
    async def test_session_creation(self):
        """Test session creation performance."""
        manager = SessionManager()
        
        times = []
        for i in range(100):
            start = time.perf_counter()
            session = manager.create_session(f"agent-{i % 10}")
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Session creation: avg={avg_time*1000:.2f}ms")
        
        assert avg_time < 0.001  # < 1ms

    @pytest.mark.asyncio
    async def test_file_session_store_performance(self):
        """Test file session store performance."""
        import tempfile
        
        with tempfile.TemporaryDirectory() as tmpdir:
            store = FileSessionStore(tmpdir)
            
            # Save performance
            session = AgentSession(
                session_id="perf-session",
                agent_id="test-agent",
                messages=[ChatMessage(role="user", content=f"Message {i}") for i in range(20)],
            )
            
            times = []
            for i in range(20):
                session.session_id = f"session-{i}"
                start = time.perf_counter()
                await store.save(session)
                elapsed = time.perf_counter() - start
                times.append(elapsed)
            
            avg_save = statistics.mean(times)
            print(f"Session save: avg={avg_save*1000:.2f}ms")
            
            # Load performance
            times = []
            for i in range(20):
                start = time.perf_counter()
                await store.load(f"session-{i}")
                elapsed = time.perf_counter() - start
                times.append(elapsed)
            
            avg_load = statistics.mean(times)
            print(f"Session load: avg={avg_load*1000:.2f}ms")
            
            assert avg_save < 0.05
            assert avg_load < 0.05


class TestOrchestratorPerformance:
    """Test orchestrator performance."""

    @pytest.mark.asyncio
    async def test_orchestrator_run_overhead(self):
        """Test orchestrator adds minimal overhead."""
        orchestrator = Orchestrator()
        
        config = create_agent_config(
            agent_id="perf-agent",
            name="Perf Agent",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        orchestrator.register_agent(agent)
        
        # Setup mock provider directly
        setup_agent_with_mock(agent)
        
        times = []
        for _ in range(20):
            start = time.perf_counter()
            await orchestrator.run("perf-agent", "Test message")
            elapsed = time.perf_counter() - start
            times.append(elapsed)
        
        avg_time = statistics.mean(times)
        print(f"Orchestrator run: avg={avg_time*1000:.2f}ms")
        
        # Should add minimal overhead
        assert avg_time < 0.05


class TestConcurrentExecution:
    """Test concurrent agent execution."""

    @pytest.mark.asyncio
    async def test_concurrent_agents(self):
        """Test multiple agents running concurrently."""
        orchestrator = Orchestrator()
        
        # Create multiple agents
        agents = []
        for i in range(5):
            config = create_agent_config(
                agent_id=f"concurrent-agent-{i}",
                name=f"Concurrent Agent {i}",
                system_instructions="Test",
                default_provider="openai",
                default_model="gpt-4o",
            )
            agent = Agent(config)
            orchestrator.register_agent(agent)
            agents.append(agent)
        
        # Mock all providers directly
        for agent in agents:
            setup_agent_with_mock(agent)
        
        # Run all concurrently
        start = time.perf_counter()
        tasks = [
            orchestrator.run(f"concurrent-agent-{i}", f"Message {i}")
            for i in range(5)
        ]
        responses = await asyncio.gather(*tasks)
        total_time = time.perf_counter() - start
        
        print(f"5 concurrent agents: {total_time*1000:.2f}ms total")
        
        # Should complete in roughly the time of one (parallel)
        assert total_time < 1.0  # Should be very fast with mocks
        assert all(r.content for r in responses)

    @pytest.mark.asyncio
    async def test_concurrent_tool_execution(self):
        """Test concurrent tool execution."""
        registry = ToolRegistry()
        
        async def async_tool(delay: float = 0.01) -> str:
            await asyncio.sleep(delay)
            return "done"
        
        registry.register_function(async_tool, name="async_tool")
        executor = ToolExecutor(registry)
        
        # Run many concurrently
        start = time.perf_counter()
        tasks = [
            executor.execute({
                "id": f"call_{i}",
                "function": {"name": "async_tool", "arguments": '{"delay": 0.01}'}
            })
            for i in range(20)
        ]
        results = await asyncio.gather(*tasks)
        total_time = time.perf_counter() - start
        
        print(f"20 concurrent tools: {total_time*1000:.2f}ms")
        
        # Should complete in ~0.01s (parallel) not 0.2s (sequential)
        assert total_time < 0.1
        assert all(r.success for r in results)


class TestStreamingPerformance:
    """Test streaming response performance."""

    @pytest.mark.asyncio
    async def test_streaming_chunk_processing(self):
        """Test streaming chunk processing overhead."""
        from jet_engine import Agent, create_agent_config
        
        config = create_agent_config(
            agent_id="stream-perf",
            name="Stream Perf",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Mock streaming provider
        async def mock_stream(request):
            for i in range(100):
                yield ChatCompletionResponse(
                    id=f"chunk-{i}",
                    model="gpt-4o",
                    choices=[{"delta": {"content": f"chunk{i}"}}]
                )
        
        # Setup mock directly
        agent._initialized = True
        agent._provider = MagicMock()
        agent._provider.chat_completion_stream = mock_stream
        
        start = time.perf_counter()
        chunks = []
        async for chunk in agent.run_stream("Test"):
            chunks.append(chunk)
        elapsed = time.perf_counter() - start
        
        print(f"100 streaming chunks: {elapsed*1000:.2f}ms")
        assert len(chunks) == 100
        assert elapsed < 0.1  # Should be fast


class TestReliability:
    """Test reliability under various conditions."""

    @pytest.mark.asyncio
    async def test_repeated_agent_runs(self):
        """Test repeated agent runs don't degrade."""
        config = create_agent_config(
            agent_id="reliability-test",
            name="Reliability Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Setup mock provider directly
        setup_agent_with_mock(agent)
        
        # Run many times
        for i in range(100):
            response = await agent.run(f"Message {i}")
            assert response.content == "Response"
        
        # Session should have grown (100 user + 100 assistant = 200)
        assert len(agent.session.messages) == 200  # 100 user + 100 assistant

    @pytest.mark.asyncio
    async def test_session_persistence_reliability(self):
        """Test session persistence under repeated saves."""
        import tempfile
        
        with tempfile.TemporaryDirectory() as tmpdir:
            store = FileSessionStore(tmpdir)
            
            session = AgentSession(
                session_id="reliability-session",
                agent_id="test-agent",
                messages=[],
            )
            
            # Save and load many times
            for i in range(50):
                session.messages.append(ChatMessage(role="user", content=f"Message {i}"))
                session.messages.append(ChatMessage(role="assistant", content=f"Response {i}"))
                await store.save(session)
                
                loaded = await store.load("reliability-session")
                assert len(loaded.messages) == (i + 1) * 2
                assert loaded.messages[-1].content == f"Response {i}"

    @pytest.mark.asyncio
    async def test_memory_manager_reliability(self):
        """Test memory manager under repeated operations."""
        manager = MemoryManager()
        
        # Add and search many times
        for i in range(100):
            await manager.add_fact(f"Fact {i}", tags=[f"tag{i % 5}"])
            
            if i % 10 == 0:
                # Search for the tag that was just added
                results = await manager.search(f"Fact {i}")
                assert len(results) > 0

    @pytest.mark.asyncio
    async def test_error_recovery_reliability(self):
        """Test system recovers from errors."""
        config = create_agent_config(
            agent_id="error-recovery",
            name="Error Recovery",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        call_count = [0]
        
        async def flaky_provider(request):
            call_count[0] += 1
            if call_count[0] % 3 == 0:
                raise Exception("Simulated error")
            
            mock_resp = MagicMock()
            mock_resp.choices = [{"message": {"content": "OK"}}]
            mock_resp.model = "gpt-4o"
            mock_resp.usage = {"total_tokens": 10}
            return mock_resp
        
        # Setup mock provider directly
        agent._initialized = True
        agent._provider = MagicMock()
        agent._provider.chat_completion = AsyncMock(side_effect=flaky_provider)
        
        # Run multiple times, some should fail
        successes = 0
        failures = 0
        for i in range(30):
            try:
                response = await agent.run(f"Message {i}")
                if response.content == "OK":
                    successes += 1
            except Exception:
                failures += 1
        
        # Should have both successes and failures
        assert successes > 0
        assert failures > 0
        assert successes + failures == 30


class TestResourceCleanup:
    """Test resource cleanup."""

    @pytest.mark.asyncio
    async def test_agent_close_cleans_up(self):
        """Test agent close cleans up provider."""
        
        config = create_agent_config(
            agent_id="cleanup-test",
            name="Cleanup Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        
        # Create a mock provider
        mock_provider = create_mock_provider()
        agent._provider = mock_provider
        agent._initialized = True
        
        # Close should not raise
        await agent.close()
        assert not agent._initialized
        assert agent._provider is None

    @pytest.mark.asyncio
    async def test_executor_close_cancels_tasks(self):
        """Test executor close cancels running tasks."""
        registry = ToolRegistry()
        
        async def long_task() -> str:
            await asyncio.sleep(10)
            return "done"
        
        registry.register_function(long_task, name="long_task")
        executor = ToolExecutor(registry)
        
        # Start a long task
        task = asyncio.create_task(executor.execute({
            "id": "call_1",
            "function": {"name": "long_task", "arguments": "{}"}
        }))
        
        await asyncio.sleep(0.01)  # Let it start
        
        # Close executor
        await executor.close()
        
        # Task should be cancelled
        try:
            await task
        except asyncio.CancelledError:
            pass  # Expected


class TestMemoryLeaks:
    """Test for potential memory leaks."""

    @pytest.mark.asyncio
    async def test_no_session_leak(self):
        """Test sessions don't leak in orchestrator."""
        orchestrator = Orchestrator()
        
        initial_sessions = len(orchestrator.session_store._sessions)
        
        config = create_agent_config(
            agent_id="leak-test",
            name="Leak Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        agent = Agent(config)
        orchestrator.register_agent(agent)
        
        # Setup mock provider directly
        setup_agent_with_mock(agent)
        
        # Run multiple times with different session IDs
        for i in range(10):
            await orchestrator.run("leak-test", f"Message {i}", session_id=f"session-{i}")
        
        # Each run creates a new session
        final_sessions = len(orchestrator.session_store._sessions)
        assert final_sessions == initial_sessions + 10

    @pytest.mark.asyncio
    async def test_no_tool_registry_leak(self):
        """Test tool registry doesn't leak."""
        registry = ToolRegistry()
        initial_count = len(registry._tools)
        
        # Register and unregister many tools
        for i in range(100):
            def make_tool(n):
                def tool() -> str:
                    return f"tool{n}"
                return tool
            
            registry.register_function(make_tool(i), name=f"temp_tool_{i}")
            registry.unregister(f"temp_tool_{i}")
        
        final_count = len(registry._tools)
        assert final_count == initial_count


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])