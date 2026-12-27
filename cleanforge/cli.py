"""Command-line interface with a rich terminal forensic dashboard."""
from __future__ import annotations

import argparse
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .runner import run_pipeline

console = Console()


def _print_dashboard(summary: dict) -> None:
    b = summary["benchmark"]
    r = summary.get("recovery", {})

    console.print(Panel.fit(
        f"[bold cyan]CLEANFORGE[/bold cyan] v{__version__}  ·  forensic cleaning & leakage-safe ML prep\n"
        f"[dim]SHA-256 {summary['sha256'][:24]}...[/dim]",
        border_style="cyan",
    ))

    t = Table(title="Before -> After", show_lines=False, header_style="bold cyan")
    t.add_column("Metric", style="bold")
    t.add_column("Raw", justify="right", style="red")
    t.add_column("Clean", justify="right", style="green")
    t.add_column("Delta", justify="right", style="yellow")
    t.add_row("Rows", f"{summary['rows_before']:,}", f"{summary['rows_after']:,}",
              f"{summary['rows_after'] - summary['rows_before']:+,}")
    t.add_row("Quality score", f"{summary['quality_before'] * 100:.2f}%",
              f"{summary['quality_after'] * 100:.2f}%",
              f"{summary['quality_delta'] * 100:+.2f} pt")
    t.add_row("CV ROC-AUC", f"{b['raw_naive']['roc_auc']:.4f}",
              f"{b['clean']['roc_auc']:.4f}",
              f"{b['uplift']['roc_auc'] * 100:+.2f} pt")
    t.add_row("CV F1", f"{b['raw_naive']['f1']:.4f}", f"{b['clean']['f1']:.4f}",
              f"{b['uplift']['f1'] * 100:+.2f} pt")
    t.add_row("CV Brier (lower=better)", f"{b['raw_naive']['brier']:.4f}",
              f"{b['clean']['brier']:.4f}",
              f"{-b['uplift']['brier'] * 100:+.2f} pt")
    console.print(t)

    d = Table(title="Quality dimensions", header_style="bold violet")
    d.add_column("Dimension")
    d.add_column("Before", justify="right", style="red")
    d.add_column("After", justify="right", style="green")
    for key, after in summary["quality_dimensions_after"].items():
        before = summary["quality_dimensions_before"][key]
        d.add_row(key.replace("_", " ").title(), f"{before * 100:.1f}%",
                  f"{after * 100:.1f}%")
    console.print(d)

    console.print(Panel(
        f"Audit events: [bold]{summary['audit_events']:,}[/bold]  ·  "
        f"Quarantined: [bold]{summary['quarantined']}[/bold]  ·  "
        f"Features: [bold]{summary['feature_count']}[/bold]  ·  "
        f"Cell recovery vs truth: [bold]{r.get('cell_recovery_rate', 0) * 100:.2f}%[/bold]\n"
        f"Leakage guard: [bold magenta]{', '.join(summary['dropped_columns']) or 'none'}[/bold magenta] "
        f"(fake AUC {b['leakage_demo']['roc_auc']:.3f})",
        title="Forensic summary", border_style="green",
    ))

    out = Table(title="Deliverables", header_style="bold yellow")
    out.add_column("File")
    for path in summary["outputs"].values():
        out.add_row(path)
    console.print(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cleanforge",
        description="Forensic data cleaning + leakage-safe ML preprocessing pipeline",
    )
    sub = parser.add_subparsers(dest="command")
    demo = sub.add_parser("demo", help="Generate the deliberately messy dataset and run the full pipeline")
    demo.add_argument("--seed", type=int, default=2026)
    run = sub.add_parser("run", help="Run the pipeline on a given CSV")
    run.add_argument("--input", required=True, help="Path to a messy CSV")
    args = parser.parse_args(argv)

    if args.command is None:
        args.command = "demo"

    summary = run_pipeline(
        input_csv=args.input if args.command == "run" else None,
        generate=(args.command == "demo"),
        seed=args.seed if args.command == "demo" else 2026,
    )
    _print_dashboard(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
