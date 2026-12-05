"""JET ENGINE API server.

FastAPI-based REST API for agent management and execution.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field
from typing import Any, Optional, List, Dict
import uvicorn

from ..agent import Agent, AgentResponse
from ..config import AgentConfig, load_config
from ..core import Orchestrator, create_orchestrator
from ..telemetry import get_logger, trace_event
from .auth import APIKeyManager, get_key_manager, APIKey


logger = get_logger(__name__)

# API Key header for authentication
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_api_key(
    request: Request,
    x_api_key: Optional[str] = Depends(api_key_header),
) -> APIKey:
    """Validate API key from header.
    
    Health check endpoint is public - no auth required.
    """
    # Skip auth for health check
    if request.url.path == "/health":
        return None
    
    if not x_api_key:
        trace_event("api.auth.missing_key", path=request.url.path)
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Provide X-API-Key header.",
        )
    
    key_manager = get_key_manager()
    api_key = key_manager.validate_key(x_api_key)
    
    if not api_key:
        trace_event("api.auth.invalid_key", path=request.url.path)
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired API key.",
        )
    
    return api_key


def require_scopes(required_scopes: List[str]):
    """Dependency factory for scope-based authorization."""
    async def check_scopes(api_key: APIKey = Depends(get_api_key)) -> APIKey:
        if api_key is None:
            return None  # Public endpoint
        
        missing = set(required_scopes) - api_key.scopes
        if missing:
            trace_event("api.auth.insufficient_scope", 
                       required=list(required_scopes), 
                       has=list(api_key.scopes))
            raise HTTPException(
                status_code=403,
                detail=f"Insufficient scopes. Required: {required_scopes}, missing: {list(missing)}",
            )
        return api_key
    return check_scopes


# Pydantic models for API
class AgentCreateRequest(BaseModel):
    agent_id: str
    name: str
    system_instructions: str
    default_provider: str = "openai"
    default_model: Optional[str] = None
    config: Optional[Dict[str, Any]] = None


class AgentRunRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    model: Optional[str] = None
    provider: Optional[str] = None
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=1)
    stream: bool = False
    tools: Optional[List[Dict[str, Any]]] = None


class AgentRunResponse(BaseModel):
    content: str
    model: str
    provider: str
    usage: Optional[Dict[str, int]] = None
    metadata: Dict[str, Any] = {}
    session_id: Optional[str] = None


class SessionCreateRequest(BaseModel):
    agent_id: str
    session_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class SessionResponse(BaseModel):
    session_id: str
    agent_id: str
    message_count: int
    created_at: float
    updated_at: float


class HealthResponse(BaseModel):
    status: str
    version: str
    agents: int
    active_sessions: int


# Global orchestrator
_orchestrator: Optional[Orchestrator] = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator


def create_app() -> FastAPI:
    """Create the FastAPI application."""
    app = FastAPI(
        title="JET ENGINE API",
        description="REST API for JET ENGINE agent orchestration",
        version="0.1.0",
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health check - PUBLIC (no auth required)
    @app.get("/health", response_model=HealthResponse)
    async def health_check(orchestrator: Orchestrator = Depends(get_orchestrator)):
        stats = orchestrator.get_stats()
        return HealthResponse(
            status="healthy",
            version="0.1.0",
            agents=len(orchestrator.list_agents()),
            active_sessions=stats.active_sessions,
        )

    @app.options("/health")
    async def health_check_options():
        """CORS preflight for health check."""
        return {"status": "ok"}

    # API Key management endpoints (require admin scope)
    @app.post("/auth/keys", dependencies=[Depends(require_scopes(["admin"]))])
    async def create_api_key(
        request: Request,
        name: str,
        expires_in: Optional[int] = None,
        scopes: Optional[List[str]] = None,
        metadata: Optional[Dict[str, str]] = None,
    ):
        """Generate a new API key."""
        key_manager = get_key_manager()
        raw_key = key_manager.generate_key(
            name=name,
            expires_in=expires_in,
            scopes=scopes,
            metadata=metadata,
        )
        return {"key": raw_key, "name": name, "message": "Store this key securely. It will not be shown again."}

    @app.get("/auth/keys", dependencies=[Depends(require_scopes(["admin"]))])
    async def list_api_keys(include_revoked: bool = False):
        """List all API keys (without exposing the actual keys)."""
        key_manager = get_key_manager()
        return key_manager.list_keys(include_revoked=include_revoked)

    @app.post("/auth/keys/revoke", dependencies=[Depends(require_scopes(["admin"]))])
    async def revoke_api_key(name: str):
        """Revoke an API key by name."""
        key_manager = get_key_manager()
        success = key_manager.revoke_key_by_name(name)
        if not success:
            raise HTTPException(status_code=404, detail="Key not found")
        return {"status": "revoked", "name": name}

    @app.post("/auth/keys/rotate", dependencies=[Depends(require_scopes(["admin"]))])
    async def rotate_api_key(name: str, expires_in: Optional[int] = None):
        """Rotate an API key - revoke old and generate new one with same properties."""
        key_manager = get_key_manager()
        # Need to find the key by name first
        keys = key_manager.list_keys(include_revoked=False)
        key_info = next((k for k in keys if k["name"] == name), None)
        if not key_info:
            raise HTTPException(status_code=404, detail="Key not found")
        
        # For rotation, we need the raw key - this is a limitation
        # In practice, admin would provide the current key or we'd store a way to rotate
        raise HTTPException(status_code=501, detail="Rotation requires current key. Use /auth/keys/revoke and create new.")

    # Agent management - PROTECTED (require agent:read scope)
    @app.post("/agents", response_model=Dict[str, str], dependencies=[Depends(require_scopes(["agent:write"]))])
    async def create_agent(request: AgentCreateRequest, orchestrator: Orchestrator = Depends(get_orchestrator)):
        try:
            agent = await orchestrator.create_agent(
                agent_id=request.agent_id,
                name=request.name,
                system_instructions=request.system_instructions,
                default_provider=request.default_provider,
                default_model=request.default_model,
            )
            if request.config:
                # Apply additional config
                pass
            return {"agent_id": agent.config.agent_id, "status": "created"}
        except Exception as e:
            logger.error(f"Failed to create agent: {e}")
            raise HTTPException(status_code=400, detail=str(e))

    @app.get("/agents", response_model=List[str], dependencies=[Depends(require_scopes(["agent:read"]))])
    async def list_agents(orchestrator: Orchestrator = Depends(get_orchestrator)):
        return orchestrator.list_agents()

    @app.get("/agents/{agent_id}", dependencies=[Depends(require_scopes(["agent:read"]))])
    async def get_agent(agent_id: str, orchestrator: Orchestrator = Depends(get_orchestrator)):
        agent = orchestrator.get_agent(agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")
        return {
            "agent_id": agent.config.agent_id,
            "name": agent.config.name,
            "default_provider": agent.config.default_provider,
            "default_model": agent.config.default_model,
        }

    @app.delete("/agents/{agent_id}", dependencies=[Depends(require_scopes(["agent:write"]))])
    async def delete_agent(agent_id: str, orchestrator: Orchestrator = Depends(get_orchestrator)):
        # Would need to implement agent removal
        raise HTTPException(status_code=501, detail="Not implemented")

    # Agent execution - PROTECTED (require agent:execute scope)
    @app.post("/agents/{agent_id}/run", response_model=AgentRunResponse, dependencies=[Depends(require_scopes(["agent:execute"]))])
    async def run_agent(
        agent_id: str,
        request: AgentRunRequest,
        orchestrator: Orchestrator = Depends(get_orchestrator),
    ):
        agent = orchestrator.get_agent(agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        try:
            response = await orchestrator.run(
                agent_id=agent_id,
                message=request.message,
                session_id=request.session_id,
                model=request.model,
                provider=request.provider,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                stream=request.stream,
                tools=request.tools,
            )
            return AgentRunResponse(
                content=response.content,
                model=response.model,
                provider=response.provider,
                usage=response.usage,
                metadata=response.metadata,
                session_id=response.session_id,
            )
        except Exception as e:
            logger.error(f"Agent run failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/agents/{agent_id}/run/stream", dependencies=[Depends(require_scopes(["agent:execute"]))])
    async def run_agent_stream(
        agent_id: str,
        request: AgentRunRequest,
        orchestrator: Orchestrator = Depends(get_orchestrator),
    ):
        from fastapi.responses import StreamingResponse
        
        agent = orchestrator.get_agent(agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        async def generate():
            try:
                async for chunk in orchestrator.run_stream(
                    agent_id=agent_id,
                    message=request.message,
                    session_id=request.session_id,
                    model=request.model,
                    provider=request.provider,
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                    tools=request.tools,
                ):
                    yield f"data: {chunk}\n\n"
            except Exception as e:
                yield f"data: Error: {e}\n\n"

        return StreamingResponse(generate(), media_type="text/event-stream")

    # Session management - PROTECTED (require session:read/write scopes)
    @app.post("/sessions", response_model=SessionResponse, dependencies=[Depends(require_scopes(["session:write"]))])
    async def create_session(request: SessionCreateRequest, orchestrator: Orchestrator = Depends(get_orchestrator)):
        agent = orchestrator.get_agent(request.agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        session_id = request.session_id or ""
        # Session would be created during run
        return SessionResponse(
            session_id=session_id,
            agent_id=request.agent_id,
            message_count=0,
            created_at=0,
            updated_at=0,
        )

    @app.get("/sessions/{session_id}", response_model=SessionResponse, dependencies=[Depends(require_scopes(["session:read"]))])
    async def get_session(session_id: str, orchestrator: Orchestrator = Depends(get_orchestrator)):
        # Would load from session store
        raise HTTPException(status_code=501, detail="Not implemented")

    @app.delete("/sessions/{session_id}", dependencies=[Depends(require_scopes(["session:write"]))])
    async def delete_session(session_id: str, orchestrator: Orchestrator = Depends(get_orchestrator)):
        raise HTTPException(status_code=501, detail="Not implemented")

    # Configuration - PROTECTED (require config:write scope)
    @app.post("/config/load", dependencies=[Depends(require_scopes(["config:write"]))])
    async def load_config_endpoint(config_path: str, orchestrator: Orchestrator = Depends(get_orchestrator)):
        try:
            agent = await orchestrator.create_agent_from_config(config_path)
            return {"agent_id": agent.config.agent_id, "status": "loaded"}
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    return app


def run_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    reload: bool = False,
) -> None:
    """Run the API server."""
    app = create_app()
    uvicorn.run(app, host=host, port=port, reload=reload)


if __name__ == "__main__":
    run_server()