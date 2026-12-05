"""JET ENGINE Phase 1.5 - API Tests"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jet_engine.api import create_app, get_key_manager
from jet_engine import Orchestrator, Agent, create_agent_config
from jet_engine.providers.base import ChatCompletionResponse


@pytest.fixture
def test_orchestrator():
    """Create test orchestrator with mock agent."""
    orch = Orchestrator()
    
    config = create_agent_config(
        agent_id="test-agent",
        name="Test Agent",
        system_instructions="You are a test agent.",
        default_provider="openai",
        default_model="gpt-4o",
    )
    agent = Agent(config)
    orch.register_agent(agent)
    
    # Create a mock provider directly instead of using patch
    from unittest.mock import AsyncMock, MagicMock
    from jet_engine.providers.base import ChatCompletionResponse
    
    mock_provider = MagicMock()
    mock_response = MagicMock()
    mock_response.choices = [{"message": {"content": "Test response"}}]
    mock_response.model = "gpt-4o"
    mock_response.usage = {"total_tokens": 10}
    mock_provider.chat_completion = AsyncMock(return_value=mock_response)
    
    # Also mock streaming
    async def mock_stream(*args, **kwargs):
        yield ChatCompletionResponse(
            id="test-id",
            model="gpt-4o",
            choices=[{"delta": {"content": "Test "}}],
            usage={"total_tokens": 5}
        )
        yield ChatCompletionResponse(
            id="test-id",
            model="gpt-4o",
            choices=[{"delta": {"content": "response"}}],
            usage={"total_tokens": 5}
        )
    mock_provider.chat_completion_stream = mock_stream
    
    agent._initialized = True
    agent._provider = mock_provider
    
    yield orch


@pytest.fixture
def api_key(test_orchestrator):
    """Create a test API key with all scopes."""
    key_manager = get_key_manager()
    # Generate key with all scopes needed for tests
    raw_key = key_manager.generate_key(
        name="test-key",
        scopes=["admin", "agent:read", "agent:write", "agent:execute", "session:read", "session:write", "config:write"],
    )
    yield raw_key
    # Cleanup - revoke the key
    key_manager.revoke_key(raw_key)


@pytest.fixture
def app(test_orchestrator):
    """Create test app with test orchestrator."""
    import jet_engine.api as api_module
    
    # Override the global orchestrator
    api_module._orchestrator = test_orchestrator
    
    app = create_app()
    yield app
    
    # Cleanup
    api_module._orchestrator = None


@pytest.fixture
def client(app, api_key):
    """Create test client with API key header."""
    client = TestClient(app)
    client.headers["X-API-Key"] = api_key
    return client


@pytest.fixture
def unauthenticated_client(app):
    """Create test client without API key."""
    return TestClient(app)


class TestHealthEndpoint:
    """Test health check endpoint."""

    def test_health_check(self, client):
        """Test health endpoint returns healthy status."""
        response = client.get("/health")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] == "healthy"
        assert "version" in data
        assert "agents" in data
        assert "active_sessions" in data


class TestAgentManagement:
    """Test agent management endpoints."""

    def test_create_agent(self, client):
        """Test agent creation endpoint."""
        response = client.post("/agents", json={
            "agent_id": "new-agent",
            "name": "New Agent",
            "system_instructions": "You are a new agent.",
            "default_provider": "openai",
            "default_model": "gpt-4o",
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["agent_id"] == "new-agent"
        assert data["status"] == "created"

    def test_list_agents(self, client):
        """Test list agents endpoint."""
        response = client.get("/agents")
        assert response.status_code == 200
        
        data = response.json()
        assert isinstance(data, list)
        assert "test-agent" in data

    def test_get_agent(self, client):
        """Test get agent endpoint."""
        response = client.get("/agents/test-agent")
        assert response.status_code == 200
        
        data = response.json()
        assert data["agent_id"] == "test-agent"
        assert data["name"] == "Test Agent"
        assert data["default_provider"] == "openai"
        assert data["default_model"] == "gpt-4o"

    def test_get_nonexistent_agent(self, client):
        """Test get nonexistent agent returns 404."""
        response = client.get("/agents/nonexistent")
        assert response.status_code == 404


class TestAgentExecution:
    """Test agent execution endpoints."""

    def test_run_agent(self, client):
        """Test run agent endpoint."""
        response = client.post("/agents/test-agent/run", json={
            "message": "Hello, agent!",
            "model": "gpt-4o",
            "temperature": 0.7,
            "max_tokens": 100,
        })
        
        assert response.status_code == 200
        data = response.json()
        assert "content" in data
        assert data["model"] == "gpt-4o"
        assert data["provider"] == "openai"
        assert "usage" in data
        assert "session_id" in data

    def test_run_agent_with_session(self, client):
        """Test run agent with session ID."""
        response = client.post("/agents/test-agent/run", json={
            "message": "Hello with session",
            "session_id": "test-session-123",
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "test-session-123"

    def test_run_agent_stream(self, client):
        """Test streaming agent execution."""
        response = client.post("/agents/test-agent/run/stream", json={
            "message": "Stream test",
            "stream": True,
        })
        
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
        
        # Read streaming response
        content = response.text
        assert "data:" in content

    def test_run_nonexistent_agent(self, client):
        """Test run nonexistent agent returns 404."""
        response = client.post("/agents/nonexistent/run", json={
            "message": "Test",
        })
        assert response.status_code == 404


class TestSessionManagement:
    """Test session management endpoints."""

    def test_create_session(self, client):
        """Test session creation endpoint."""
        response = client.post("/sessions", json={
            "agent_id": "test-agent",
        })
        
        assert response.status_code == 200
        data = response.json()
        assert "session_id" in data
        assert data["agent_id"] == "test-agent"

    def test_create_session_with_id(self, client):
        """Test session creation with custom ID."""
        response = client.post("/sessions", json={
            "agent_id": "test-agent",
            "session_id": "custom-session-id",
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "custom-session-id"

    def test_get_session_not_implemented(self, client):
        """Test get session returns 501 (not implemented)."""
        response = client.get("/sessions/test-session")
        assert response.status_code == 501

    def test_delete_session_not_implemented(self, client):
        """Test delete session returns 501 (not implemented)."""
        response = client.delete("/sessions/test-session")
        assert response.status_code == 501


class TestConfigurationEndpoint:
    """Test configuration loading endpoint."""

    def test_load_config_not_implemented(self, client):
        """Test config loading endpoint."""
        # This would need a real config file
        # For now, test it exists - send as query param
        response = client.post("/config/load?config_path=nonexistent.yaml")
        # Should fail with 400 or 501
        assert response.status_code in (400, 501)


class TestProviderEndpoints:
    """Test provider-related endpoints (if implemented)."""

    # These would be additional endpoints
    # For now, we test the basic structure

    def test_openapi_docs(self, client):
        """Test OpenAPI docs are accessible."""
        response = client.get("/docs")
        assert response.status_code == 200
        assert "swagger" in response.text.lower() or "openapi" in response.text.lower()

    def test_openapi_json(self, client):
        """Test OpenAPI JSON spec."""
        response = client.get("/openapi.json")
        assert response.status_code == 200
        spec = response.json()
        assert "openapi" in spec
        assert "paths" in spec


class TestAPIErrorHandling:
    """Test API error handling."""

    def test_invalid_json(self, client):
        """Test invalid JSON handling."""
        response = client.post(
            "/agents/test-agent/run",
            content="not valid json",
            headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422

    def test_missing_required_fields(self, client):
        """Test missing required fields."""
        response = client.post("/agents/test-agent/run", json={})
        assert response.status_code == 422

    def test_invalid_temperature(self, client):
        """Test invalid temperature value."""
        response = client.post("/agents/test-agent/run", json={
            "message": "Test",
            "temperature": "not-a-number",
        })
        assert response.status_code == 422

    def test_negative_max_tokens(self, client):
        """Test negative max_tokens."""
        response = client.post("/agents/test-agent/run", json={
            "message": "Test",
            "max_tokens": -1,
        })
        assert response.status_code == 422


class TestCORS:
    """Test CORS headers."""

    def test_cors_headers(self, client):
        """Test CORS headers present on health endpoint."""
        # OPTIONS should work with CORS middleware
        response = client.options("/health")
        assert response.status_code == 200
        # CORS headers should be present


class TestConcurrentRequests:
    """Test concurrent request handling."""

    @pytest.mark.asyncio
    async def test_concurrent_agent_runs(self, app, api_key):
        """Test multiple concurrent agent runs."""
        import httpx
        from httpx import ASGITransport
        
        transport = ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers={"X-API-Key": api_key}) as ac:
            tasks = [
                ac.post("/agents/test-agent/run", json={"message": f"Message {i}"})
                for i in range(5)
            ]
            responses = await asyncio.gather(*tasks)
            
            for resp in responses:
                assert resp.status_code == 200
                data = resp.json()
                assert "content" in data


class TestAPIModels:
    """Test API request/response models."""

    def test_agent_create_request_model(self):
        """Test AgentCreateRequest model validation."""
        from jet_engine.api import AgentCreateRequest
        
        req = AgentCreateRequest(
            agent_id="model-test",
            name="Model Test",
            system_instructions="Test",
            default_provider="openai",
            default_model="gpt-4o",
        )
        
        assert req.agent_id == "model-test"
        assert req.default_provider == "openai"

    def test_agent_run_request_model(self):
        """Test AgentRunRequest model validation."""
        from jet_engine.api import AgentRunRequest
        
        req = AgentRunRequest(
            message="Test message",
            session_id="session-123",
            temperature=0.5,
            max_tokens=100,
            stream=False,
        )
        
        assert req.message == "Test message"
        assert req.session_id == "session-123"
        assert req.temperature == 0.5

    def test_agent_run_response_model(self):
        """Test AgentRunResponse model."""
        from jet_engine.api import AgentRunResponse
        
        resp = AgentRunResponse(
            content="Response content",
            model="gpt-4o",
            provider="openai",
            usage={"total_tokens": 10},
            session_id="session-123",
        )
        
        assert resp.content == "Response content"
        assert resp.usage["total_tokens"] == 10

    def test_health_response_model(self):
        """Test HealthResponse model."""
        from jet_engine.api import HealthResponse
        
        resp = HealthResponse(
            status="healthy",
            version="0.1.0",
            agents=2,
            active_sessions=1,
        )
        
        assert resp.status == "healthy"
        assert resp.agents == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])