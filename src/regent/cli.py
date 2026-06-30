"""Regent CLI — operate the ingestion + retrieval foundation.

    regent ingest                 # build per-role indexes from the ACL matrix
    regent query --as parent "when is tuition due?"
    regent roles                  # list dev users / roles

Retrieval is scoped to the dev user's role(s); the same scoping is the production
access-control enforcement point.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from regent.app import build_components
from regent.config import get_settings
from regent.identity.mock import MockIdentityProvider
from regent.logging import configure_logging

app = typer.Typer(add_completion=False, help="Regent AI — ingestion & retrieval CLI")
console = Console()


@app.callback()
def _init() -> None:
    configure_logging(get_settings().log_level)


@app.command()
def ingest() -> None:
    """Parse, chunk, embed, and build the per-role FAISS indexes from the ACL matrix."""
    components = build_components()
    report = components.run_full_ingest()

    table = Table(title="Ingestion complete", show_header=True, header_style="bold")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Documents", str(report.documents))
    table.add_row("Chunks", str(report.chunks))
    table.add_row("Vectors added (chunks x roles)", str(report.vectors_added))
    for role, n in sorted(report.per_role.items()):
        table.add_row(f"  index[{role}]", str(n))
    console.print(table)


@app.command()
def query(
    text: str = typer.Argument(..., help="The question to ask."),
    as_user: str = typer.Option(
        "parent", "--as", help="Dev user: parent | faculty | coach | admin | parent_faculty"
    ),
) -> None:
    """Run a role-scoped retrieval and print the cited chunks (no generation yet)."""
    components = build_components()
    user = MockIdentityProvider().resolve(as_user)
    index = components.load_index()
    if index.total() == 0:
        console.print("[yellow]Index is empty. Run 'regent ingest' first.[/yellow]")
        raise typer.Exit(code=1)

    retriever = components.retriever(index)
    result = retriever.retrieve(user.roles, text)

    roles = ", ".join(r.value for r in user.roles)
    console.print(f"\n[bold]{user.display_name}[/bold] ([cyan]{roles}[/cyan]) asked: {text!r}\n")

    if result.is_empty:
        console.print(
            "[yellow]No matching sources in your resources.[/yellow] "
            "(In the full system this becomes a fallback message + a pointer to the "
            "right department.)"
        )
        return

    if not result.confident:
        console.print(
            f"[yellow]Top match is below the confidence threshold "
            f"({components.settings.similarity_threshold}); the assistant would fall back "
            f"rather than force an answer.[/yellow]\n"
        )

    table = Table(show_header=True, header_style="bold", show_lines=True)
    table.add_column("#", justify="right")
    table.add_column("Score", justify="right")
    table.add_column("Citation")
    table.add_column("Excerpt")
    for i, rc in enumerate(result.chunks, start=1):
        excerpt = rc.chunk.text.replace("\n", " ")
        excerpt = excerpt[:160] + ("…" if len(excerpt) > 160 else "")
        table.add_row(str(i), f"{rc.score:.3f}", rc.chunk.citation(), excerpt)
    console.print(table)


@app.command()
def ask(
    text: str = typer.Argument(..., help="The question to ask."),
    as_user: str = typer.Option("parent", "--as", help="Dev user (see `regent roles`)."),
) -> None:
    """Full grounded answer: role-scoped retrieval + generation (if Azure is configured)."""
    components = build_components()
    user = MockIdentityProvider().resolve(as_user)
    index = components.load_index()
    if index.total() == 0:
        console.print("[yellow]Index is empty. Run 'regent ingest' first.[/yellow]")
        raise typer.Exit(code=1)

    result = components.answerer(index).answer(user, text)
    roles_str = ", ".join(r.value for r in user.roles)
    console.print(f"\n[bold]{user.display_name}[/bold] ([cyan]{roles_str}[/cyan]): {text!r}\n")

    if result.generation_deferred:
        console.print(
            "[yellow]Answer generation is deferred (Azure chat not configured yet). "
            "Showing the cited sources retrieved for this question:[/yellow]\n"
        )
    elif result.answer:
        console.print(result.answer + "\n")

    if result.sources:
        console.print("[dim]Sources:[/dim]")
        for i, rc in enumerate(result.sources, start=1):
            console.print(f"  [{i}] {rc.chunk.citation()}  [dim]({rc.score:.3f})[/dim]")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind address."),
    port: int = typer.Option(8000, help="Port."),
    reload: bool = typer.Option(False, help="Auto-reload on code changes (dev)."),
) -> None:
    """Run the FastAPI backend (HTTP API) with uvicorn."""
    import uvicorn

    uvicorn.run("regent.api.main:app", host=host, port=port, reload=reload)


@app.command()
def roles() -> None:
    """List the dev users and their roles (mock identity provider)."""
    provider = MockIdentityProvider()
    table = Table(title="Dev users (mock identity)", show_header=True, header_style="bold")
    table.add_column("--as")
    table.add_column("Name")
    table.add_column("Roles")
    for key in ["parent", "faculty", "coach", "admin", "parent_faculty"]:
        user = provider.resolve(key)
        table.add_row(key, user.display_name, ", ".join(r.value for r in user.roles))
    console.print(table)


@app.command()
def doctor() -> None:
    """Diagnose Azure OpenAI connectivity without exposing secrets.

    Reads .env through the app config (not printed), asks the resource which
    deployments the key can see, and runs one tiny test embedding. The API key
    and endpoint are never written to output — only deployment names + results.
    """
    import httpx

    from regent.config import EmbeddingProvider
    from regent.llm.base import ChatMessage
    from regent.llm.factory import build_chat_client, build_embedding_client

    settings = get_settings()
    if settings.embedding_provider is not EmbeddingProvider.AZURE_OPENAI:
        console.print(
            f"Provider is '{settings.embedding_provider}', not azure_openai — nothing to check."
        )
        return
    try:
        settings.require_azure()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    dep = settings.azure_openai_embedding_deployment
    console.print(f"Configured deployment : [bold]{dep}[/bold]")
    console.print(f"Configured dimensions : [bold]{settings.embedding_dim}[/bold]")
    console.print(f"API version           : {settings.azure_openai_api_version}")
    console.print("[dim](endpoint and API key intentionally hidden)[/dim]\n")

    assert settings.azure_openai_endpoint and settings.azure_openai_api_key
    endpoint = settings.azure_openai_endpoint.rstrip("/")
    headers = {"api-key": settings.azure_openai_api_key}

    console.print("[bold]Deployments this key/endpoint can see:[/bold]")
    listed: list[str] | None = None
    for ver in ("2023-05-15", "2024-06-01", settings.azure_openai_api_version):
        try:
            resp = httpx.get(
                f"{endpoint}/openai/deployments?api-version={ver}", headers=headers, timeout=15
            )
        except Exception as exc:  # network/DNS — endpoint likely wrong
            console.print(f"  [red]Could not reach the resource[/red] ({type(exc).__name__}).")
            break
        if resp.status_code == 200:
            data = resp.json().get("data", [])
            listed = sorted({d.get("id") for d in data if d.get("id")})
            break
    if listed is not None:
        if listed:
            for name in listed:
                mark = "  [green]← configured[/green]" if name == dep else ""
                console.print(f"  • {name}{mark}")
        else:
            console.print("  [yellow](resource reachable, but it has no deployments)[/yellow]")
        if dep not in (listed or []):
            console.print(
                f"\n[red]'{dep}' is NOT on this resource.[/red] The endpoint/key point to a "
                "different resource than where it was deployed, or the deployment name differs."
            )
    else:
        console.print(
            "  [yellow]Listing not available on this endpoint (common for Azure AI Foundry "
            "endpoints). Relying on the test call below.[/yellow]"
        )

    console.print("\n[bold]Test embedding call:[/bold]")
    try:
        client = build_embedding_client(settings)
        vec = client.embed_one("connectivity check")
        console.print(
            f"  [green]OK[/green] — got a {len(vec)}-dim vector from '{client.model_id}'."
        )
    except Exception as exc:
        console.print(f"  [red]FAILED[/red] — {type(exc).__name__}: {exc}")
        raise typer.Exit(code=1) from exc

    console.print("\n[bold]Test chat call:[/bold]")
    chat = build_chat_client(settings)
    if chat is None:
        console.print(
            "  [yellow]Chat not configured — skipping (answers will be deferred).[/yellow]"
        )
    else:
        try:
            reply = chat.complete(
                [
                    ChatMessage(role="system", content="Reply with the single word: ok"),
                    ChatMessage(role="user", content="ping"),
                ]
            )
            console.print(
                f"  [green]OK[/green] — '{chat.model_id}' replied ({len(reply)} chars)."
            )
        except Exception as exc:
            console.print(f"  [red]FAILED[/red] — {type(exc).__name__}: {exc}")
            raise typer.Exit(code=1) from exc


if __name__ == "__main__":
    app()
