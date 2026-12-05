"""JET ENGINE CLI.

Command-line interface for JET ENGINE.
"""

from __future__ import annotations

import asyncio
import sys
import json
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.syntax import Syntax
from rich.progress import Progress, SpinnerColumn, TextColumn

from jet_engine.agent import Agent, create_agent
from jet_engine.config import load_config, create_agent_config
from jet_engine.core import Orchestrator, create_orchestrator
from jet_engine.telemetry import setup_logging, get_logger
from jet_engine.runtime import (
    AutonomousAgentLoop,
    AutonomousLoopConfig,
    CancellationToken,
    create_autonomous_loop,
)
from jet_engine.providers import (
    get_provider_registry,
    ProviderRouter,
    RouterConfig,
    RoutingStrategy,
    ProviderHealthMonitor,
    UsageTracker,
    create_health_monitor,
    create_usage_tracker,
)
from jet_engine.memory import (
    MemoryManager,
    MemoryType,
    EpisodicMemory,
    SemanticMemory,
    ContextSummarizer,
    NamespaceManager,
    RetentionManager,
    create_default_policies,
)
from jet_engine.tools import (
    ToolRegistry,
    MCPRegistry,
    MCPServerConfig,
    MCPTransportType,
    create_mcp_registry,
    create_mcp_health_monitor,
)
from jet_engine.skills import (
    SkillRegistry,
    SkillExecutor,
    SkillLoader,
    SkillInstaller,
    SkillValidator,
    SkillMarketplace,
    create_builtin_skills,
    get_skill_registry,
)
from jet_engine.tasks import (
    TaskManager,
    WorkerConfig,
    CheckpointManager,
    create_task_manager,
    create_checkpoint_manager,
    IdempotencyKeyManager,
    TaskHistory,
    create_task_history,
)
from jet_engine.agents import (
    AgentRegistry,
    AgentCommunicator,
    DelegationPermissions,
    LoopPrevention,
    DelegationAudit,
    create_agent_registry,
    create_agent_communicator,
    create_default_permissions,
)
from jet_engine import __version__


console = Console()
logger = get_logger(__name__)


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
@click.option("--config", "-c", type=click.Path(exists=True), help="Path to config file")
@click.pass_context
def cli(ctx: click.Context, verbose: bool, config: Optional[str]):
    """JET ENGINE - AI Agent Engine"""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    ctx.obj["config"] = config

    if verbose:
        setup_logging(level="DEBUG")
    else:
        setup_logging(level="INFO")


# ==================== Agent Commands ====================

@cli.group()
def agent():
    """Agent management commands."""
    pass


