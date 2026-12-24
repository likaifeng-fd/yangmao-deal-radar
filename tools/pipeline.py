#!/usr/bin/env python3
"""Automated fetching & verification pipeline (standard library only).

Fetches *public* information from configured sources (official APIs,
Hacker News, GitHub search, RSS), normalizes and de-duplicates candidates,
gives each a heuristic S/A/B/C grade plus risk-label clues, lightly
verifies candidate URLs, and writes a candidates report.

Safety boundaries: this tool only reads public pages/APIs. It never logs
in, never submits forms, never pays, binds cards, or claims anything.
Claiming a deal is always done by the user on the official page.

Default mode is dry-run: it writes candidates.json / candidates.md and
does not touch data/deals.json. Pass --apply to merge verified (or
high-scoring, with --min-score) candidates into data/deals.json after
validation, archiving expired entries.
"""

import argparse
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import load_deals, validate_deals  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "YangmaoDealRadar/0.2 (+https://github.com/likaifeng-fd/yangmao-deal-radar)"
TIER_ORDER = ["S", "A", "B", "C"]
TRACKING_PARAMS = {"fbclid", "gclid", "dclid", "msclkid", "igshid", "spm",
                   "ref", "ref_src", "ref_url", "mc_cid", "mc_eid",
                   "_hsenc", "_hsmi", "vero_id", "yclid", "twclid"}


# --------------------------------------------------------------------------
# Fetching (public pages only; failures are reported, never fatal)
# --------------------------------------------------------------------------

