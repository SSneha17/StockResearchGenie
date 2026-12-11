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
