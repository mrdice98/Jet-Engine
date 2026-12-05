"""JET ENGINE CLI.

Command-line interface for JET ENGINE.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.syntax import Syntax

from jet_engine.agent import Agent, create_agent
from jet_engine.config import load_config, create_agent_config
from jet_engine.core import Orchestrator, create_orchestrator
from jet_engine.telemetry import setup_logging, get_logger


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
    """Run an agent with a message."""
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
        # Print as YAML
        import yaml
        console.print(Syntax(yaml.dump(config.to_dict()), "yaml"))


@cli.command()
@click.pass_context
def providers(ctx: click.Context):
    """List available providers."""
    from ..providers import get_provider_registry
    
    registry = get_provider_registry()
    providers = registry.list_providers()
    
    table = Table(title="Available Providers")
    table.add_column("Name", style="cyan")
    table.add_column("Models", style="green")
    
    for provider in providers:
        provider_obj = registry.get_provider(provider)
        models = provider_obj.list_models() if provider_obj else []
        table.add_row(provider, str(len(models)))
    
    console.print(table)


@cli.command()
@click.argument("provider")
@click.pass_context
def models(ctx: click.Context, provider: str):
    """List models for a provider."""
    from ..providers import get_provider_registry
    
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
        caps = ", ".join(model.capabilities) if model.capabilities else "none"
        table.add_row(model.id, model.name, str(model.context_window), caps)
    
    console.print(table)


@cli.command()
@click.option("--host", default="0.0.0.0", help="Host to bind")
@click.option("--port", default=8000, help="Port to bind")
@click.option("--reload", is_flag=True, help="Enable auto-reload")
@click.pass_context
def serve(ctx: click.Context, host: str, port: int, reload: bool):
    """Start the API server."""
    from ..api import run_server
    
    console.print(f"[green]Starting JET ENGINE API server on {host}:{port}[/green]")
    run_server(host=host, port=port, reload=reload)


@cli.command()
@click.pass_context
def version(ctx: click.Context):
    """Show version information."""
    from .. import __version__
    console.print(f"JET ENGINE v{__version__}")


def main():
    """Main entry point."""
    cli(obj={})


if __name__ == "__main__":
    main()