def fetch_url(url, timeout=15):
    """GET a public URL. Returns {status, final_url, text} or raises."""
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/rss+xml, text/html, */*",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(1024 * 512)
            return {"status": response.status,
                    "final_url": response.geturl(),
                    "text": body.decode("utf-8", errors="ignore")}
    except urllib.error.HTTPError as exc:
        body = exc.read(1024 * 64) if exc.fp else b""
        return {"status": exc.code, "final_url": exc.geturl() or url,
                "text": body.decode("utf-8", errors="ignore")}


def load_sources(config_path):
    data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    sources = data.get("sources", []) if isinstance(data, dict) else data
    return [s for s in sources if isinstance(s, dict) and s.get("url")]


def source_urls(source):
    queries = source.get("queries") or []
    if "{query}" in source["url"] and queries:
        return [source["url"].replace("{query}", urllib.parse.quote(q))
                for q in queries]
    return [source["url"]]


# --------------------------------------------------------------------------
# Parsers: raw payload -> unified candidate dicts
# --------------------------------------------------------------------------

def _candidate(source, title, url, summary="", product=None, benefit="",
               original_price="", expires_at=None, permanent=False,
               published_at=None, raw=None):
    title = re.sub(r"\s+", " ", html.unescape(str(title or ""))).strip()
    summary = re.sub(r"\s+", " ",
                     html.unescape(re.sub(r"<[^>]+>", " ", str(summary or "")))).strip()
    return {
        "title": title,
        "product": (product or title).strip(),
        "url": str(url or "").strip(),
        "source": source.get("name", "unknown"),
        "source_type": source.get("type", "unknown"),
        "official": bool(source.get("official")),
        "official_domains": list(source.get("official_domains") or []),
        "category": source.get("category") or "other",
        "published_at": published_at,
        "summary": summary[:500],
        "benefit": benefit,
        "original_price": original_price,
        "expires_at": expires_at,
        "permanent": bool(permanent),
        "raw": raw or {},
    }


def parse_epic(payload, source):
    elements = (payload.get("data", {}).get("Catalog", {})
                .get("searchStore", {}).get("elements", []))
    candidates = []
    for element in elements:
        promotions = element.get("promotions") or {}
        current = []
        for group in promotions.get("promotionalOffers") or []:
            current.extend(group.get("promotionalOffers") or [])
        total = (element.get("price") or {}).get("totalPrice") or {}
        is_free_now = bool(current) and total.get("discountPrice") == 0
        if not is_free_now:
            continue
        slug = element.get("productSlug") or ""
        mappings = (element.get("catalogNs") or {}).get("mappings") or []
        if mappings and mappings[0].get("pageSlug"):
            slug = mappings[0]["pageSlug"]
        slug = re.sub(r"/home$", "", slug or "")
        url = (f"https://store.epicgames.com/zh-CN/p/{slug}" if slug
               else "https://store.epicgames.com/zh-CN/free-games")
        fmt = total.get("fmtPrice") or {}
        candidates.append(_candidate(
            source, element.get("title"), url,
            summary="Epic Games Store 限时免费游戏，领取后永久保留。",
            product=f"Epic 免费游戏《{element.get('title', '')}》",
            benefit="限时免费领取，领取后永久保留",
            original_price=fmt.get("originalPrice", ""),
            expires_at=current[0].get("endDate"),
            published_at=element.get("effectiveDate"),
            raw={"id": element.get("id"), "slug": slug}))
    return candidates


def parse_hackernews(payload, source):
    candidates = []
    for hit in payload.get("hits", []):
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        candidates.append(_candidate(
            source, hit.get("title"), url,
            summary=hit.get("story_text") or "",
            published_at=hit.get("created_at"),
            raw={"objectID": hit.get("objectID"), "author": hit.get("author")}))
    return candidates


def parse_github(payload, source):
    candidates = []
    for item in payload.get("items", []):
        summary = item.get("description") or ""
        topics = item.get("topics") or []
        if topics:
            summary += " Topics: " + ", ".join(topics)
        candidates.append(_candidate(
            source, item.get("full_name"), item.get("html_url"),
            summary=summary, product=item.get("full_name"),
            published_at=item.get("pushed_at") or item.get("created_at"),
            raw={"stars": item.get("stargazers_count"),
                 "homepage": item.get("homepage") or "",
                 "topics": topics}))
    return candidates


def _xml_text(element, *names):
    for name in names:
        child = element.find(name)
        if child is not None and child.text:
            return child.text.strip()
    return ""


def parse_rss(payload_text, source):
    root = ET.fromstring(payload_text)
    candidates = []
    # RSS 2.0
    for item in root.iter("item"):
        link = _xml_text(item, "link")
        candidates.append(_candidate(
            source, _xml_text(item, "title"), link,
            summary=_xml_text(item, "description"),
            published_at=_xml_text(item, "pubDate") or None))
    # Atom
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        link = ""
        for link_el in entry.findall("atom:link", ns):
            if link_el.get("rel") in (None, "alternate"):
                link = link_el.get("href", "")
                break
        title = entry.findtext("atom:title", default="", namespaces=ns)
        summary = entry.findtext("atom:summary", default="", namespaces=ns)
        updated = entry.findtext("atom:updated", default="", namespaces=ns)
        candidates.append(_candidate(source, title, link, summary=summary,
                                     published_at=updated or None))
    return [c for c in candidates if c["title"] and c["url"]]


PARSERS = {"epic": parse_epic, "hackernews": parse_hackernews,
           "github": parse_github}


def parse_payload(source, text):
    if source.get("type") == "rss":
        return parse_rss(text, source)
    parser = PARSERS.get(source.get("type"))
    if parser is None:
        raise ValueError(f"unknown source type: {source.get('type')}")
    return parser(json.loads(text), source)


FIXTURE_FILES = {"epic": "epic.json", "hackernews": "hackernews.json",
                 "github": "github.json", "rss": "rss.xml"}


def collect_candidates(sources, timeout=15, offline_fixture=None, fetcher=None):
    """Fetch every enabled source. Returns (candidates, source_results)."""
    fetcher = fetcher or (lambda url: fetch_url(url, timeout=timeout))
    candidates, results = [], []
    seen_types = set()
    for source in sources:
        if not source.get("enabled", True):
            results.append({"source": source.get("name"), "status": "disabled",
                            "candidates": 0, "errors": []})
            continue
        if offline_fixture:
            # One fixture per source type keeps offline runs deterministic.
            if source.get("type") in seen_types:
                continue
            seen_types.add(source.get("type"))
            fixture = Path(offline_fixture) / FIXTURE_FILES.get(source.get("type"), "")
            try:
                text = fixture.read_text(encoding="utf-8")
                found = parse_payload(source, text)
                candidates.extend(found)
                results.append({"source": source.get("name"), "status": "fixture",
                                "candidates": len(found), "errors": []})
            except (OSError, ValueError, ET.ParseError) as exc:
                results.append({"source": source.get("name"), "status": "error",
                                "candidates": 0, "errors": [str(exc)]})
            continue
        found, errors = [], []
        for url in source_urls(source):
            try:
                response = fetcher(url)
                if response["status"] >= 400:
                    errors.append(f"{url} -> HTTP {response['status']}")
                    continue
                found.extend(parse_payload(source, response["text"]))
            except Exception as exc:  # network/parse failure: skip, report
                errors.append(f"{url} -> {type(exc).__name__}: {exc}")
        candidates.extend(found)
        results.append({"source": source.get("name"),
                        "status": "ok" if found else ("error" if errors else "empty"),
                        "candidates": len(found), "errors": errors})
    return candidates, results


# --------------------------------------------------------------------------
# Normalization, de-duplication, grading, risk clues
# --------------------------------------------------------------------------

def normalize_url(url):
    """Canonical form for de-duplication: drop tracking params/fragments."""
    parsed = urllib.parse.urlparse(str(url or "").strip())
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = parsed.port
    if port and not ((scheme == "https" and port == 443)
                     or (scheme == "http" and port == 80)):
        host = f"{host}:{port}"
    path = re.sub(r"/+$", "", parsed.path or "") or "/"
    params = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query)
              if not k.lower().startswith("utm_")
              and k.lower() not in TRACKING_PARAMS]
    query = urllib.parse.urlencode(sorted(params))
    return urllib.parse.urlunparse((scheme, host, path, "", query, ""))


def _title_key(title):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(title or "").lower())


def dedupe_candidates(candidates, existing_deals):
    """Drop candidates already in deals.json or duplicated within the run."""
    existing_urls, existing_products = set(), set()
    for deal in existing_deals:
        for field in ("claimUrl", "sourceUrl"):
            if deal.get(field):
                existing_urls.add(normalize_url(deal[field]))
        if deal.get("product"):
            existing_products.add(_title_key(deal["product"]))
    kept, dropped, seen_urls, seen_titles = [], [], set(), set()
    for cand in candidates:
        key = normalize_url(cand["url"])
        title_key = _title_key(cand["title"])
        if key in existing_urls:
            dropped.append({**cand, "drop_reason": "already in data/deals.json (URL)"})
        elif key in seen_urls:
            dropped.append({**cand, "drop_reason": "duplicate URL in this run"})
        elif title_key and title_key in seen_titles:
            dropped.append({**cand, "drop_reason": "duplicate title in this run"})
        elif title_key and title_key in existing_products:
            dropped.append({**cand, "drop_reason": "already in data/deals.json (product)"})
        else:
            seen_urls.add(key)
            if title_key:
                seen_titles.add(title_key)
            kept.append(cand)
    return kept, dropped


CATEGORY_KEYWORDS = [
    ("servers", ["vps", "cloud server", "free server", "免费服务器", "云服务器"]),
    ("domains", ["free domain", "免费域名", "domain promo"]),
    ("api-credits", ["api credit", "free credits", "token", "额度", "算力"]),
    ("ai-membership", ["chatgpt", "claude", "ai membership", "ai 会员", "copilot"]),
    ("games", ["free game", "免费游戏", "giveaway", "游戏礼包"]),
    ("software", ["license", "授权", "software", "正版软件"]),
    ("memberships", ["membership", "会员", "subscription", "订阅"]),
]


def classify_category(candidate):
    if candidate.get("category") and candidate["category"] != "other":
        return candidate["category"]
    text = f"{candidate['title']} {candidate['summary']}".lower()
    for category, keywords in CATEGORY_KEYWORDS:
        if any(k in text for k in keywords):
            return category
    return candidate.get("category") or "other"


# (points, reason, keywords) — heuristic only; humans make the final call.
SCORE_SIGNALS = [
    (45, "免费服务器/云主机", ["free server", "free vps", "cloud server free",
                               "免费服务器", "免费云服务器"]),
    (45, "永久/终身授权", ["perpetual license", "lifetime license",
                           "lifetime deal", "永久授权", "终身授权"]),
    (35, "开源项目专属额度/计划", ["open source credits", "for open source",
                                    "开源项目", "oss program"]),
    (30, "免费额度/积分", ["free credits", "free credit", "免费额度", "赠送额度"]),
    (25, "长期免费层", ["free tier", "always free", "free plan", "永久免费",
                         "长期免费"]),
    (20, "限时免费/限免", ["free for a limited", "limited-time free",
                           "限时免费", "限免", "免费领取"]),
    (15, "免费试用/体验", ["free trial", "免费试用", "免费体验"]),
    (15, "免费游戏/礼包", ["free game", "免费游戏", "giveaway", "礼包"]),
    (10, "一年/长期免费", ["free for a year", "1 year free", "一年免费", "首年免费"]),
    (-15, "只是折扣/优惠券", ["% off", "discount", "coupon", "折扣", "优惠券"]),
]


def score_candidate(candidate):
    text = f"{candidate['title']} {candidate['summary']} {candidate.get('benefit', '')}".lower()
    score, reasons = 10, []
    if candidate.get("official"):
        score += 15
        reasons.append("官方源 +15")
    for points, reason, keywords in SCORE_SIGNALS:
        if any(k in text for k in keywords):
            score += points
            reasons.append(f"{reason} {points:+d}")
    amounts = [float(a.replace(",", "")) for a in
               re.findall(r"\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)", text)]
    if amounts:
        top = max(amounts)
        if top >= 100:
            score += 30
            reasons.append(f"金额信号 ${top:g} +30")
        elif top >= 20:
            score += 15
            reasons.append(f"金额信号 ${top:g} +15")
    stars = (candidate.get("raw") or {}).get("stars") or 0
    if stars >= 1000:
        score += 10
        reasons.append("GitHub 热度 ≥1000 stars +10")
    tier = "S" if score >= 70 else "A" if score >= 50 else "B" if score >= 30 else "C"
    return score, tier, reasons


RISK_PATTERNS = {
    "cardRequired": (["credit card required", "card required", "需绑卡",
                      "需要绑卡", "绑定信用卡"],
                     ["no credit card", "without a credit card", "免绑卡",
                      "无需绑卡", "不用绑卡"]),
    "realNameRequired": (["real-name", "identity verification", "实名认证",
                          "需实名", "需要实名"],
                         ["no real-name", "免实名", "无需实名"]),
    "autoRenew": (["auto-renew", "auto renew", "automatically renews",
                   "自动续费", "自动扣费"],
                  ["no auto-renew", "不会自动续费", "无自动续费"]),
    "regionRestriction": (["region restriction", "only available in",
                           "地区限制", "仅限", "region-locked"],
                          ["available worldwide", "全球可用", "无地区限制"]),
    "newUserOnly": (["new users only", "new user only", "仅新用户",
                     "新用户专享", "新注册用户"],
                    ["existing users", "老用户也可", "新老用户"]),
}


def extract_risks(candidate):
    text = f"{candidate['title']} {candidate['summary']}".lower()
    risks, evidence = {}, {}
    for key, (yes_patterns, no_patterns) in RISK_PATTERNS.items():
        hit_no = next((p for p in no_patterns if p in text), None)
        hit_yes = next((p for p in yes_patterns if p in text), None)
        if hit_no:
            risks[key], evidence[key] = "no", hit_no
        elif hit_yes:
            risks[key], evidence[key] = "yes", hit_yes
        else:
            risks[key] = "unknown"  # 待确认, never assumed to be "no"
    return risks, evidence


def enrich(candidate):
    candidate["category"] = classify_category(candidate)
    score, tier, reasons = score_candidate(candidate)
    candidate["score"], candidate["tier"] = score, tier
    candidate["score_reasons"] = reasons
    risks, evidence = extract_risks(candidate)
    candidate["risks"], candidate["risk_evidence"] = risks, evidence
    candidate["dedupe_key"] = normalize_url(candidate["url"])
    return candidate


# --------------------------------------------------------------------------
# Lightweight verification
# --------------------------------------------------------------------------

FREE_KEYWORDS = ["free", "免费", "0元", "限免", "giveaway"]


def _domain_matches(host, official_domains):
    host = (host or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return any(host == d or host.endswith("." + d) for d in official_domains)


def verify_candidate(candidate, fetcher=None, timeout=15):
    """Check status/domain/keywords. Only official sources can pass.

    Verification failure never deletes a candidate; it only downgrades it
    to verified=false with a stated reason.
    """
    fetcher = fetcher or (lambda url: fetch_url(url, timeout=timeout))
    result = {"status": None, "final_url": None, "final_domain": None,
              "keyword_found": False, "reason": ""}
    if not candidate.get("official"):
        # Third-party candidates can never pass; don't fetch arbitrary
        # URLs just to confirm that (slow and pointless).
        result["final_url"] = candidate["url"]
        result["final_domain"] = urllib.parse.urlparse(candidate["url"]).hostname
        result["reason"] = "第三方来源，默认未核实，需人工打开官方页确认"
        candidate["verified"] = False
        candidate["verification"] = result
        return candidate
    try:
        response = fetcher(candidate["url"])
    except Exception as exc:
        result["reason"] = f"核实请求失败（{type(exc).__name__}: {exc}）"
        candidate["verified"] = False
        candidate["verification"] = result
        return candidate
    result["status"] = response["status"]
    result["final_url"] = response["final_url"]
    result["final_domain"] = urllib.parse.urlparse(response["final_url"]).hostname
    haystack = (response["text"][:200000] + " " + candidate["title"]).lower()
    result["keyword_found"] = any(k in haystack for k in FREE_KEYWORDS)
    if not candidate.get("official"):
        result["reason"] = "第三方来源，默认未核实，需人工打开官方页确认"
        candidate["verified"] = False
    elif response["status"] >= 400:
        result["reason"] = f"官方链接返回 HTTP {response['status']}"
        candidate["verified"] = False
    elif candidate.get("official_domains") and not _domain_matches(
            result["final_domain"], candidate["official_domains"]):
        result["reason"] = f"最终域名 {result['final_domain']} 不是官方域名"
        candidate["verified"] = False
    elif not result["keyword_found"]:
        result["reason"] = "页面未找到 free/免费等关键词"
        candidate["verified"] = False
    else:
        result["reason"] = "官方源 + 官方域名 + 页面含免费关键词"
        candidate["verified"] = True
    candidate["verification"] = result
    return candidate


def offline_verify(candidate):
    """Simulated verification for --offline-fixture runs (no network)."""
    if candidate.get("official"):
        candidate["verified"] = True
        candidate["verification"] = {
            "status": 200, "final_url": candidate["url"],
            "final_domain": urllib.parse.urlparse(candidate["url"]).hostname,
            "keyword_found": True,
            "reason": "离线 fixture 模拟核实（官方源）"}
    else:
        candidate["verified"] = False
        candidate["verification"] = {
            "status": None, "final_url": candidate["url"],
            "final_domain": urllib.parse.urlparse(candidate["url"]).hostname,
            "keyword_found": False,
            "reason": "第三方来源，默认未核实（离线模式未联网）"}
    return candidate


# --------------------------------------------------------------------------
# Applying candidates to data/deals.json
# --------------------------------------------------------------------------

def _slugify(text, fallback_url):
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    digest = hashlib.sha1(normalize_url(fallback_url).encode()).hexdigest()[:8]
    return f"{slug[:48].strip('-') or 'deal'}-{digest}"


def candidate_to_deal(candidate, today):
    expires = candidate.get("expires_at")
    return {
        "id": _slugify(candidate["product"], candidate["url"]),
        "product": candidate["product"],
        "benefit": candidate.get("benefit") or candidate["title"],
        "originalPrice": candidate.get("original_price") or "以官方页面为准",
        "category": candidate["category"],
        "tier": candidate["tier"],
        "claimUrl": candidate["url"],
        "sourceUrl": candidate["url"],
        "verificationStatus": "verified" if candidate.get("verified") else "unverified",
        "discoveredAt": today.isoformat(),
        "expiresAt": expires,
        "permanent": bool(candidate.get("permanent")),
        "conditions": (candidate.get("summary")
                       or "由流水线自动收录，领取前请在官方页面确认条件。"),
        "risks": candidate["risks"],
    }


def _parse_expiry(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def apply_candidates(deals_path, candidates, now=None, min_score=None):
    """Merge eligible candidates into deals.json; archive expired entries.

    Eligible = verified, or score >= min_score when min_score is given.
    Returns {merged, archived, skipped} lists. Raises ValueError without
    writing anything if the merged data fails validation.
    """
    now = now or datetime.now(timezone.utc)
    path = Path(deals_path)
    wrapper = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(wrapper, list):
        wrapper = {"version": 1, "deals": wrapper}
    deals = wrapper.get("deals", [])

    kept, archived = [], []
    for deal in deals:
        expiry = _parse_expiry(deal.get("expiresAt"))
        if expiry and expiry < now and not deal.get("permanent"):
            archived.append(deal)
        else:
            kept.append(deal)

    merged, skipped = [], []
    for cand in candidates:
        eligible = cand.get("verified") or (
            min_score is not None and cand.get("score", 0) >= min_score)
        expiry = _parse_expiry(cand.get("expires_at"))
        if not eligible:
            skipped.append({**cand, "skip_reason": "未核实且未达到分数阈值"})
        elif expiry and expiry < now:
            skipped.append({**cand, "skip_reason": "候选已过期"})
        else:
            deal = candidate_to_deal(cand, now.date())
            kept.append(deal)
            merged.append(deal)

    errors = validate_deals(kept)
    if errors:
        raise ValueError("merged data failed validation: " + "; ".join(errors))
    wrapper["deals"] = kept
    wrapper["updatedAt"] = now.date().isoformat()
    path.write_text(json.dumps(wrapper, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return {"merged": merged, "archived": archived, "skipped": skipped}


# --------------------------------------------------------------------------
# Reporting + CLI
# --------------------------------------------------------------------------

RISK_LABEL = {"cardRequired": "绑卡", "realNameRequired": "实名",
              "autoRenew": "自动续费", "regionRestriction": "地区限制",
              "newUserOnly": "仅新用户"}


def _risk_text(candidate):
    parts = []
    for key, label in RISK_LABEL.items():
        value = candidate.get("risks", {}).get(key, "unknown")
        parts.append(f"{label}:{'是' if value == 'yes' else '否' if value == 'no' else '待确认'}")
    return "、".join(parts)


def build_candidates_report(candidates, source_results, dropped, now=None,
                            apply_result=None):
    now = now or datetime.now(timezone.utc)
    ordered = sorted(candidates,
                     key=lambda c: (TIER_ORDER.index(c["tier"]), -c["score"]))
    counts = Counter(c["tier"] for c in candidates)
    verified = sum(1 for c in candidates if c.get("verified"))
    lines = [f"# 🐑 羊毛情报局候选报告 · {now.date().isoformat()}", "",
             f"候选 {len(candidates)} 条（"
             + "、".join(f"{t}级 {counts.get(t, 0)}" for t in TIER_ORDER)
             + f"），核实通过 {verified} 条，去重丢弃 {len(dropped)} 条。", "",
             "## 信息源结果", "",
             "| 来源 | 状态 | 候选 | 错误 |", "| --- | --- | --- | --- |"]
    for result in source_results:
        errors = "; ".join(result.get("errors") or []) or "—"
        lines.append(f"| {result['source']} | {result['status']} | "
                     f"{result['candidates']} | {errors} |")
    lines += ["", "## 候选（按等级/分数排序）", ""]
    for cand in ordered:
        mark = "✅ 已核实" if cand.get("verified") else "⚠️ 未核实"
        lines.append(f"### [{cand['tier']}级 · {cand['score']}分] {cand['title']}")
        lines.append(f"- 链接：{cand['url']}")
        lines.append(f"- 来源：{cand['source']}（{'官方' if cand['official'] else '第三方'}）"
                     f" · 分类：{cand['category']} · {mark}："
                     f"{cand.get('verification', {}).get('reason', '')}")
        lines.append(f"- 分级依据：{'；'.join(cand.get('score_reasons') or ['无强信号'])}")
        lines.append(f"- 风险标签：{_risk_text(cand)}")
        if cand.get("expires_at"):
            lines.append(f"- 截止：{cand['expires_at']}")
        if cand.get("summary"):
            lines.append(f"- 摘要：{cand['summary']}")
        lines.append("")
    if dropped:
        lines += ["## 去重丢弃", ""]
        lines += [f"- {d['title']}（{d['drop_reason']}）" for d in dropped]
        lines.append("")
    if apply_result is not None:
        lines += ["## 合并结果（--apply）", "",
                  f"- 新增合并 {len(apply_result['merged'])} 条",
                  f"- 过期归档 {len(apply_result['archived'])} 条："
                  + ("、".join(d.get("product", "?") for d in apply_result["archived"]) or "无"),
                  f"- 跳过 {len(apply_result['skipped'])} 条", ""]
    lines.append("> 只抓取公开信息，不登录、不提交表单、不领取；"
                 "分级与风险标签为关键词初评，收录前需人工复核官方页。")
    return "\n".join(lines) + "\n"


def run_pipeline(config_path, deals_path, source_filter=None, timeout=15,
                 offline_fixture=None, verify=True, now=None):
    now = now or datetime.now(timezone.utc)
    sources = load_sources(config_path)
    if source_filter:
        sources = [s for s in sources
                   if source_filter in (s.get("name") or "")
                   or source_filter == s.get("type")]
    candidates, source_results = collect_candidates(
        sources, timeout=timeout, offline_fixture=offline_fixture)
    existing = load_deals(deals_path) if Path(deals_path).exists() else []
    candidates, dropped = dedupe_candidates(candidates, existing)
    relevant = []
    for cand in candidates:
        enrich(cand)
        # Keyword searches are noisy: drop candidates with no deal signal
        # at all (official-source candidates are always kept).
        if cand["official"] or cand["score"] > 10:
            relevant.append(cand)
        else:
            dropped.append({**cand, "drop_reason": "无福利信号（低相关）"})
    candidates = relevant
    for cand in candidates:
        if offline_fixture:
            offline_verify(cand)
        elif verify:
            verify_candidate(cand, timeout=timeout)
        else:
            cand["verified"] = False
            cand["verification"] = {"status": None, "final_url": cand["url"],
                                    "final_domain": None, "keyword_found": False,
                                    "reason": "已跳过核实（--no-verify）"}
    return candidates, source_results, dropped


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fetch, grade and verify free-deal candidates from "
                    "public sources. Dry-run by default; --apply merges "
                    "verified candidates into data/deals.json.")
    parser.add_argument("--config", default=str(ROOT / "config" / "sources.json"),
                        help="sources config (default: config/sources.json)")
    parser.add_argument("--deals", default=str(ROOT / "data" / "deals.json"),
                        help="existing deals file for dedupe/merge")
    parser.add_argument("--source", help="only run sources whose name contains "
                                         "this text (or matching type)")
    parser.add_argument("--out-dir", default=".",
                        help="where to write candidates.json/.md (default: .)")
    parser.add_argument("--timeout", type=int, default=15,
                        help="per-request timeout in seconds (default: 15)")
    parser.add_argument("--no-verify", action="store_true",
                        help="skip lightweight URL verification")
    parser.add_argument("--offline-fixture", nargs="?", const=str(ROOT / "tests" / "fixtures"),
                        metavar="DIR",
                        help="run offline against fixture payloads "
                             "(default dir: tests/fixtures)")
    parser.add_argument("--apply", action="store_true",
                        help="merge verified candidates into the deals file "
                             "and archive expired entries")
    parser.add_argument("--min-score", type=int, default=None,
                        help="with --apply, also merge unverified candidates "
                             "scoring at least this (default: verified only)")
    parser.add_argument("--now", help="reference time in ISO 8601 (for testing)")
    args = parser.parse_args(argv)

    now = None
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)

    candidates, source_results, dropped = run_pipeline(
        args.config, args.deals, source_filter=args.source,
        timeout=args.timeout, offline_fixture=args.offline_fixture,
        verify=not args.no_verify, now=now)

    apply_result = None
    if args.apply:
        try:
            apply_result = apply_candidates(args.deals, candidates, now=now,
                                            min_score=args.min_score)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"generated_at": now.isoformat(), "dry_run": not args.apply,
               "sources": source_results, "candidates": candidates,
               "dropped": dropped}
    (out_dir / "candidates.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "candidates.md").write_text(
        build_candidates_report(candidates, source_results, dropped, now=now,
                                apply_result=apply_result), encoding="utf-8")

    verified = sum(1 for c in candidates if c.get("verified"))
    for result in source_results:
        print(f"source {result['source']}: {result['status']}, "
              f"{result['candidates']} candidate(s)"
              + (f", errors: {'; '.join(result['errors'])}" if result["errors"] else ""))
    print(f"{len(candidates)} candidate(s) after dedupe "
          f"({len(dropped)} dropped), {verified} verified. "
          f"Wrote {out_dir / 'candidates.json'} and {out_dir / 'candidates.md'}"
          + (" (dry-run, deals.json untouched)" if not args.apply else
             f"; merged {len(apply_result['merged'])}, "
             f"archived {len(apply_result['archived'])}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
