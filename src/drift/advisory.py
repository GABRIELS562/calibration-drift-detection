"""Advisory plain-language summary for the drift-check run summary.

    uv run python -m drift.advisory --batch 7 >> "$GITHUB_STEP_SUMMARY"

**Advisory, not used for any decision.** This runs *after* the pipeline has
produced its verdict and exit code, in a separate step that cannot fail the
job. Nothing reads its output. No decision module imports it
(``tests/test_advisory.py``).

Without ``ANTHROPIC_API_KEY`` it renders the deterministic template and says
so. It always exits 0: a summary that cannot be written is reported, not
raised.
"""

import argparse
import sys
from typing import Any, Final

from drift.pipeline import evaluate
from drift.summarise import Summary, default_client, summarise

LABEL: Final = "advisory, not used for any decision"
_NO_CLIENT: Final = object()


def _source_line(summary: Summary, *, had_client: bool) -> str:
    if summary.source == "model":
        return f"Source: model `{summary.model}`, prompt v{summary.prompt_version}."
    reason = (
        "the model call failed or was refused"
        if had_client
        else "no ANTHROPIC_API_KEY is configured"
    )
    return f"Source: deterministic fallback, because {reason}."


def render(summary: Summary, *, batch: int, had_client: bool) -> str:
    quoted = "\n".join(f"> {line}" for line in summary.text.splitlines())
    return (
        f"### Summary of batch {batch} ({LABEL})\n\n"
        f"{quoted}\n\n"
        f"_{_source_line(summary, had_client=had_client)} The verdict above comes "
        "from the Westgard rules; this text changes nothing._\n"
    )


def main(argv: list[str] | None = None, *, client: Any = _NO_CLIENT) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--batch", type=int, required=True)
    args = parser.parse_args(argv)
    if client is _NO_CLIENT:
        client = default_client()
    try:
        result = evaluate(args.batch).result
        summary = summarise(result, client=client)
        print(render(summary, batch=args.batch, had_client=client is not None))
    except Exception as exc:  # advisory: report, never fail the run
        print(f"### Advisory summary unavailable ({LABEL})\n\n`{type(exc).__name__}: {exc}`\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