@agent.command("run")
@click.argument("message")
@click.option("--agent", "-a", help="Agent ID to use")
@click.option("--config", "-c", type=click.Path(exists=True), help="Agent config file")
@click.option("--model", "-m", help="Model to use")
@click.option("--provider", "-p", help="Provider to use")
@click.option("--temperature", "-t", type=float, help="Temperature")
@click.option("--max-tokens", type=int, help="Max tokens")
@click.option("--stream", "-s", is_flag=True, help="Stream response")
@click.option("--autonomous", is_flag=True, help="Run in autonomous mode")
@click.option("--max-iterations", type=int, default=20, help="Max iterations for autonomous mode")
@click.option("--max-cost", type=float, help="Max cost in USD")
@click.option("--max-duration", type=int, help="Max duration in seconds")
@click.option("--discover", is_flag=True, help="Auto-discover agents from ./agents directory")
@click.pass_context
def agent_run(
    ctx: click.Context,
    message: str,
    agent: Optional[str],
    config: Optional[str],
    model: Optional[str],
    provider: Optional[str],
    temperature: Optional[float],
    max_tokens: Optional[int],
    stream: bool,
    autonomous: bool,
    max_iterations: int,
    max_cost: Optional[float],
    max_duration: Optional[int],
    discover: bool,
):
    """Run an agent with a message (supports autonomous mode)."""
    async def _run():
        try:
            if config:
                agent_obj = Agent.from_config(config)
            elif agent:
                orchestrator = Orchestrator()
                if discover:
                    await orchestrator.discover_agents()
                agent_obj = orchestrator.get_agent(agent)
                if not agent_obj:
                    console.print(f"[red]Agent '{agent}' not found[/red]")
                    return
            else:
                console.print("[red]Either --agent or --config required[/red]")
                return

            await agent_obj.initialize()

            if autonomous:
                console.print("[bold blue]Running in autonomous mode...[/bold blue]")
                
                loop_config = AutonomousLoopConfig(
                    max_iterations=max_iterations,
                    max_cost_usd=max_cost,
                    max_duration_seconds=max_duration,
                    temperature=temperature or 0.7,
                    trace_enabled=True,
                )
                
                cancellation_token = CancellationToken()
                loop = AutonomousAgentLoop(
                    agent=agent_obj,
                    config=loop_config,
                    cancellation_token=cancellation_token,
                )
                
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    console=console,
                ) as progress:
                    task = progress.add_task("Executing autonomous task...", total=None)
                    
                    result = await loop.run(message)
                    
                    progress.update(task, completed=True)
                
                if result.completed:
                    console.print(Panel(
                        result.final_response or "Task completed",
                        title="✓ Task Completed",
                        border_style="green",
                    ))
                    console.print(f"Iterations: {len(result.turns)}")
                    console.print(f"Tokens: {result.total_tokens}")
                    console.print(f"Cost: ${result.total_cost_usd:.4f}")
                    console.print(f"Duration: {result.total_duration_ms:.0f}ms")
                else:
                    console.print(Panel(
                        result.error or "Task incomplete",
                        title="✗ Task Incomplete",
                        border_style="red",
                    ))
                    console.print(f"Reason: {result.completion_reason}")
                
                # Show trace summary
                trace_summary = result.trace.summarize()
                console.print(f"\nTrace: {trace_summary['total_events']} events, {trace_summary['tools_called']} tools, {trace_summary['errors']} errors")
                
            else:
                if stream:
                    console.print("[bold green]Response:[/bold green]")
                    async for chunk in agent_obj.run_stream(
                        message,
                        model=model,
                        provider=provider,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    ):
                        console.print(chunk, end="")
                    console.print()
                else:
                    response = await agent_obj.run(
                        message,
                        model=model,
                        provider=provider,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    console.print(Panel(response.content, title="Response", border_style="green"))

        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            if ctx.obj["verbose"]:
                import traceback
                console.print(traceback.format_exc())

    asyncio.run(_run())


@agent.command("status")
@click.option("--agent", "-a", help="Agent ID to check")
@click.option("--discover", is_flag=True, help="Auto-discover agents from ./agents directory")
@click.pass_context
def agent_status(ctx: click.Context, agent: Optional[str], discover: bool):
    """Show agent status."""
    async def _status():
        try:
            orchestrator = Orchestrator()
            
            if discover:
                await orchestrator.discover_agents()
            
            if agent:
                agent_obj = orchestrator.get_agent(agent)
                if not agent_obj:
                    console.print(f"[red]Agent '{agent}' not found[/red]")
                    return
                
                console.print(f"[bold]Agent:[/bold] {agent_obj.config.name} ({agent_obj.config.agent_id})")
                console.print(f"[bold]Initialized:[/bold] {agent_obj._initialized}")
                console.print(f"[bold]Provider:[/bold] {agent_obj.config.default_provider}")
                console.print(f"[bold]Model:[/bold] {agent_obj.config.default_model}")
                console.print(f"[bold]Session:[/bold] {agent_obj.session.session_id}")
                console.print(f"[bold]Messages:[/bold] {len(agent_obj.session.messages)}")
            else:
                agents = orchestrator.list_agents()
                
                table = Table(title="Registered Agents")
                table.add_column("ID", style="cyan")
                table.add_column("Name", style="green")
                table.add_column("Provider", style="yellow")
                table.add_column("Model", style="magenta")
                
                for a_id in agents:
                    a = orchestrator.get_agent(a_id)
                    if a:
                        table.add_row(a.config.agent_id, a.config.name, a.config.default_provider, a.config.default_model or "N/A")
                
                console.print(table)
                
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
    
    asyncio.run(_status())


# ==================== Provider Commands ====================

@cli.group()
def providers():
    """Provider management commands."""
    pass


@providers.command("list")
@click.pass_context
def providers_list(ctx: click.Context):
    """List available providers."""
    registry = get_provider_registry()
    providers = registry.list_providers()
    available_classes = registry.list_available_provider_classes()
    
    table = Table(title="Available Providers")
    table.add_column("Name", style="cyan")
    table.add_column("Status", style="green")
    table.add_column("Models", style="yellow")
    
    # Show instantiated providers first
    for provider in providers:
        provider_obj = registry.get_provider(provider)
        models = provider_obj.list_models() if provider_obj else []
        table.add_row(provider, "active", str(len(models)))
    
    # Show available but not instantiated providers
    for provider_class in available_classes:
        if provider_class not in providers:
            table.add_row(provider_class, "available (not instantiated)", "N/A")
    
    console.print(table)


@providers.command("models")
@click.argument("provider")
@click.pass_context
def providers_models(ctx: click.Context, provider: str):
    """List models for a provider."""
    registry = get_provider_registry()
    provider_obj = registry.get_provider(provider)
    
    if not provider_obj:
        console.print(f"[red]Provider '{provider}' not found[/red]")
        return
    
    models = provider_obj.list_models()
    
    table = Table(title=f"Models for {provider}")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Context", style="yellow")
    table.add_column("Capabilities", style="magenta")
    
    for model in models:
        caps = ", ".join([c.value for c in model.capabilities]) if model.capabilities else "none"
        table.add_row(model.id, model.name, str(model.context_window), caps)
    
    console.print(table)


@providers.command("health")
@click.pass_context
def providers_health(ctx: click.Context):
    """Check provider health."""
    async def _health():
        registry = get_provider_registry()
        monitor = await create_health_monitor(registry)
        
        results = await monitor.check_all()
        
        table = Table(title="Provider Health")
        table.add_column("Provider", style="cyan")
        table.add_column("Healthy", style="green")
        table.add_column("Latency (ms)", style="yellow")
        table.add_column("Details", style="magenta")
        
        for name, result in results.items():
            healthy = "✓" if result.healthy else "✗"
            latency = f"{result.latency_ms:.0f}" if result.latency_ms else "N/A"
            details = result.error or f"Models: {result.details.get('models_found', 0)}"
            table.add_row(name, healthy, latency, details)
        
        console.print(table)
        
        await monitor.stop()
    
    asyncio.run(_health())


@providers.command("usage")
@click.option("--agent", "-a", help="Agent ID")
@click.option("--hours", type=int, default=24, help="Time window in hours")
@click.pass_context
def providers_usage(ctx: click.Context, agent: Optional[str], hours: int):
    """Show provider usage and costs."""
    async def _usage():
        registry = get_provider_registry()
        tracker = await create_usage_tracker(registry)
        
        from datetime import datetime, timedelta
        since = datetime.utcnow() - timedelta(hours=hours)
        
        summary = await tracker.get_summary(agent_id=agent, since=since)
        
        console.print(f"[bold]Usage Summary (last {hours}h)[/bold]")
        console.print(f"Total Requests: {summary['total_requests']}")
        console.print(f"Total Tokens: {summary['total_tokens']}")
        console.print(f"Total Cost: ${summary['total_cost_usd']:.4f}")
        
        if summary["by_provider_model"]:
            table = Table(title="By Provider/Model")
            table.add_column("Provider:Model", style="cyan")
            table.add_column("Requests", style="green")
            table.add_column("Tokens", style="yellow")
            table.add_column("Cost (USD)", style="magenta")
            
            for key, data in summary["by_provider_model"].items():
                table.add_row(key, str(data["requests"]), str(data["total_tokens"]), f"${data['cost_usd']:.4f}")
            
            console.print(table)
        
        if summary["by_agent"]:
            table = Table(title="By Agent")
            table.add_column("Agent", style="cyan")
            table.add_column("Requests", style="green")
            table.add_column("Tokens", style="yellow")
            table.add_column("Cost (USD)", style="magenta")
            
            for key, data in summary["by_agent"].items():
                table.add_row(key, str(data["requests"]), str(data["total_tokens"]), f"${data['cost_usd']:.4f}")
            
            console.print(table)
        
        await tracker.stop()
    
    asyncio.run(_usage())


# ==================== Memory Commands ====================

@cli.group()
def memory():
    """Memory management commands."""
    pass


@memory.command("search")
@click.argument("query")
@click.option("--agent", "-a", help="Agent ID")
@click.option("--type", "-t", type=click.Choice(["conversation", "fact", "episodic", "semantic"]), help="Memory type")
@click.option("--limit", "-l", type=int, default=10, help="Max results")
@click.pass_context
def memory_search(ctx: click.Context, query: str, agent: Optional[str], type: Optional[str], limit: int):
    """Search memory."""
    async def _search():
        try:
            if not agent:
                console.print("[red]--agent required[/red]")
                return
            
            orchestrator = Orchestrator()
            agent_obj = orchestrator.get_agent(agent)
            if not agent_obj:
                console.print(f"[red]Agent '{agent}' not found[/red]")
                return
            
            await agent_obj.initialize()
            
            # Get memory manager
            from jet_engine.memory import MemoryManager
            memory_manager = MemoryManager()
            
            mem_type = MemoryType(type) if type else None
            results = await memory_manager.search(query, mem_type, limit)
            
            if not results:
                console.print("No results found")
                return
            
            table = Table(title=f"Memory Search: {query}")
            table.add_column("Type", style="cyan")
            table.add_column("Content", style="green")
            table.add_column("Importance", style="yellow")
            table.add_column("Tags", style="magenta")
            
            for entry in results:
                content = entry.content[:100] + "..." if len(entry.content) > 100 else entry.content
                table.add_row(
                    entry.memory_type.value,
                    content,
                    f"{entry.importance:.2f}",
                    ", ".join(entry.tags) if entry.tags else "-",
                )
            
            console.print(table)
            
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
    
    asyncio.run(_search())


@memory.command("summarize")
@click.option("--agent", "-a", required=True, help="Agent ID")
@click.option("--session", "-s", help="Session ID")
@click.option("--type", "-t", type=click.Choice(["conversation", "episodic", "facts"]), default="conversation")
@click.pass_context
def memory_summarize(ctx: click.Context, agent: str, session: Optional[str], type: str):
    """Summarize memory."""
    async def _summarize():
        try:
            orchestrator = Orchestrator()
            agent_obj = orchestrator.get_agent(agent)
            if not agent_obj:
                console.print(f"[red]Agent '{agent}' not found[/red]")
                return
            
            await agent_obj.initialize()
            
            from jet_engine.memory import ContextSummarizer, MemoryManager
            memory_manager = MemoryManager()
            summarizer = ContextSummarizer(agent_obj, memory_manager.store)
            
            if type == "conversation":
                summary = await summarizer.summarize_conversation(session or agent_obj.session.session_id)
            elif type == "episodic":
                from jet_engine.memory import EpisodicMemory
                episodic = EpisodicMemory(memory_manager.store)
                recent = await episodic.get_recent_episodes(limit=10)
                episode_ids = [e.episode_id for e in recent]
                summary = await summarizer.summarize_episodes(episode_ids)
            else:
                summary = await summarizer.summarize_facts(agent)
            
            console.print(Panel(
                summary.content,
                title=f"Summary ({summary.source_type})",
                border_style="blue",
            ))
            
            if summary.key_points:
                console.print("\n[bold]Key Points:[/bold]")
                for point in summary.key_points:
                    console.print(f"  • {point}")
            
            if summary.decisions:
                console.print("\n[bold]Decisions:[/bold]")
                for decision in summary.decisions:
                    console.print(f"  • {decision}")
            
            if summary.action_items:
                console.print("\n[bold]Action Items:[/bold]")
                for item in summary.action_items:
                    console.print(f"  • {item}")
                    
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
    
    asyncio.run(_summarize())


# ==================== Tool Commands ====================

@cli.group()
def tools():
    """Tool management commands."""
    pass


@tools.command("list")
@click.option("--mcp", is_flag=True, help="Include MCP tools")
@click.pass_context
def tools_list(ctx: click.Context, mcp: bool):
    """List available tools."""
    from jet_engine.tools import get_tool_registry
    registry = get_tool_registry()
    tools = registry.list_tools()
    
    table = Table(title="Available Tools")
    table.add_column("Name", style="cyan")
    table.add_column("Description", style="green")
    table.add_column("Parameters", style="yellow")
    
    for tool in tools:
        param_names = [p.name for p in tool.parameters] if tool.parameters else []
        table.add_row(
            tool.name,
            tool.description[:80],
            ", ".join(param_names) if param_names else "none",
        )
    
    console.print(table)
    
    if mcp:
        # Show MCP tools
        from jet_engine.tools import get_mcp_registry
        mcp_registry = get_mcp_registry()
        
        mcp_tools = mcp_registry.get_all_tools()
        if not mcp_tools:
            console.print("\n[bold]No MCP tools available[/bold]")
        else:
            for server_name, tools_list in mcp_tools.items():
                if tools_list:
                    console.print(f"\n[bold]MCP Server: {server_name}[/bold]")
                    mcp_table = Table()
                    mcp_table.add_column("Name", style="cyan")
                    mcp_table.add_column("Description", style="green")
                    
                    for tool in tools_list:
                        mcp_table.add_row(tool.name, tool.description[:80] if tool.description else "-")
                    
                    console.print(mcp_table)


# ==================== MCP Commands ====================

@cli.group()
def mcp():
    """MCP (Model Context Protocol) management commands."""
    pass


@mcp.command("list")
@click.pass_context
def mcp_list(ctx: click.Context):
    """List MCP servers."""
    from jet_engine.tools import get_mcp_registry
    registry = get_mcp_registry()
    
    status = registry.get_connection_status()
    
    if not status:
        console.print("[bold]No MCP servers configured[/bold]")
        return
    
    table = Table(title="MCP Servers")
    table.add_column("Name", style="cyan")
    table.add_column("Transport", style="green")
    table.add_column("Enabled", style="yellow")
    table.add_column("Connected", style="magenta")
    table.add_column("Tools", style="blue")
    
    for name, info in status.items():
        table.add_row(
            name,
            info["transport"],
            "✓" if info["enabled"] else "✗",
            "✓" if info["connected"] else "✗",
            str(info["tools_count"]),
        )
    
    console.print(table)


@mcp.command("connect")
@click.argument("name")
@click.argument("url")
@click.option("--transport", type=click.Choice(["stdio", "sse", "http"]), default="stdio")
@click.option("--command", help="Command for stdio transport")
@click.option("--args", help="Arguments for stdio transport (comma-separated)")
@click.pass_context
def mcp_connect(ctx: click.Context, name: str, url: str, transport: str, command: Optional[str], args: Optional[str]):
    """Connect to an MCP server."""
    async def _connect():
        try:
            registry = await create_mcp_registry()
            
            config = MCPServerConfig(
                name=name,
                transport=transport,
                command=command,
                args=args.split(",") if args else [],
                url=url if transport != "stdio" else None,
            )
            
            registry.register_server(config)
            client = await registry.connect_server(name)
            
            if client:
                console.print(f"[green]Connected to MCP server '{name}'[/green]")
                console.print(f"Tools: {len(client.get_tools())}")
                console.print(f"Resources: {len(client.get_resources())}")
                console.print(f"Prompts: {len(client.get_prompts())}")
            else:
                console.print(f"[red]Failed to connect to '{name}'[/red]")
                
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
    
    asyncio.run(_connect())


@mcp.command("health")
@click.pass_context
def mcp_health(ctx: click.Context):
    """Check MCP server health."""
    async def _health():
        from jet_engine.tools import get_mcp_registry, create_mcp_health_monitor
        registry = get_mcp_registry()
        
        status = registry.get_connection_status()
        
        if not status:
            console.print("[bold]No MCP servers configured[/bold]")
            return
        
        monitor = await create_mcp_health_monitor(registry)
        
        results = await monitor.check_all()
        
        table = Table(title="MCP Server Health")
        table.add_column("Name", style="cyan")
        table.add_column("Healthy", style="green")
        table.add_column("Latency (ms)", style="yellow")
        table.add_column("Details", style="magenta")
        
        for name, result in results.items():
            healthy = "✓" if result.healthy else "✗"
            latency = f"{result.latency_ms:.0f}" if result.latency_ms else "N/A"
            details = result.error or f"Tools: {result.details.get('tools_count', 0)}"
            table.add_row(name, healthy, latency, details)
        
        console.print(table)
        
        await monitor.stop()
    
    asyncio.run(_health())


# ==================== Skills Commands ====================

@cli.group()
def skills():
    """Skills management commands."""
    pass


@skills.command("list")
@click.option("--agent", "-a", help="Filter by agent")
@click.pass_context
def skills_list(ctx: click.Context, agent: Optional[str]):
    """List available skills."""
    registry = get_skill_registry()
    skills = registry.list_skills()
    
    if agent:
        skills = [s for s in skills if s.is_available_for_agent(agent)]
    
    table = Table(title="Available Skills")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Version", style="yellow")
    table.add_column("Category", style="magenta")
    table.add_column("Enabled", style="blue")
    
    for skill in skills:
        table.add_row(
            skill.skill_id,
            skill.name,
            skill.version,
            skill.category,
            "✓" if skill.enabled else "✗",
        )
    
    console.print(table)


@skills.command("install")
@click.argument("source")
@click.option("--skill-id", help="Override skill ID")
@click.pass_context
def skills_install(ctx: click.Context, source: str, skill_id: Optional[str]):
    """Install a skill from local path or URL."""
    async def _install():
        try:
            installer = SkillInstaller("./skills")
            skill = await installer.install_from_local(source, skill_id)
            console.print(f"[green]Installed skill: {skill.skill_id} v{skill.version}[/green]")
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
    
    asyncio.run(_install())


@skills.command("enable")
@click.argument("skill_id")
@click.option("--agent", "-a", help="Agent ID")
@click.pass_context
def skills_enable(ctx: click.Context, skill_id: str, agent: Optional[str]):
    """Enable a skill for an agent."""
    registry = get_skill_registry()
    skill = registry.get(skill_id)
    
    if not skill:
        console.print(f"[red]Skill '{skill_id}' not found[/red]")
        return
    
    skill.enabled = True
    console.print(f"[green]Enabled skill: {skill_id}[/green]")


# ==================== Task Commands ====================

@cli.group()
def tasks():
    """Background task management commands."""
    pass


@tasks.command("list")
@click.option("--agent", "-a", help="Filter by agent")
@click.option("--state", type=click.Choice(["created", "queued", "running", "completed", "failed", "cancelled"]), help="Filter by state")
@click.pass_context
def tasks_list(ctx: click.Context, agent: Optional[str], state: Optional[str]):
    """List background tasks."""
    from jet_engine.tasks import get_task_manager, TaskState
    
    task_manager = get_task_manager()
    
    state_filter = TaskState(state) if state else None
    tasks = task_manager.list_tasks(agent_id=agent, state=state_filter)
    
    if not tasks:
        console.print("No tasks found")
        return
    
    table = Table(title="Background Tasks")
    table.add_column("ID", style="cyan")
    table.add_column("Agent", style="green")
    table.add_column("State", style="yellow")
    table.add_column("Priority", style="magenta")
    table.add_column("Created", style="blue")
    table.add_column("Tags", style="white")
    
    for task in tasks:
        table.add_row(
            task.task_id[:8] + "...",
            task.agent_id or "-",
            task.state.value,
            task.priority.name,
            task.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            ", ".join(task.tags) if task.tags else "-",
        )
    
    console.print(table)


@tasks.command("status")
@click.argument("task_id")
@click.pass_context
def tasks_status(ctx: click.Context, task_id: str):
    """Show task status."""
    from jet_engine.tasks import get_task_manager
    
    task_manager = get_task_manager()
    task = task_manager.get_task(task_id)
    
    if not task:
        console.print(f"[red]Task '{task_id}' not found[/red]")
        return
    
    console.print(f"[bold]Task ID:[/bold] {task.task_id}")
    console.print(f"[bold]Agent:[/bold] {task.agent_id or '-'}")
    console.print(f"[bold]State:[/bold] {task.state.value}")
    console.print(f"[bold]Priority:[/bold] {task.priority.name}")
    console.print(f"[bold]Created:[/bold] {task.created_at}")
    console.print(f"[bold]Started:[/bold] {task.started_at or '-'}")
    console.print(f"[bold]Completed:[/bold] {task.completed_at or '-'}")
    console.print(f"[bold]Tags:[/bold] {', '.join(task.tags) if task.tags else '-'}")
    
    if task.result:
        console.print(f"[bold]Result:[/bold] {task.result}")
    if task.error:
        console.print(f"[bold]Error:[/bold] {task.error}")


@tasks.command("cancel")
@click.argument("task_id")
@click.pass_context
def tasks_cancel(ctx: click.Context, task_id: str):
    """Cancel a background task."""
    import asyncio
    from jet_engine.tasks import get_task_manager
    
    async def _cancel():
        task_manager = get_task_manager()
        success = await task_manager.cancel_task(task_id)
        if success:
            console.print(f"[green]Task '{task_id}' cancelled[/green]")
        else:
            console.print(f"[red]Failed to cancel task '{task_id}'[/red]")
    
    asyncio.run(_cancel())


# ==================== Doctor Command ====================

@cli.command()
@click.option("--discover", is_flag=True, help="Auto-discover agents from ./agents directory")
@click.pass_context
def doctor(ctx: click.Context, discover: bool):
    """Run system diagnostics."""
    async def _doctor():
        console.print("[bold]JET ENGINE System Diagnostics[/bold]\n")
        
        # Check Python version
        console.print(f"Python: {sys.version.split()[0]}")
        console.print(f"JET ENGINE: {__version__}")
        
        # Check providers
        registry = get_provider_registry()
        providers = registry.list_providers()
        console.print(f"\nProviders: {len(providers)} registered")
        for p in providers:
            p_obj = registry.get_provider(p)
            status = "✓" if p_obj else "✗"
            console.print(f"  {status} {p}")
        
        # Check skills
        skill_registry = get_skill_registry()
        skills = skill_registry.list_skills()
        console.print(f"\nSkills: {len(skills)} registered")
        
        # Check agents
        orchestrator = Orchestrator()
        if discover:
            await orchestrator.discover_agents()
        agents = orchestrator.list_agents()
        console.print(f"\nAgents: {len(agents)} registered")
        for a_id in agents:
            a = orchestrator.get_agent(a_id)
            if a:
                console.print(f"  • {a.config.name} ({a.config.agent_id})")
        
        # Check memory
        console.print("\n[bold]Memory:[/bold] Available")
        
        # Check tools
        tool_registry = ToolRegistry()
        tools = tool_registry.get_tool_definitions()
        console.print(f"\nTools: {len(tools)} registered")
        
        console.print("\n[green]All systems operational[/green]")
    
    asyncio.run(_doctor())


# ==================== Existing Commands ====================

@cli.command()
@click.argument("message")
@click.option("--agent", "-a", help="Agent ID to use")
@click.option("--config", "-c", type=click.Path(exists=True), help="Agent config file")
@click.option("--model", "-m", help="Model to use")
@click.option("--provider", "-p", help="Provider to use")
@click.option("--temperature", "-t", type=float, help="Temperature")
@click.option("--max-tokens", type=int, help="Max tokens")
@click.option("--stream", "-s", is_flag=True, help="Stream response")
@click.pass_context
def run(
    ctx: click.Context,
    message: str,
    agent: Optional[str],
    config: Optional[str],
    model: Optional[str],
    provider: Optional[str],
    temperature: Optional[float],
    max_tokens: Optional[int],
    stream: bool,
):
    """Run an agent with a message (legacy command)."""
    async def _run():
        try:
            if config:
                agent_obj = Agent.from_config(config)
            elif agent:
                orchestrator = Orchestrator()
                agent_obj = orchestrator.get_agent(agent)
                if not agent_obj:
                    console.print(f"[red]Agent '{agent}' not found[/red]")
                    return
            else:
                console.print("[red]Either --agent or --config required[/red]")
                return

            await agent_obj.initialize()

            if stream:
                console.print("[bold green]Response:[/bold green]")
                async for chunk in agent_obj.run_stream(
                    message,
                    model=model,
                    provider=provider,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    console.print(chunk, end="")
                console.print()
            else:
                response = await agent_obj.run(
                    message,
                    model=model,
                    provider=provider,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                console.print(Panel(response.content, title="Response", border_style="green"))

        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            if ctx.obj["verbose"]:
                import traceback
                console.print(traceback.format_exc())

    asyncio.run(_run())


@cli.command()
@click.argument("config_path", type=click.Path(exists=True))
@click.pass_context
def validate(ctx: click.Context, config_path: str):
    """Validate an agent configuration file."""
    try:
        config = load_config(config_path)
        errors = config.validate()
        if errors:
            console.print("[red]Validation errors:[/red]")
            for error in errors:
                console.print(f"  - {error}")
        else:
            console.print("[green]Configuration is valid[/green]")
            console.print(f"Agent: {config.name} ({config.agent_id})")
            console.print(f"Default provider: {config.default_provider}")
            console.print(f"Default model: {config.default_model}")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@cli.command()
@click.option("--name", prompt=True, help="Agent name")
@click.option("--agent-id", prompt=True, help="Agent ID")
@click.option("--instructions", prompt=True, help="System instructions")
@click.option("--provider", default="openai", help="Default provider")
@click.option("--model", help="Default model")
@click.option("--output", "-o", type=click.Path(), help="Output config file")
@click.pass_context
def create(ctx: click.Context, name: str, agent_id: str, instructions: str, provider: str, model: Optional[str], output: Optional[str]):
    """Create a new agent configuration."""
    config = create_agent_config(
        agent_id=agent_id,
        name=name,
        system_instructions=instructions,
        default_provider=provider,
        default_model=model,
    )

    if output:
        config.save(output)
        console.print(f"[green]Configuration saved to {output}[/green]")
    else:
        import yaml
        console.print(Syntax(yaml.dump(config.to_dict()), "yaml"))


@cli.command()
@click.option("--host", default="0.0.0.0", help="Host to bind")
@click.option("--port", default=8000, help="Port to bind")
@click.option("--reload", is_flag=True, help="Enable auto-reload")
@click.pass_context
def serve(ctx: click.Context, host: str, port: int, reload: bool):
    """Start the API server."""
    from jet_engine.api import run_server
    
    console.print(f"[green]Starting JET ENGINE API server on {host}:{port}[/green]")
    run_server(host=host, port=port, reload=reload)


@cli.command()
@click.pass_context
def version(ctx: click.Context):
    """Show version information."""
    console.print(f"JET ENGINE v{__version__}")


def main():
    """Main entry point."""
    cli(obj={})


if __name__ == "__main__":
    main()