"""Command line entry point: `stockagent ask "..."`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from stockagent import __version__
from stockagent.config import Effort, Settings, get_settings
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


def _settings_or_exit() -> Settings:
    try:
        return get_settings()
    except (ValidationError, ValueError) as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(code=2) from exc


@app.command()
def ingest() -> None:
    """Download prices, news and earnings for the watchlist into data/raw/."""
    from stockagent.rag.ingest import ingest_ticker
    from stockagent.rag.sources import YFinanceSource

    settings = _settings_or_exit()
    source = YFinanceSource()
    for ticker in settings.watchlist:
        try:
            warnings = ingest_ticker(source, ticker, settings.raw_dir)
        except Exception as exc:
            console.print(f"[red]{ticker}: failed ({exc})[/red]")
            continue
        status = "[green]ok[/green]" if not warnings else "[yellow]partial[/yellow]"
        console.print(f"{ticker}: {status}")
        for warning in warnings:
            console.print(f"  [dim]{warning}[/dim]")
    console.print(f"Saved to {settings.raw_dir}. Next: stockagent index")


@app.command()
def index() -> None:
    """Chunk the saved data, embed it and build the search index."""
    from stockagent.rag.pipeline import build_index

    settings = _settings_or_exit()
    try:
        count = build_index(settings)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"Indexed {count} chunks into {settings.index_dir}")


@app.command()
def research(
    question: Annotated[str, typer.Argument(help="A question about your watchlist.")],
    k: Annotated[int, typer.Option(help="How many passages to retrieve.")] = 6,
) -> None:
    """Answer from the local index, with citations."""
    from stockagent.agents.research import ResearchAgent
    from stockagent.prompts import load_prompt
    from stockagent.rag.index import IndexNotReadyError
    from stockagent.rag.pipeline import open_retriever

    settings = _settings_or_exit()
    agent = ResearchAgent(
        open_retriever(settings),
        ClaudeClient(settings),
        load_prompt("research", settings.research_prompt_version),
        settings.watchlist,
    )
    try:
        result = agent.answer(question, k=k)
    except (ClaudeError, IndexNotReadyError, LookupError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    console.print(result.text)
    console.print("\n[bold]Sources[/bold]")
    cited = {c.source_index for c in result.citations}
    for number, hit in enumerate(result.hits, start=1):
        mark = "*" if (number - 1) in cited else " "
        console.print(f" {mark}[{number}] {hit.chunk.title} [dim]{hit.chunk.source_url}[/dim]")
    console.print("[dim]* = cited in the answer[/dim]")
    reply = result.reply
    cost = f"${reply.cost_usd:.5f}" if reply.cost_usd is not None else "unknown"
    console.print(
        f"[dim]{reply.model} · prompt research/{settings.research_prompt_version} · "
        f"{reply.input_tokens} in / {reply.output_tokens} out · cost {cost}[/dim]"
    )


@app.command()
def market(
    question: Annotated[str, typer.Argument(help="A price question, e.g. NVDA vs its 52w high.")],
    demo: Annotated[bool, typer.Option(help="Use fixed offline data, not Yahoo.")] = False,
) -> None:
    """Answer a price question by calling live market-data tools over MCP."""
    import asyncio

    from stockagent.agents.loop import LoopResult
    from stockagent.agents.market import MARKET_TOOLS, MarketAgent
    from stockagent.mcp_client import stdio_toolbox
    from stockagent.prompts import load_prompt

    settings = _settings_or_exit()

    async def run() -> LoopResult:
        async with stdio_toolbox(MARKET_TOOLS, demo=demo) as toolbox:
            agent = MarketAgent(ClaudeClient(settings), toolbox, load_prompt("market", "v1"))
            return await agent.answer(question)

    try:
        result = asyncio.run(run())
    except ClaudeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    for call in result.tool_calls:
        flag = "[red]error[/red]" if call.is_error else "ok"
        console.print(f"[dim]tool {call.name}({call.arguments}) -> {flag}[/dim]")
    console.print(result.text)
    cost = f"${result.cost_usd:.5f}" if result.cost_usd is not None else "unknown"
    console.print(
        f"[dim]{result.model} · {result.turns} turns · "
        f"{result.input_tokens} in / {result.output_tokens} out · cost {cost}[/dim]"
    )


@app.command()
def genie(
    question: Annotated[str, typer.Argument(help="Any question about your watchlist.")],
    demo: Annotated[bool, typer.Option(help="Use fixed offline market data.")] = False,
) -> None:
    """Ask anything: the router picks Research, Market or both, then merges the answer."""
    import asyncio

    from stockagent.agents.market import MARKET_TOOLS
    from stockagent.agents.orchestrator import GenieAnswer
    from stockagent.agents.wiring import build_orchestrator
    from stockagent.mcp_client import stdio_toolbox

    settings = _settings_or_exit()

    async def run() -> GenieAnswer:
        async with stdio_toolbox(MARKET_TOOLS, demo=demo) as toolbox:
            return await build_orchestrator(settings, toolbox).answer(question)

    try:
        result = asyncio.run(run())
    except ClaudeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    plan = result.plan
    console.print(
        f"[dim]route: {', '.join(plan.agents) or 'none'} · tickers: "
        f"{', '.join(plan.tickers) or '-'} · {plan.reason}[/dim]"
    )
    console.print(result.text)
    cost = f"${result.cost_usd:.5f}" if result.cost_usd is not None else "unknown"
    console.print(f"[dim]total cost {cost}[/dim]")


@app.command("mcp-tools")
def mcp_tools(
    demo: Annotated[bool, typer.Option(help="Use fixed offline data.")] = True,
) -> None:
    """List the tools our MCP server offers. Starts the server, makes no Claude call."""
    import asyncio

    from stockagent.agents.market import MARKET_TOOLS
    from stockagent.mcp_client import stdio_toolbox

    async def run() -> list[dict[str, object]]:
        async with stdio_toolbox(MARKET_TOOLS, demo=demo) as toolbox:
            return toolbox.definitions

    for tool in asyncio.run(run()):
        console.print(f"[bold]{tool['name']}[/bold]  {tool['description']}")


@app.command("eval-rag")
def eval_rag(
    dataset: Annotated[Path, typer.Option(help="Eval questions file.")] = Path(
        "evals/datasets/rag.yaml"
    ),
    k: Annotated[int, typer.Option(help="Top-k for recall.")] = 6,
    details: Annotated[bool, typer.Option(help="List the questions that missed.")] = False,
) -> None:
    """Score retrieval: vector only, keyword only, hybrid, and hybrid + rerank. No LLM cost."""
    from rich.table import Table

    from stockagent.evals.rag_eval import load_questions, run_eval
    from stockagent.rag.pipeline import open_retriever

    settings = _settings_or_exit()
    questions = load_questions(dataset)
    retriever = open_retriever(settings)
    modes = [
        ("vector only", "vector", False),
        ("keyword (BM25) only", "bm25", False),
        ("hybrid", "hybrid", False),
        ("hybrid + rerank", "hybrid", True),
    ]
    table = Table(title=f"Retrieval eval, {len(questions)} questions, top {k}")
    table.add_column("Method")
    table.add_column(f"Recall@{k}", justify="right")
    table.add_column("MRR", justify="right")
    summaries = []
    for label, mode, rerank in modes:
        summary = run_eval(
            label,
            questions,
            lambda q, mode=mode, rerank=rerank: retriever.search(  # type: ignore[misc]
                q, k=k, mode=mode, rerank=rerank
            ),
        )
        summaries.append(summary)
        table.add_row(label, f"{summary.recall_at_k:.2f}", f"{summary.mrr:.2f}")
    console.print(table)
    if details:
        best = summaries[-1]
        for result in best.results:
            if result.recall < 1.0:
                console.print(
                    f"[yellow]{result.question.id}[/yellow] {result.question.question} "
                    f"recall {result.recall:.2f}, expected {', '.join(result.question.expected)}"
                )
