#!/usr/bin/env python3
"""Read an OpenRouter catalog snapshot; never make inference or account changes.

Only Python's standard library is needed. Money is emitted as decimal strings,
or null when unknown, so small prices are not rounded away. Fixture mode never
uses the network, including when endpoint data is requested.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, DecimalException, InvalidOperation, localcontext
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


BASE_URL = "https://openrouter.ai/api/v1"
CATALOG_URL = BASE_URL + "/models"
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
TOKEN_PRICE_FIELDS = ("prompt", "completion", "input_cache_read", "input_cache_write")


class CatalogError(Exception):
    """An actionable failure that is safe to show without response bodies."""


class NoRedirect(HTTPRedirectHandler):
    """API reads must not forward a credential to a redirected destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def decimal_price(value: object, multiplier: int = 1) -> str | None:
    """Reject absent, malformed, infinite and negative sentinel prices."""
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number < 0 or abs(number.adjusted()) > 1000:
        return None
    try:
        with localcontext() as context:
            context.prec = max(28, len(number.as_tuple().digits) + 7)
            number *= multiplier
    except DecimalException:
        return None
    if number == 0:
        return "0"
    formatted = format(number, "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def pricing_fields(value: object) -> dict:
    raw = value if isinstance(value, dict) else None
    return {
        "pricing_raw": raw,
        "pricing_usd_per_million_tokens": {
            key: decimal_price(raw.get(key), 1_000_000) if raw is not None else None
            for key in TOKEN_PRICE_FIELDS
        },
        "other_pricing_raw": {
            key: item for key, item in raw.items() if key not in TOKEN_PRICE_FIELDS
        } if raw is not None else None,
    }


def decode_json(raw: bytes, source: str) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"), parse_constant=lambda _: None)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CatalogError(f"{source} is not valid UTF-8 JSON.") from exc
    if not isinstance(value, dict):
        raise CatalogError(f"{source} must contain a JSON object.")
    return value


def get_json(url: str, timeout: float, key: str | None = None) -> tuple[dict, str, str]:
    headers = {"Accept": "application/json", "User-Agent": "ai-api-optimizer-catalog/1"}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = Request(url, headers=headers, method="GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        hints = {
            401: "Authentication was rejected; verify the endpoint's API-key requirement.",
            403: "Access is not permitted for this credential or endpoint.",
            404: "The exact model endpoint was not found; refresh the catalog.",
            429: "Rate limited; wait before making another request.",
        }
        raise CatalogError(f"OpenRouter returned HTTP {exc.code}. " + hints.get(exc.code, "Try again later or check the current API documentation.")) from None
    except (URLError, TimeoutError, OSError, ValueError):
        # Do not echo request objects, headers or server bodies into logs.
        raise CatalogError("Could not read OpenRouter within the configured timeout; check network access and try again.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise CatalogError("OpenRouter response exceeded the 32 MiB read limit.")
    return decode_json(raw, "OpenRouter response"), hashlib.sha256(raw).hexdigest(), utc_now()


def endpoint_url(model_id: str) -> str:
    parts = model_id.split("/")
    if len(parts) < 2 or any(part in ("", ".", "..") for part in parts):
        raise CatalogError(f"Cannot build an endpoint path for model ID {model_id!r}.")
    return BASE_URL + "/models/" + "/".join(quote(part, safe="") for part in parts) + "/endpoints"


def endpoint_card(endpoint: dict) -> dict:
    card = {
        "provider_name": endpoint.get("provider_name"),
        "tag": endpoint.get("tag"),
        "status_raw": endpoint.get("status"),
        "uptime_last_30m_raw": endpoint.get("uptime_last_30m"),
        "latency_last_30m_raw": endpoint.get("latency_last_30m"),
        "throughput_last_30m_raw": endpoint.get("throughput_last_30m"),
        "context_length": endpoint.get("context_length"),
        "max_output_tokens_capacity": endpoint.get("max_completion_tokens"),
        "supported_parameters": endpoint.get("supported_parameters"),
        "quantization": endpoint.get("quantization"),
        "supports_implicit_caching": endpoint.get("supports_implicit_caching"),
    }
    card.update(pricing_fields(endpoint.get("pricing")))
    return card


def normalize_endpoints(value: object, model_id: str) -> list[dict]:
    if not isinstance(value, dict) or not isinstance(value.get("data"), dict):
        raise CatalogError(f"Endpoint response for {model_id!r} must have an object-valued 'data'.")
    rows = value["data"].get("endpoints")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CatalogError(f"Endpoint response for {model_id!r} must have a list at data.endpoints.")
    return [endpoint_card(row) for row in rows]


def build_snapshot(args: argparse.Namespace) -> dict:
    processed_at = utc_now()
    if args.input:
        try:
            raw = args.input.read_bytes()
        except OSError:
            raise CatalogError(f"Cannot read catalog fixture: {args.input}") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise CatalogError("Catalog fixture exceeded the 32 MiB read limit.")
        catalog = decode_json(raw, "Catalog fixture")
        provenance = {
            "kind": "fixture", "url": CATALOG_URL,
            "fixture_path": str(args.input.resolve()),
            "retrieved_at_utc": None, "processed_at_utc": processed_at,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    else:
        # Public catalog discovery deliberately sends no credential.
        catalog, digest, retrieved_at = get_json(CATALOG_URL, args.timeout)
        provenance = {
            "kind": "live", "url": CATALOG_URL, "fixture_path": None,
            "retrieved_at_utc": retrieved_at, "processed_at_utc": processed_at,
            "sha256": digest,
        }
    rows = catalog.get("data")
    if not isinstance(rows, list):
        raise CatalogError("Catalog must have a list at 'data'.")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise CatalogError("Every catalog row must have a nonempty string 'id'.")
        if row["id"] in indexed:
            raise CatalogError(f"Catalog contains a duplicate model ID: {row['id']!r}.")
        indexed[row["id"]] = row
    requested = list(dict.fromkeys(args.model or []))
    missing = [model_id for model_id in requested if model_id not in indexed]
    if missing:
        raise CatalogError("Exact model IDs absent from catalog: " + ", ".join(repr(value) for value in missing) + ". No partial matches were substituted.")
    selected = [indexed[model_id] for model_id in requested] if requested else rows
    cards = []
    for row in selected:
        architecture = row.get("architecture") if isinstance(row.get("architecture"), dict) else {}
        top = row.get("top_provider") if isinstance(row.get("top_provider"), dict) else {}
        card = {
            "id": row["id"], "canonical_slug": row.get("canonical_slug"),
            "name": row.get("name"), "created_unix": row.get("created"),
            "expiration_date": row.get("expiration_date"),
            "input_modalities": architecture.get("input_modalities"),
            "output_modalities": architecture.get("output_modalities"),
            "supported_parameters": row.get("supported_parameters"),
            "context_length": row.get("context_length"),
            "max_output_tokens_capacity": top.get("max_completion_tokens"),
            "per_request_limits": row.get("per_request_limits"),
            "endpoints": None, "endpoints_provenance": None,
        }
        card.update(pricing_fields(row.get("pricing")))
        if args.endpoints:
            url = endpoint_url(row["id"])
            if args.input:
                fixtures = catalog.get("endpoints_by_model")
                if not isinstance(fixtures, dict) or row["id"] not in fixtures:
                    raise CatalogError(f"Offline endpoint fixture missing at endpoints_by_model[{row['id']!r}]. No network request was made.")
                response = fixtures[row["id"]]
                endpoint_provenance = {
                    "kind": "fixture", "url": url, "retrieved_at_utc": None,
                    "fixture_catalog_sha256": provenance["sha256"],
                }
            else:
                response, digest, retrieved_at = get_json(url, args.timeout, os.environ.get("OPENROUTER_API_KEY"))
                endpoint_provenance = {
                    "kind": "live", "url": url, "retrieved_at_utc": retrieved_at,
                    "sha256": digest,
                }
            card["endpoints"] = normalize_endpoints(response, row["id"])
            card["endpoints_provenance"] = endpoint_provenance
        cards.append(card)
    return {
        "schema_version": 1,
        "source": provenance,
        "catalog_model_count": len(rows), "selected_model_count": len(cards),
        "notes": [
            "Only prompt/completion/cache token rates are converted to USD per million tokens; other billing units remain raw.",
            "Null normalized prices are unknown, not free. Decimal strings preserve sub-cent values.",
            "Output-token capacity is not speed. Provider performance snapshots are not application end-to-end measurements.",
            "Catalog presence and provider status alone do not prove access, required capabilities or successful inference.",
        ],
        "models": cards,
    }


def write_json(value: dict, output: Path | None) -> None:
    content = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if output is None:
        sys.stdout.write(content)
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        os.replace(temporary, output)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Use raw catalog JSON fixture; disables all network access.")
    parser.add_argument("--model", action="append", default=[], help="Exact routable catalog ID; repeat for multiple models. No partial matching.")
    parser.add_argument("--endpoints", action="store_true", help="Include provider endpoint snapshots for explicitly selected models (maximum 20).")
    parser.add_argument("--output", type=Path, help="Write JSON atomically to this path; otherwise print JSON.")
    parser.add_argument("--timeout", type=float, default=20.0, help="Per-request timeout in seconds, greater than 0 and at most 120 (default: 20).")
    args = parser.parse_args(argv)
    if not 0 < args.timeout <= 120:
        parser.error("--timeout must be greater than 0 and at most 120 seconds")
    if any(not value or value != value.strip() for value in args.model):
        parser.error("--model must be nonempty and contain no leading/trailing whitespace")
    if args.endpoints and not 1 <= len(set(args.model)) <= 20:
        parser.error("--endpoints requires between 1 and 20 exact --model arguments")
    if args.input and args.output and args.input.resolve() == args.output.resolve():
        parser.error("--output must differ from the input fixture")
    try:
        write_json(build_snapshot(args), args.output)
    except (CatalogError, OSError, ValueError) as exc:
        print(f"Catalog error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
