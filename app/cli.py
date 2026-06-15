"""Small operational CLI for seeding and promoting prompt labels."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

import httpx


def _headers(api_key: str) -> dict[str, str]:
    return {"X-API-Key": api_key, "Content-Type": "application/json"}


def _seed(args: argparse.Namespace) -> int:
    response = httpx.post(
        f"{args.url.rstrip('/')}/api/v1/admin/seed",
        headers=_headers(args.admin_key),
        timeout=args.timeout,
    )
    response.raise_for_status()
    print(response.json())
    return 0


def _promote(args: argparse.Namespace) -> int:
    base_url = args.url.rstrip("/")
    client = httpx.Client(headers=_headers(args.admin_key), timeout=args.timeout)

    history = client.get(f"{base_url}/api/v1/prompts/{args.prompt_id}/history")
    history.raise_for_status()
    data = history.json()

    candidate_version = data.get("labels", {}).get(args.from_label)
    if candidate_version is None:
        print(
            f"No '{args.from_label}' label found for prompt '{args.prompt_id}'",
            file=sys.stderr,
        )
        return 2

    evals = data.get("evals", {}).get(str(candidate_version), [])
    if not evals:
        print(
            f"No eval runs attached to candidate version {candidate_version}",
            file=sys.stderr,
        )
        return 3

    latest_eval = evals[0]
    metrics = latest_eval.get("metrics", {})
    failures: list[str] = []
    for threshold in args.threshold:
        metric_name, _, raw_value = threshold.partition("=")
        if not metric_name or not raw_value:
            print(f"Invalid threshold '{threshold}', expected metric=value", file=sys.stderr)
            return 4
        required = float(raw_value)
        actual = float(metrics.get(metric_name, 0.0))
        if actual < required:
            failures.append(f"{metric_name}: {actual} < {required}")

    if failures or not latest_eval.get("passed", False):
        print("Promotion blocked; eval gate did not pass:", file=sys.stderr)
        if not latest_eval.get("passed", False):
            print("- latest eval run has passed=false", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 5

    response = client.put(
        f"{base_url}/api/v1/prompts/{args.prompt_id}/labels/{args.to_label}",
        json={
            "version": candidate_version,
            "actor": args.actor,
            "reason": "eval-gated promotion",
        },
    )
    response.raise_for_status()
    print(response.json())
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prompt Registry operations")
    parser.add_argument("--url", default="http://localhost:8010")
    parser.add_argument("--admin-key", required=True)
    parser.add_argument("--timeout", type=float, default=10.0)

    subcommands = parser.add_subparsers(dest="command", required=True)

    seed_parser = subcommands.add_parser("seed", help="Seed from ai-agent code registry")
    seed_parser.set_defaults(func=_seed)

    promote_parser = subcommands.add_parser(
        "promote",
        help="Promote a candidate label after attached eval metrics pass thresholds",
    )
    promote_parser.add_argument("--prompt-id", required=True)
    promote_parser.add_argument("--from-label", default="candidate")
    promote_parser.add_argument("--to-label", default="production")
    promote_parser.add_argument("--actor", default="prompt-registry-cli")
    promote_parser.add_argument(
        "--threshold",
        action="append",
        default=[],
        help="Metric gate in metric=value form. Can be supplied more than once.",
    )
    promote_parser.set_defaults(func=_promote)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
