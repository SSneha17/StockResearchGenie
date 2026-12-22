"""Command line entry point: `stockagent ask "..."`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from stockagent import __version__, observability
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
        settings = get_settings()
        observability.init_tracing(settings)
        return settings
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
        with observability.span("research"):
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
        with observability.span("market"):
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
    engine: Annotated[
        str | None, typer.Option(help="plain or graph (LangGraph). Default: STOCKAGENT_ENGINE.")
    ] = None,
) -> None:
    """Ask anything: the router picks Research, Market or both, then merges the answer."""
    import asyncio

    from stockagent.agents.market import MARKET_TOOLS
    from stockagent.agents.orchestrator import GenieAnswer
    from stockagent.agents.wiring import build_orchestrator
    from stockagent.mcp_client import stdio_toolbox

    settings = _settings_or_exit()
    if engine is not None:
        if engine not in ("plain", "graph"):
            console.print("[red]--engine must be plain or graph.[/red]")
            raise typer.Exit(code=2)
        settings = settings.model_copy(update={"engine": engine})

    async def run() -> GenieAnswer:
        async with stdio_toolbox(MARKET_TOOLS, demo=demo) as toolbox:
            return await build_orchestrator(settings, toolbox).answer(question)

    try:
        with observability.span("genie"):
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


@app.command()
def trade(
    instruction: Annotated[str, typer.Argument(help='e.g. "buy 2 shares of NVDA"')],
    demo: Annotated[bool, typer.Option(help="Use fixed offline prices.")] = False,
) -> None:
    """Propose a PAPER order. Guardrails check it, then YOU approve or decline."""
    import asyncio

    from stockagent.agents.market import MARKET_TOOLS
    from stockagent.agents.wiring import build_trade_service
    from stockagent.mcp_client import stdio_toolbox
    from stockagent.trading.approval import AuditLog
    from stockagent.trading.broker import BrokerError
    from stockagent.trading.service import TradeOutcome

    settings = _settings_or_exit()

    def ask(summary: str) -> bool:
        console.print(f"\n[bold yellow]Approval needed[/bold yellow]\n{summary}")
        return typer.confirm("Place this paper order?", default=False)

    async def run() -> TradeOutcome:
        audit = AuditLog(settings.data_dir / "audit" / "orders.jsonl")
        async with stdio_toolbox(MARKET_TOOLS, demo=demo) as toolbox:
            service = build_trade_service(settings, toolbox, ask, audit)
            return await service.run(instruction)

    try:
        with observability.span("trade"):
            outcome = asyncio.run(run())
    except (ClaudeError, BrokerError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    colour = {"submitted": "green", "blocked": "red", "declined": "yellow", "no_order": "yellow"}
    console.print(f"[{colour[outcome.status]}]{outcome.message}[/{colour[outcome.status]}]")
    for problem in outcome.problems:
        console.print(f"  - {problem}")
    if outcome.order_id:
        console.print(f"[dim]order id {outcome.order_id} (audit: {settings.data_dir}/audit)[/dim]")


@app.command()
def account() -> None:
    """Show your PAPER account and positions (simulator or Alpaca, read-only)."""
    from stockagent.trading.broker import BrokerError
    from stockagent.trading.factory import make_broker

    settings = _settings_or_exit()
    try:
        broker = make_broker(settings)
        info = broker.account()
        positions = broker.positions()
    except BrokerError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"PAPER account ({settings.broker}): cash ${info.get('cash')} · "
        f"buying power ${info.get('buying_power')}"
    )
    for symbol, qty in positions.items():
        console.print(f"  {symbol}: {qty} shares")
    if not positions:
        console.print("  no open positions")


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Interface to bind.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port.")] = 8000,
) -> None:
    """Run the HTTP API (interactive docs at /docs)."""
    import uvicorn

    _settings_or_exit()
    uvicorn.run("stockagent.api.app:create_app", factory=True, host=host, port=port)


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


@app.command("eval-llm")
def eval_llm(
    suite: Annotated[str, typer.Option(help="router, trade or all.")] = "all",
    record: Annotated[bool, typer.Option(help="Call Claude live and save responses.")] = False,
    budget: Annotated[float, typer.Option(help="Dollar cap for --record.")] = 0.5,
    min_score: Annotated[float, typer.Option(help="Exit 1 below this accuracy.")] = 0.85,
    details: Annotated[bool, typer.Option(help="List the cases that failed.")] = False,
) -> None:
    """Score the router and trade-intent step. Replays saved responses (free) unless --record."""
    from stockagent.evals.llm_eval import SUITES, eval_settings, run_suite
    from stockagent.evals.recording import (
        BudgetExceededError,
        RecordingMessages,
        RecordingMissingError,
        ReplayMessages,
    )

    settings = eval_settings(_settings_or_exit())
    names = list(SUITES) if suite == "all" else [suite]
    failed = False
    for name in names:
        path = Path("evals/recordings") / f"{name}.json"
        try:
            if record:
                recorder = RecordingMessages(ClaudeClient(settings).messages, path, budget)
                report = run_suite(name, ClaudeClient(settings, recorder), Path("evals/datasets"))
                console.print(
                    f"[dim]recorded {recorder.calls} calls, ${recorder.spent_usd:.4f}[/dim]"
                )
            else:
                replay = ReplayMessages(path)
                report = run_suite(name, ClaudeClient(settings, replay), Path("evals/datasets"))
        except (RecordingMissingError, BudgetExceededError, ClaudeError, ValueError) as exc:
            console.print(f"[red]{name}: {exc}[/red]")
            raise typer.Exit(code=1) from exc
        ok = report.score >= min_score
        failed = failed or not ok
        mark = "[green]pass[/green]" if ok else "[red]FAIL[/red]"
        console.print(f"{name}: {report.correct}/{report.total} = {report.score:.0%} {mark}")
        if details or not ok:
            for line in report.failures:
                console.print(f"  - {line}")
    if failed:
        raise typer.Exit(code=1)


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
