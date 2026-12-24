#!/usr/bin/env python3
"""Generate a Markdown daily report from deals.json (standard library only)."""

import argparse
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import load_deals  # noqa: E402

TIER_ORDER = ["S", "A", "B", "C"]
TIER_ICON = {"S": "🔴", "A": "🟠", "B": "🟢", "C": "⚪"}
RISK_LABEL = {"cardRequired": "绑卡", "realNameRequired": "实名",
              "autoRenew": "自动续费", "regionRestriction": "地区限制",
              "newUserOnly": "仅新用户"}


def _expires(deal):
    value = deal.get("expiresAt")
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _risk_text(deal):
    risks = deal.get("risks", {})
    parts = []
    for key, label in RISK_LABEL.items():
        value = risks.get(key, "unknown")
        if value == "yes":
            if key == "newUserOnly":
                parts.append(label)
            elif key == "regionRestriction":
                parts.append(f"有{label}")
            else:
                parts.append(f"需{label}")
        elif value == "unknown":
            parts.append(f"{label}待确认")
    return "、".join(parts) if parts else "无已知门槛"


def _line(deal):
    expires = _expires(deal)
    deadline = expires.strftime("%Y-%m-%d %H:%M %Z") if expires else "无公布截止日"
    verified = "已核实" if deal.get("verificationStatus") == "verified" else "未核实"
    return (f"- **{deal.get('product', '?')}**：{deal.get('benefit', '')}"
            f"（原价 {deal.get('originalPrice', '—')}；截止 {deadline}；"
            f"{_risk_text(deal)}；{verified}）{deal.get('claimUrl', '')}")


def build_report(deals, now=None):
    now = now or datetime.now(timezone.utc)
    counts = Counter(d.get("tier") for d in deals)
    lines = [f"# 🐑 羊毛情报局福利日报 · {now.date().isoformat()}", ""]
    summary = "、".join(f"{TIER_ICON[t]} {t}级 {counts.get(t, 0)}" for t in TIER_ORDER)
    lines.append(f"共收录 {len(deals)} 条：{summary}。")
    lines.append("")

    soon = [d for d in deals
            if _expires(d) and now <= _expires(d) <= now + timedelta(hours=24)]
    lines.append("## ⏰ 24 小时内截止")
    lines.extend([_line(d) for d in soon] or ["- 无"])
    lines.append("")

    for tier in TIER_ORDER:
        items = [d for d in deals if d.get("tier") == tier]
        lines.append(f"## {TIER_ICON[tier]} {tier}级（{len(items)}）")
        lines.extend([_line(d) for d in items] or ["- 无"])
        lines.append("")

    permanent = [d for d in deals if d.get("permanent")]
    lines.append("## ♾️ 永久免费")
    lines.extend([_line(d) for d in permanent] or ["- 无"])
    lines.append("")
    lines.append("> 只做信息整理，不代付、不绑卡、不提交个人信息、不代注册/领取；领取请在官方页面自行操作。")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a Markdown daily report.")
    parser.add_argument("path", nargs="?", default="data/deals.json",
                        help="path to deals.json (default: data/deals.json)")
    parser.add_argument("--output", "-o", help="write report to this file instead of stdout")
    parser.add_argument("--now", help="reference time in ISO 8601 (for testing)")
    args = parser.parse_args(argv)
    try:
        deals = load_deals(args.path)
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read {args.path}: {exc}", file=sys.stderr)
        return 2
    now = None
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
    report = build_report(deals, now=now)
    if args.output:
        Path(args.output).write_text(report, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
