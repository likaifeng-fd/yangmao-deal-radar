#!/usr/bin/env python3
"""Validate Yangmao Deal Radar data files (standard library only)."""

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

CATEGORIES = {"ai-membership", "api-credits", "servers", "domains",
              "software", "games", "memberships", "other"}
TIERS = {"S", "A", "B", "C"}
VERIFICATION = {"verified", "unverified"}
RISK_KEYS = ["cardRequired", "realNameRequired", "autoRenew",
             "regionRestriction", "newUserOnly"]
RISK_VALUES = {"yes", "no", "unknown"}
REQUIRED = ["id", "product", "benefit", "originalPrice", "category", "tier",
            "claimUrl", "sourceUrl", "verificationStatus", "discoveredAt",
            "expiresAt", "permanent", "conditions", "risks"]
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _is_url(value):
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _parse_date(value):
    return date.fromisoformat(value)


def _parse_datetime(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_deals(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return data.get("deals", [])
    if isinstance(data, list):
        return data
    raise ValueError("top level must be an object with a 'deals' array or a list")


def validate_deals(deals):
    """Return a list of human-readable error strings (empty means valid)."""
    errors = []
    if not isinstance(deals, list):
        return ["deals must be an array"]
    seen_ids = {}
    seen_offers = {}
    for index, deal in enumerate(deals):
        label = deal.get("id", f"#{index}") if isinstance(deal, dict) else f"#{index}"
        if not isinstance(deal, dict):
            errors.append(f"{label}: entry must be an object")
            continue
        for field in REQUIRED:
            if field not in deal:
                errors.append(f"{label}: missing required field '{field}'")
        deal_id = deal.get("id")
        if isinstance(deal_id, str):
            if not ID_RE.match(deal_id):
                errors.append(f"{label}: id must be lowercase letters, digits and hyphens")
            if deal_id in seen_ids:
                errors.append(f"{label}: duplicate id (also at index {seen_ids[deal_id]})")
            seen_ids.setdefault(deal_id, index)
        for field in ("product", "benefit"):
            if field in deal and not (isinstance(deal[field], str) and deal[field].strip()):
                errors.append(f"{label}: '{field}' must be a non-empty string")
        if deal.get("category") not in CATEGORIES and "category" in deal:
            errors.append(f"{label}: unknown category '{deal.get('category')}'")
        if deal.get("tier") not in TIERS and "tier" in deal:
            errors.append(f"{label}: tier must be one of S/A/B/C")
        if deal.get("verificationStatus") not in VERIFICATION and "verificationStatus" in deal:
            errors.append(f"{label}: verificationStatus must be verified or unverified")
        for field in ("claimUrl", "sourceUrl"):
            if field in deal and not _is_url(deal[field]):
                errors.append(f"{label}: '{field}' must be an http(s) URL")
        discovered = None
        if "discoveredAt" in deal:
            try:
                discovered = _parse_date(deal["discoveredAt"])
            except (TypeError, ValueError):
                errors.append(f"{label}: discoveredAt must be YYYY-MM-DD")
        if deal.get("expiresAt") is not None:
            try:
                expires = _parse_datetime(deal["expiresAt"])
                if discovered and expires.date() < discovered:
                    errors.append(f"{label}: expiresAt is before discoveredAt")
            except (TypeError, ValueError, AttributeError):
                errors.append(f"{label}: expiresAt must be ISO 8601 or null")
        if "permanent" in deal and not isinstance(deal["permanent"], bool):
            errors.append(f"{label}: permanent must be true or false")
        risks = deal.get("risks")
        if not isinstance(risks, dict):
            if "risks" in deal:
                errors.append(f"{label}: risks must be an object")
        else:
            for key in RISK_KEYS:
                if key not in risks:
                    errors.append(f"{label}: risks missing '{key}' (use 'unknown' if unsure)")
                elif risks[key] not in RISK_VALUES:
                    errors.append(f"{label}: risks.{key} must be yes/no/unknown")
        product = str(deal.get("product", "")).strip().lower()
        claim = str(deal.get("claimUrl", "")).strip().rstrip("/").lower()
        if product and claim:
            key = (product, claim)
            if key in seen_offers:
                errors.append(f"{label}: duplicate offer (same product + claimUrl as index {seen_offers[key]})")
            seen_offers.setdefault(key, index)
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a deals.json file.")
    parser.add_argument("path", nargs="?", default="data/deals.json",
                        help="path to deals.json (default: data/deals.json)")
    args = parser.parse_args(argv)
    try:
        deals = load_deals(args.path)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read {args.path}: {exc}", file=sys.stderr)
        return 2
    errors = validate_deals(deals)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"{len(errors)} error(s) in {args.path}", file=sys.stderr)
        return 1
    print(f"OK: {len(deals)} deal(s) valid in {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
