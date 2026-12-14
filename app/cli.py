"""Review a unified diff with the local agents: no GitHub App, no database.

    git diff main | python -m app.cli review [--model qwen2.5-coder]

Prints JSON {"model": ..., "findings": [...]}. If the model can't be reached or fails, prints the reason
to stderr and exits 1, with no result: a review that never ran must not read as a clean one.
"""

import argparse
import asyncio
import json
import re
import sys

from app.core.llm import llm
from app.services.ai_reviewer import AIReviewerService

FILE_HEADER = re.compile(r"^diff --git a/.+? b/(.+)$", re.MULTILINE)


def split_diff(text: str) -> dict[str, str]:
    """One entry per file: its path (new side) and its part of the diff."""
    starts = list(FILE_HEADER.finditer(text))
    if not starts:
        return {"diff": text} if text.strip() else {}
    ends = [m.start() for m in starts[1:]] + [len(text)]
    return {m.group(1): text[m.start() : end] for m, end in zip(starts, ends)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m app.cli", description=__doc__.split("\n\n")[0]
    )
    sub = ap.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="review the unified diff on stdin")
    review.add_argument(
        "--model",
        default=llm.llm_model_name,
        help="Ollama model (default: LLM_MODEL_NAME)",
    )
    args = ap.parse_args(argv)

    llm.llm_model_name = args.model
    files = split_diff(sys.stdin.read())
    try:
        result = asyncio.run(AIReviewerService().analyze_diff(files))
    except Exception as exc:  # noqa: BLE001 - any failure means no review; say why
        print(f"review failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    findings = [f.model_dump(mode="json") for f in result.findings]
    print(json.dumps({"model": args.model, "findings": findings}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
