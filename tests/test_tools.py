"""JET ENGINE Phase 1.5 - Tool System Tests"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine.tools import (
    ToolRegistry,
    ToolDefinition,
    ToolParameter,
    get_tool_registry,
    register_tool,
    ToolExecutor,
    ToolResult,
    execute_tool,
    ToolDispatcher,
    dispatch_tool,
    ToolGuardrails,
    ToolPolicy,
    PolicyAction,
    create_default_guardrails,
)
from jet_engine.tools.builtin import (
    read_file,
    write_file,
    list_files,
    run_command,
    http_get,
    http_post,
    json_parse,
    json_stringify,
    current_time,
    calculate,
    register_builtin_tools,
    set_approval_callback,
    set_workspace_root,
)
from jet_engine.exceptions import ToolExecutionError, ToolTimeoutError, ToolPermissionError


class TestToolRegistration:
    """Test tool registration and discovery."""

    def test_tool_registry_creation(self):
        """Test tool registry creation."""
        registry = ToolRegistry()
        assert registry is not None

    def test_global_registry(self):
        """Test global tool registry."""
        registry = get_tool_registry()
        assert registry is not None
        # Should have built-in tools
        tools = registry.list_tools()
        assert len(tools) > 0

    def test_register_function_decorator(self):
        """Test @register_tool decorator."""
        @register_tool(name="decorated_tool", description="A decorated tool", category="test")
        def my_tool(x: int) -> int:
            return x * 2
        
        registry = get_tool_registry()
        tool = registry.get("decorated_tool")
        assert tool is not None
        assert tool.name == "decorated_tool"
        assert tool.description == "A decorated tool"
        assert tool.category == "test"

    def test_register_function_programmatic(self):
        """Test programmatic function registration."""
        registry = ToolRegistry()
        
        def add_numbers(a: int, b: int) -> int:
            """Add two numbers."""
            return a + b
        
        tool = registry.register_function(
            add_numbers,
            name="add_numbers",
            description="Add two numbers",
            category="math",
        )
        
        assert tool.name == "add_numbers"
        assert tool.description == "Add two numbers"
        assert tool.category == "math"
        assert len(tool.parameters) == 2

    def test_tool_parameter_extraction(self):
        """Test parameter extraction from function signature."""
        registry = ToolRegistry()
        
        def complex_tool(
            required_str: str,
            required_int: int,
            optional_float: float = 1.0,
            optional_bool: bool = True,
        ) -> str:
            return "done"
        
        tool = registry.register_function(complex_tool, name="complex")
        
        param_names = {p.name for p in tool.parameters}
        assert "required_str" in param_names
        assert "required_int" in param_names
        assert "optional_float" in param_names
        assert "optional_bool" in param_names
        
        # Check required flags
        for param in tool.parameters:
            if param.name in ("required_str", "required_int"):
                assert param.required is True
            else:
                assert param.required is False

    def test_tool_unregistration(self):
        """Test tool unregistration."""
        registry = ToolRegistry()
        
        def temp_tool() -> str:
            return "temp"
        
        registry.register_function(temp_tool, name="temp_tool")
        assert registry.get("temp_tool") is not None
        
        registry.unregister("temp_tool")
        assert registry.get("temp_tool") is None

    def test_tool_enable_disable(self):
        """Test tool enable/disable."""
        registry = ToolRegistry()
        
        def test_tool() -> str:
            return "test"
        
        registry.register_function(test_tool, name="enable_test")
        
        registry.disable("enable_test")
        tools = registry.get_tool_definitions()
        assert not any(t.name == "enable_test" for t in tools)
        
        registry.enable("enable_test")
        tools = registry.get_tool_definitions()
        assert any(t.name == "enable_test" for t in tools)

    def test_tool_categories(self):
        """Test tool categories."""
        registry = ToolRegistry()
        
        def cat1_tool() -> str:
            return "cat1"
        
        def cat2_tool() -> str:
            return "cat2"
        
        registry.register_function(cat1_tool, name="cat1_tool", category="category1")
        registry.register_function(cat2_tool, name="cat2_tool", category="category2")
        
        categories = registry.list_categories()
        assert "category1" in categories
        assert "category2" in categories
        
        cat1_tools = registry.list_tools(category="category1")
        assert len(cat1_tools) == 1
        assert cat1_tools[0].name == "cat1_tool"


class TestToolDiscovery:
    """Test tool discovery and schema generation."""

    def test_tool_definition_to_provider_format(self):
        """Test conversion to provider tool definition format."""
        registry = ToolRegistry()
        
        def schema_tool(name: str, count: int = 1) -> str:
            return name * count
        
        registry.register_function(schema_tool, name="schema_tool")
        
        provider_defs = registry.get_tool_definitions()
        assert len(provider_defs) == 1
        
        defn = provider_defs[0]
        assert defn.name == "schema_tool"
        assert "properties" in defn.parameters
        assert "name" in defn.parameters["properties"]
        assert "count" in defn.parameters["properties"]
        assert defn.parameters["required"] == ["name"]

    def test_tool_schema_types(self):
        """Test various parameter types in schema."""
        registry = ToolRegistry()
        
        def typed_tool(
            string_param: str,
            int_param: int,
            float_param: float,
            bool_param: bool,
            list_param: list,
            dict_param: dict,
        ) -> str:
            return "done"
        
        registry.register_function(typed_tool, name="typed_tool")
        
        provider_defs = registry.get_tool_definitions()
        defn = provider_defs[0]
        
        props = defn.parameters["properties"]
        assert props["string_param"]["type"] == "string"
        assert props["int_param"]["type"] == "integer"
        assert props["float_param"]["type"] == "number"
        assert props["bool_param"]["type"] == "boolean"
        assert props["list_param"]["type"] == "array"
        assert props["dict_param"]["type"] == "object"


class TestToolExecution:
    """Test tool execution."""

    @pytest.mark.asyncio
    async def test_sync_tool_execution(self):
        """Test synchronous tool execution."""
        registry = ToolRegistry()
        
        def sync_tool(x: int, y: int) -> int:
            return x + y
        
        registry.register_function(sync_tool, name="sync_add")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "sync_add", "arguments": '{"x": 5, "y": 3}'}
        })
        
        assert result.success
        assert result.result == 8

    @pytest.mark.asyncio
    async def test_async_tool_execution(self):
        """Test asynchronous tool execution."""
        registry = ToolRegistry()
        
        async def async_tool(x: int, y: int) -> int:
            await asyncio.sleep(0.01)
            return x * y
        
        registry.register_function(async_tool, name="async_mul")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "async_mul", "arguments": '{"x": 6, "y": 7}'}
        })
        
        assert result.success
        assert result.result == 42

    @pytest.mark.asyncio
    async def test_tool_execution_with_context(self):
        """Test tool execution with additional context."""
        registry = ToolRegistry()
        
        def context_tool(value: int, multiplier: int = 1) -> int:
            return value * multiplier
        
        registry.register_function(context_tool, name="context_tool")
        
        executor = ToolExecutor(registry)
        # Pass multiplier via context
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "context_tool", "arguments": '{"value": 5}'}
        }, multiplier=10)
        
        assert result.success
        assert result.result == 50

    @pytest.mark.asyncio
    async def test_tool_not_found(self):
        """Test handling of unknown tool."""
        registry = ToolRegistry()
        executor = ToolExecutor(registry)
        
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "nonexistent", "arguments": "{}"}
        })
        
        assert not result.success
        assert "not found" in result.error.lower()

    @pytest.mark.asyncio
    async def test_disabled_tool_execution(self):
        """Test disabled tool cannot be executed."""
        registry = ToolRegistry()
        
        def disabled_tool() -> str:
            return "disabled"
        
        registry.register_function(disabled_tool, name="disabled_tool")
        registry.disable("disabled_tool")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "disabled_tool", "arguments": "{}"}
        })
        
        assert not result.success
        assert "disabled" in result.error.lower()

    @pytest.mark.asyncio
    async def test_tool_timeout(self):
        """Test tool execution timeout."""
        registry = ToolRegistry()
        
        async def slow_tool(delay: float = 1.0) -> str:
            await asyncio.sleep(delay)
            return "done"
        
        registry.register_function(slow_tool, name="slow_tool")
        
        executor = ToolExecutor(registry, default_timeout=0.1)
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "slow_tool", "arguments": '{"delay": 0.5}'}
        })
        
        assert not result.success
        assert "timed out" in result.error.lower()

    @pytest.mark.asyncio
    async def test_tool_exception_handling(self):
        """Test tool exception handling."""
        registry = ToolRegistry()
        
        def failing_tool() -> str:
            raise ValueError("Tool failed!")
        
        registry.register_function(failing_tool, name="failing_tool")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_1",
            "function": {"name": "failing_tool", "arguments": "{}"}
        })
        
        assert not result.success
        assert "Tool failed!" in result.error

    @pytest.mark.asyncio
    async def test_parallel_tool_execution(self):
        """Test parallel tool execution."""
        registry = ToolRegistry()
        
        def tool_a() -> str:
            return "A"
        
        def tool_b() -> str:
            return "B"
        
        def tool_c() -> str:
            return "C"
        
        registry.register_function(tool_a, name="tool_a")
        registry.register_function(tool_b, name="tool_b")
        registry.register_function(tool_c, name="tool_c")
        
        executor = ToolExecutor(registry)
        results = await executor.execute_parallel([
            {"id": "call_1", "function": {"name": "tool_a", "arguments": "{}"}},
            {"id": "call_2", "function": {"name": "tool_b", "arguments": "{}"}},
            {"id": "call_3", "function": {"name": "tool_c", "arguments": "{}"}},
        ])
        
        assert len(results) == 3
        assert all(r.success for r in results)
        assert {r.result for r in results} == {"A", "B", "C"}

    @pytest.mark.asyncio
    async def test_sequential_tool_execution(self):
        """Test sequential tool execution."""
        registry = ToolRegistry()
        
        def tool_1() -> str:
            return "1"
        
        def tool_2() -> str:
            return "2"
        
        registry.register_function(tool_1, name="tool_1")
        registry.register_function(tool_2, name="tool_2")
        
        executor = ToolExecutor(registry)
        results = await executor.execute_sequential([
            {"id": "call_1", "function": {"name": "tool_1", "arguments": "{}"}},
            {"id": "call_2", "function": {"name": "tool_2", "arguments": "{}"}},
        ])
        
        assert len(results) == 2
        assert all(r.success for r in results)

    @pytest.mark.asyncio
    async def test_sequential_stop_on_error(self):
        """Test sequential execution stops on error."""
        registry = ToolRegistry()
        
        def good_tool() -> str:
            return "good"
        
        def bad_tool() -> str:
            raise ValueError("Bad!")
        
        def never_called() -> str:
            return "never"
        
        registry.register_function(good_tool, name="good_tool")
        registry.register_function(bad_tool, name="bad_tool")
        registry.register_function(never_called, name="never_called")
        
        executor = ToolExecutor(registry)
        results = await executor.execute_sequential([
            {"id": "call_1", "function": {"name": "good_tool", "arguments": "{}"}},
            {"id": "call_2", "function": {"name": "bad_tool", "arguments": "{}"}},
            {"id": "call_3", "function": {"name": "never_called", "arguments": "{}"}},
        ], stop_on_error=True)
        
        assert len(results) == 2  # Stops after error
        assert results[0].success
        assert not results[1].success


class TestToolDispatcher:
    """Test tool dispatch with middleware."""

    @pytest.mark.asyncio
    async def test_dispatcher_middleware(self):
        """Test dispatcher middleware pipeline."""
        registry = ToolRegistry()
        
        def simple_tool(x: int) -> int:
            return x * 2
        
        registry.register_function(simple_tool, name="simple_tool")
        
        dispatcher = ToolDispatcher(registry)
        
        # Add middleware that modifies arguments
        def pre_middleware(tool_call, context, phase):
            if phase == "pre":
                args = tool_call.get("function", {}).get("arguments", "{}")
                import json
                parsed = json.loads(args)
                parsed["x"] = parsed["x"] + 1
                tool_call["function"]["arguments"] = json.dumps(parsed)
            return tool_call
        
        dispatcher.add_middleware(pre_middleware)
        
        result = await dispatcher.dispatch({
            "id": "call_1",
            "function": {"name": "simple_tool", "arguments": '{"x": 5}'}
        })
        
        assert result.success
        assert result.result == 12  # (5+1) * 2


class TestToolGuardrails:
    """Test tool guardrails and policies."""

    def test_default_guardrails(self):
        """Test default guardrails creation."""
        guardrails = create_default_guardrails()
        assert guardrails is not None
        
        # Check default policies
        allowed, error = asyncio.run(guardrails.enforce("read_file", "file", {}))
        assert allowed  # read_file should be allowed
        
        # Check dangerous tool denied
        allowed, error = asyncio.run(guardrails.enforce("exec", "system", {"code": "rm -rf /"}))
        assert not allowed
        assert "denied" in error.lower()

    def test_custom_policy(self):
        """Test custom policy creation."""
        guardrails = ToolGuardrails()
        
        # Add policy requiring approval for file writes
        guardrails.add_policy(ToolPolicy(
            name="require_write_approval",
            tools=["write_file"],
            action=PolicyAction.REQUIRE_APPROVAL,
        ))
        
        allowed, error = asyncio.run(guardrails.enforce("write_file", "file", {"path": "test.txt"}))
        assert not allowed
        assert "approval" in error.lower()

    def test_policy_conditions(self):
        """Test policy with conditions."""
        guardrails = ToolGuardrails()
        
        # Deny commands with specific patterns
        guardrails.add_policy(ToolPolicy(
            name="deny_dangerous_commands",
            tools=["run_command"],
            action=PolicyAction.DENY,
            conditions={
                "command": {"not_in": ["ls", "pwd", "echo"]}
            }
        ))
        
        allowed, error = asyncio.run(guardrails.enforce("run_command", "system", {"command": "rm -rf /"}))
        assert not allowed
        
        allowed, error = asyncio.run(guardrails.enforce("run_command", "system", {"command": "ls"}))
        assert allowed

    def test_approval_callback(self):
        """Test approval callback mechanism."""
        guardrails = ToolGuardrails()
        
        guardrails.add_policy(ToolPolicy(
            name="test_approval",
            tools=["test_tool"],
            action=PolicyAction.REQUIRE_APPROVAL,
        ))
        
        approval_called = []
        
        async def mock_approval(tool_name, args, policy_name):
            approval_called.append((tool_name, args, policy_name))
            return True  # Approve
        
        allowed, error = asyncio.run(guardrails.enforce(
            "test_tool", "test", {"arg": "value"},
            approval_callback=mock_approval
        ))
        
        assert allowed
        assert len(approval_called) == 1


class TestBuiltinTools:
    """Test built-in tools."""

    def setup_method(self):
        """Set up approval callback and workspace for tests."""
        # Allow all operations in tests
        set_approval_callback(lambda op, details: True)
        # Set workspace to temp directory
        import tempfile
        set_workspace_root(tempfile.gettempdir())

    def test_read_file_tool(self):
        """Test read_file tool."""
        import tempfile
        import os
        
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as f:
            f.write("Test content")
            temp_path = f.name
        
        try:
            result = read_file(temp_path)
            assert result == "Test content"
        finally:
            os.unlink(temp_path)

    def test_write_file_tool(self):
        """Test write_file tool."""
        import tempfile
        import os
        
        temp_path = os.path.join(tempfile.gettempdir(), "jet_test_write.txt")
        
        try:
            result = write_file(temp_path, "Written content")
            assert "Written" in result
            
            with open(temp_path, "r") as f:
                assert f.read() == "Written content"
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def test_list_files_tool(self):
        """Test list_files tool."""
        import tempfile
        import os
        
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create test files
            open(os.path.join(tmpdir, "file1.txt"), "w").close()
            open(os.path.join(tmpdir, "file2.py"), "w").close()
            
            result = list_files(tmpdir, "*.txt")
            assert len(result) == 1
            assert result[0].endswith("file1.txt")

    def test_run_command_tool(self):
        """Test run_command tool."""
        result = run_command("echo hello")
        assert result["returncode"] == 0
        assert "hello" in result["stdout"]

    def test_json_parse_tool(self):
        """Test json_parse tool."""
        result = json_parse('{"key": "value", "num": 42}')
        assert result["key"] == "value"
        assert result["num"] == 42

    def test_json_stringify_tool(self):
        """Test json_stringify tool."""
        result = json_stringify({"key": "value", "num": 42})
        assert "key" in result
        assert "value" in result

    def test_current_time_tool(self):
        """Test current_time tool."""
        result = current_time("iso")
        assert "T" in result  # ISO format has T
        
        result = current_time("unix")
        assert result.isdigit()

    def test_calculate_tool(self):
        """Test calculate tool."""
        result = calculate("2 + 3 * 4")
        assert result == 14
        
        result = calculate("(10 + 5) / 3")
        assert result == 5.0

    def test_register_builtin_tools(self):
        """Test registering all builtin tools."""
        registry = ToolRegistry()
        register_builtin_tools(registry)
        
        tools = registry.list_tools()
        tool_names = {t.name for t in tools}
        
        expected = {
            "read_file", "write_file", "list_files", "run_command",
            "http_get", "http_post", "json_parse", "json_stringify",
            "current_time", "calculate"
        }
        
        assert expected.issubset(tool_names)


class TestToolExecutionLogs:
    """Test tool execution logging."""

    @pytest.mark.asyncio
    async def test_tool_result_format(self):
        """Test tool result format for provider."""
        registry = ToolRegistry()
        
        def format_tool() -> str:
            return "Formatted result"
        
        registry.register_function(format_tool, name="format_tool")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_123",
            "function": {"name": "format_tool", "arguments": "{}"}
        })
        
        provider_format = result.to_provider_format()
        assert provider_format["role"] == "tool"
        assert provider_format["tool_call_id"] == "call_123"
        assert provider_format["name"] == "format_tool"
        assert provider_format["content"] == "Formatted result"

    @pytest.mark.asyncio
    async def test_tool_error_format(self):
        """Test tool error format for provider."""
        registry = ToolRegistry()
        
        def error_tool() -> str:
            raise ValueError("Something went wrong")
        
        registry.register_function(error_tool, name="error_tool")
        
        executor = ToolExecutor(registry)
        result = await executor.execute({
            "id": "call_456",
            "function": {"name": "error_tool", "arguments": "{}"}
        })
        
        provider_format = result.to_provider_format()
        assert provider_format["role"] == "tool"
        assert provider_format["tool_call_id"] == "call_456"
        assert "Something went wrong" in provider_format["content"]


class TestToolCancellation:
    """Test tool execution cancellation."""

    @pytest.mark.asyncio
    async def test_executor_close_cancels_running(self):
        """Test closing executor cancels running tools."""
        registry = ToolRegistry()
        
        async def long_tool() -> str:
            await asyncio.sleep(10)
            return "done"
        
        registry.register_function(long_tool, name="long_tool")
        
        executor = ToolExecutor(registry)
        
        # Start execution
        task = asyncio.create_task(executor.execute({
            "id": "call_1",
            "function": {"name": "long_tool", "arguments": "{}"}
        }))
        
        # Give it a moment to start
        await asyncio.sleep(0.01)
        
        # Close executor
        await executor.close()
        
        # Task should be cancelled
        result = await task
        assert not result.success


if __name__ == "__main__":
    pytest.main([__file__, "-v"])