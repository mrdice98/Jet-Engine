"""Plan Executor - Executes plan steps with tool integration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from ..agent import Agent
    from ..tools import ToolExecutor

from ..telemetry import trace_span


@dataclass
class ExecutionContext:
    """Context for plan execution."""
    
    plan_id: str
    step_id: str
    agent_id: str
    session_id: str
    variables: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, Any] = field(default_factory=dict)
    started_at: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def set_variable(self, name: str, value: Any) -> None:
        self.variables[name] = value
    
    def get_variable(self, name: str, default: Any = None) -> Any:
        return self.variables.get(name, default)
    
    def add_artifact(self, name: str, value: Any) -> None:
        self.artifacts[name] = value
    
    def get_artifact(self, name: str, default: Any = None) -> Any:
        return self.artifacts.get(name, default)


class PlanExecutor:
    """Executes plan steps using tools and agents."""
    
    def __init__(self, agent: "Agent", tool_executor: "ToolExecutor"):
        self.agent = agent
        self.tool_executor = tool_executor
        self._logger = agent._logger
        self._contexts: dict[str, ExecutionContext] = {}
    
    async def execute_step(
        self,
        step: Any,  # PlanStep
        context: Optional[ExecutionContext] = None,
    ) -> Any:
        """Execute a single plan step."""
        with trace_span(f"execute_step_{step.step_id}"):
            # Create or get execution context
            if context is None:
                context = ExecutionContext(
                    plan_id=step.step_id,  # Will be updated
                    step_id=step.step_id,
                    agent_id=self.agent.config.agent_id,
                    session_id=self.agent.session.session_id,
                )
            
            self._contexts[step.step_id] = context
            
            # Mark step as in progress
            step.status = "in_progress"
            step.started_at = datetime.now()
            
            try:
                # Build prompt for this step
                prompt = self._build_step_prompt(step, context)
                
                # Execute using agent
                from ..providers import ChatCompletionRequest, ChatMessage
                
                request = ChatCompletionRequest(
                    model=self.agent.config.default_model,
                    messages=self.agent.get_history() + [
                        ChatMessage(role="user", content=prompt)
                    ],
                    temperature=0.7,
                    max_tokens=4000,
                    tools=self.agent.tool_registry.get_tool_definitions() if hasattr(self.agent, 'tool_registry') else None,
                )
                
                completion = await self.agent.provider.chat_completion(request)
                
                # Process response
                result = None
                if completion.choices:
                    choice = completion.choices[0]
                    if "message" in choice:
                        msg = choice["message"]
                        content = msg.get("content", "") or ""
                        tool_calls = msg.get("tool_calls", [])
                        
                        # Execute tool calls if any
                        if tool_calls:
                            tool_results = await self.tool_executor.execute_parallel(tool_calls)
                            
                            # Add tool results to session
                            for tr in tool_results:
                                self.agent.session.messages.append(ChatMessage(
                                    role="tool",
                                    content=tr.get("content", ""),
                                    tool_call_id=tr.get("tool_call_id"),
                                    name=tr.get("name"),
                                ))
                            
                            # Store artifacts from tool results
                            for tr in tool_results:
                                if tr.get("name"):
                                    context.add_artifact(f"tool_{tr['name']}", tr.get("content"))
                        
                        result = {
                            "content": content,
                            "tool_calls": tool_calls,
                            "usage": completion.usage,
                        }
                
                # Mark step completed
                step.status = "completed"
                step.completed_at = datetime.now()
                
                return result
                
            except Exception as e:
                step.status = "failed"
                step.error = str(e)
                step.completed_at = datetime.now()
                self._logger.error(f"Step {step.step_id} failed: {e}")
                raise
    
    def _build_step_prompt(self, step: Any, context: ExecutionContext) -> str:
        """Build prompt for executing a step."""
        prompt = f"""Execute the following step:

Step: {step.description}
Expected Outcome: {step.expected_outcome}
Required Tools: {', '.join(step.required_tools) if step.required_tools else 'None'}

"""
        
        # Add context variables
        if context.variables:
            prompt += "Context Variables:\n"
            for k, v in context.variables.items():
                prompt += f"  {k}: {v}\n"
            prompt += "\n"
        
        # Add artifacts from previous steps
        if context.artifacts:
            prompt += "Available Artifacts:\n"
            for k, v in context.artifacts.items():
                prompt += f"  {k}: {str(v)[:200]}\n"
            prompt += "\n"
        
        prompt += "Proceed with executing this step. Use tools as needed."
        
        return prompt
    
    def get_context(self, step_id: str) -> Optional[ExecutionContext]:
        """Get execution context for a step."""
        return self._contexts.get(step_id)
    
    def create_context(self, plan_id: str, step_id: str) -> ExecutionContext:
        """Create a new execution context."""
        context = ExecutionContext(
            plan_id=plan_id,
            step_id=step_id,
            agent_id=self.agent.config.agent_id,
            session_id=self.agent.session.session_id,
        )
        self._contexts[step_id] = context
        return context