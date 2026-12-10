"""Command line entry point: `stockagent ask "..."`."""

from __future__ import annotations

from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from stockagent import __version__
from stockagent.config import Effort, get_settings
from stockagent.llm import ClaudeClient, ClaudeError

app = typer.Typer(
    help="StockResearGenie: research your watchlist with Claude.", no_args_is_help=True
)
console = Console()

SYSTEM_PROMPT = (
    "You are StockResearGenie, a stock research assistant. Be concise and factual. "
    "You give research, not financial advice."
)


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="What you want to know.")],
    effort: Annotated[
        Effort | None, typer.Option(help="Override STOCKAGENT_EFFORT for this call.")
    ] = None,
) -> None:
    """Ask Claude a question and print the answer with its token cost."""
    try:
        settings = get_settings()
    except (ValidationError, ValueError) as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    try:
        reply = ClaudeClient(settings).ask(question, system=SYSTEM_PROMPT, effort=effort)
    except ClaudeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    console.print(reply.text)
    cost = f"${reply.cost_usd:.5f}" if reply.cost_usd is not None else "unknown"
    console.print(
        f"[dim]{reply.model} · {reply.input_tokens} in / {reply.output_tokens} out · "
        f"cost {cost}[/dim]"
    )


@app.command()
def version() -> None:
    """Print the version."""
    console.print(__version__)
