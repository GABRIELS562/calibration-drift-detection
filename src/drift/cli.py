"""Command line for the approval gate.

    uv run python -m drift.cli status
    uv run python -m drift.cli approve 3 --actor analyst@lab --reason "sensors replaced"
    uv run python -m drift.cli reject  4 --actor analyst@lab --reason "regression on acetaldehyde"
    uv run python -m drift.cli rollback --actor analyst@lab --reason "v4 misbehaving"
    uv run python -m drift.cli verify-audit --path audit/audit.jsonl [--extends before.jsonl]

``--actor`` defaults to ``$DRIFT_ACTOR`` (set by the CI approval job to the
GitHub user who approved the deployment), but never to an anonymous value.
"""

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Final

import mlflow

from drift.audit import (
    AUDIT_LOG_PATH,
    ChainError,
    verify_append_only,
    verify_chain,
    write_verification,
)
from drift.registry import (
    ApprovalError,
    approve,
    audit_trail,
    production_version,
    reject,
    rollback,
)
from drift.train import DEFAULT_TRACKING_URI

_STATUS_WIDTH: Final = 16
EXIT_REFUSED: Final = 2
EXIT_AUDIT_INVALID: Final = 3
_VERSION_PATTERN: Final = re.compile(r"[1-9][0-9]*")


def _model_version(value: str) -> str:
    """Registry versions are positive integers; refuse anything else at the boundary."""
    if not _VERSION_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(f"version must be a positive integer, got {value!r}")
    return value


def _set_tracking_uri() -> None:
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI))


def _print_status() -> None:
    current = production_version()
    print(f"production: {'version ' + current if current else 'nothing promoted'}\n")
    header = f"{'ver':>4}  {'status':<{_STATUS_WIDTH}}  {'actor':<18}  trigger / reason"
    print(header)
    print("-" * len(header))
    for entry in audit_trail():
        status = entry.get("approval_status", "?")
        actor = (
            entry.get("approved_by")
            or entry.get("rejected_by")
            or entry.get("rolled_back_by")
            or "—"
        )
        detail = (
            entry.get("approval_reason")
            or entry.get("rejection_reason")
            or entry.get("trigger", "")
        )
        marker = " *" if entry["version"] == current else "  "
        print(f"{entry['version']:>4}{marker}{status:<{_STATUS_WIDTH}}  {actor:<18}  {detail[:60]}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="drift.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show the registry and who approved what")
    for name, help_text in (
        ("approve", "promote a pending candidate"),
        ("reject", "record a rejected candidate"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("version", type=_model_version)
        p.add_argument("--actor", default=os.environ.get("DRIFT_ACTOR", ""))
        p.add_argument("--reason", required=True)
    p = sub.add_parser("rollback", help="restore the previous approved version")
    p.add_argument("--actor", default=os.environ.get("DRIFT_ACTOR", ""))
    p.add_argument("--reason", required=True)
    p = sub.add_parser("verify-audit", help="verify the hash chain of an audit log")
    p.add_argument("--path", type=Path, default=AUDIT_LOG_PATH)
    p.add_argument("--extends", type=Path, help="earlier copy the log must only extend")
    p.add_argument("--result", type=Path, help="also write the outcome as JSON here")
    return parser


def _verify_audit(path: Path, extends: Path | None, result: Path | None) -> int:
    """Exit 0 only if the log verifies (and only grew, when ``extends`` is given)."""
    if result is not None:
        write_verification(path, result)  # recorded whether it passes or not
    try:
        if not path.is_file():
            raise ChainError(f"no audit log at {path}")
        count = verify_append_only(extends, path) if extends else verify_chain(path)
    except ChainError as exc:
        print(f"AUDIT VERIFICATION FAILED: {path}: {exc}", file=sys.stderr)
        return EXIT_AUDIT_INVALID
    print(f"{path}: {count} entries verified")
    return 0


def _run_gate(args: argparse.Namespace) -> None:
    if args.command == "status":
        _print_status()
    elif args.command == "approve":
        version = approve(args.version, actor=args.actor, reason=args.reason)
        print(f"approved version {version} -> production (by {args.actor})")
    elif args.command == "reject":
        version = reject(args.version, actor=args.actor, reason=args.reason)
        print(f"rejected version {version} (by {args.actor})")
    elif args.command == "rollback":
        restored = rollback(actor=args.actor, reason=args.reason)
        print(f"rolled back: production -> version {restored} (by {args.actor})")


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "verify-audit":
        return _verify_audit(args.path, args.extends, args.result)
    _set_tracking_uri()
    try:
        _run_gate(args)
    except ApprovalError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    return 0


if __name__ == "__main__":
    sys.exit(main())
