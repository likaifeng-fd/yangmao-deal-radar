import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "tools"))

import pipeline  # noqa: E402
from validate import load_deals, validate_deals  # noqa: E402

EPIC_SOURCE = {"name": "epic-free-games", "type": "epic", "official": True,
               "category": "games", "official_domains": ["epicgames.com"]}
HN_SOURCE = {"name": "hacker-news", "type": "hackernews", "official": False,
             "category": "other", "official_domains": []}
GH_SOURCE = {"name": "github-search", "type": "github", "official": False,
             "category": "other", "official_domains": []}
RSS_SOURCE = {"name": "hn-rss", "type": "rss", "official": False,
              "category": "other", "official_domains": []}
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def fixture_candidates():
    out = []
    out += pipeline.parse_payload(EPIC_SOURCE, (FIXTURES / "epic.json").read_text())
    out += pipeline.parse_payload(HN_SOURCE, (FIXTURES / "hackernews.json").read_text())
    out += pipeline.parse_payload(GH_SOURCE, (FIXTURES / "github.json").read_text())
    out += pipeline.parse_payload(RSS_SOURCE, (FIXTURES / "rss.xml").read_text())
    return out


class ParserTests(unittest.TestCase):
    def test_epic_only_current_free_games(self):
        cands = pipeline.parse_payload(
            EPIC_SOURCE, (FIXTURES / "epic.json").read_text())
        self.assertEqual(len(cands), 1)  # paid game filtered out
        cand = cands[0]
        self.assertTrue(cand["official"])
        self.assertEqual(cand["category"], "games")
        self.assertIn("store.epicgames.com", cand["url"])
        self.assertEqual(cand["expires_at"], "2026-12-31T16:00:00.000Z")
        self.assertEqual(cand["original_price"], "¥59.99")

    def test_hackernews_and_github_and_rss(self):
        hn = pipeline.parse_payload(HN_SOURCE, (FIXTURES / "hackernews.json").read_text())
        self.assertEqual(len(hn), 2)
        self.assertFalse(hn[0]["official"])
        gh = pipeline.parse_payload(GH_SOURCE, (FIXTURES / "github.json").read_text())
        self.assertEqual(gh[0]["product"], "acme/free-tier-list")
        self.assertEqual(gh[0]["raw"]["stars"], 1234)
        rss = pipeline.parse_payload(RSS_SOURCE, (FIXTURES / "rss.xml").read_text())
        self.assertEqual(len(rss), 2)
        self.assertIn("giveaway", rss[0]["url"])


class NormalizeDedupeTests(unittest.TestCase):
    def test_normalize_url_strips_tracking(self):
        url = "HTTPS://WWW.Example.com/oss/?utm_source=hn&b=2&a=1#frag"
        self.assertEqual(pipeline.normalize_url(url),
                         "https://example.com/oss?a=1&b=2")

    def test_dedupe_internal_and_existing(self):
        cands = fixture_candidates()
        kept, dropped = pipeline.dedupe_candidates(cands, [])
        # HN Acme (utm) vs RSS Acme (clean) collapse to one.
        self.assertEqual(len(dropped), 1)
        self.assertEqual(len(kept), len(cands) - 1)
        existing = [{"product": "Other", "claimUrl": "https://api.example.org/pricing",
                     "sourceUrl": "https://api.example.org/pricing"}]
        kept2, dropped2 = pipeline.dedupe_candidates(fixture_candidates(), existing)
        self.assertTrue(any("already in" in d["drop_reason"] for d in dropped2))
        self.assertEqual(len(kept2), len(kept) - 1)


class GradeRiskTests(unittest.TestCase):
    def test_big_credits_grade_high(self):
        cand = pipeline.enrich(fixture_candidates()[1])  # $200 free credits
        self.assertIn(cand["tier"], ("S", "A"))
        self.assertTrue(cand["score_reasons"])

    def test_risk_clues_and_unknown(self):
        hn = pipeline.parse_payload(HN_SOURCE, (FIXTURES / "hackernews.json").read_text())
        first = pipeline.enrich(hn[0])   # "No credit card required"
        self.assertEqual(first["risks"]["cardRequired"], "no")
        self.assertEqual(first["risks"]["realNameRequired"], "unknown")
        second = pipeline.enrich(hn[1])  # card + auto-renew + new users
        self.assertEqual(second["risks"]["cardRequired"], "yes")
        self.assertEqual(second["risks"]["autoRenew"], "yes")
        self.assertEqual(second["risks"]["newUserOnly"], "yes")

    def test_category_classification(self):
        gh = pipeline.parse_payload(GH_SOURCE, (FIXTURES / "github.json").read_text())
        self.assertEqual(pipeline.enrich(gh[1])["category"], "servers")


class VerifyTests(unittest.TestCase):
    def _official_candidate(self):
        return pipeline.enrich(pipeline.parse_payload(
            EPIC_SOURCE, (FIXTURES / "epic.json").read_text())[0])

    def test_official_passes(self):
        cand = pipeline.verify_candidate(
            self._official_candidate(),
            fetcher=lambda url: {"status": 200, "final_url": url,
                                 "text": "Free game this week"})
        self.assertTrue(cand["verified"])

    def test_official_wrong_domain_fails_but_kept(self):
        cand = pipeline.verify_candidate(
            self._official_candidate(),
            fetcher=lambda url: {"status": 200,
                                 "final_url": "https://epicgames-free.example.com/",
                                 "text": "free"})
        self.assertFalse(cand["verified"])
        self.assertIn("不是官方域名", cand["verification"]["reason"])

    def test_third_party_never_verified(self):
        cand = pipeline.enrich(fixture_candidates()[1])
        cand = pipeline.verify_candidate(
            cand, fetcher=lambda url: {"status": 200, "final_url": url,
                                       "text": "free credits"})
        self.assertFalse(cand["verified"])
        self.assertIn("第三方", cand["verification"]["reason"])

    def test_network_failure_downgrades_not_crashes(self):
        def boom(url):
            raise OSError("no network")
        cand = pipeline.verify_candidate(self._official_candidate(), fetcher=boom)
        self.assertFalse(cand["verified"])


class ApplyTests(unittest.TestCase):
    def _deals_file(self, tmp):
        path = Path(tmp) / "deals.json"
        path.write_text(json.dumps({"version": 1, "deals": [{
            "id": "old-deal", "product": "Old", "benefit": "Gone",
            "originalPrice": "$1", "category": "other", "tier": "C",
            "claimUrl": "https://example.com/old",
            "sourceUrl": "https://example.com/old",
            "verificationStatus": "unverified", "discoveredAt": "2026-12-01",
            "expiresAt": "2026-12-10T00:00:00+00:00", "permanent": False,
            "conditions": "", "risks": {k: "unknown" for k in
                                        ["cardRequired", "realNameRequired",
                                         "autoRenew", "regionRestriction",
                                         "newUserOnly"]}}]}), encoding="utf-8")
        return path

    def test_apply_merges_verified_and_archives_expired(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._deals_file(tmp)
            cand = pipeline.enrich(pipeline.parse_payload(
                EPIC_SOURCE, (FIXTURES / "epic.json").read_text())[0])
            pipeline.offline_verify(cand)
            unverified = pipeline.enrich(fixture_candidates()[1])
            pipeline.offline_verify(unverified)
            result = pipeline.apply_candidates(
                path, [cand, unverified], now=NOW)
            self.assertEqual(len(result["merged"]), 1)
            self.assertEqual(len(result["archived"]), 1)
            self.assertEqual(len(result["skipped"]), 1)
            deals = load_deals(path)
            self.assertEqual(len(deals), 1)
            self.assertEqual(deals[0]["verificationStatus"], "verified")
            self.assertEqual(validate_deals(deals), [])

    def test_apply_min_score_includes_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._deals_file(tmp)
            cand = pipeline.enrich(fixture_candidates()[1])
            pipeline.offline_verify(cand)
            result = pipeline.apply_candidates(
                path, [cand], now=NOW, min_score=cand["score"])
            self.assertEqual(len(result["merged"]), 1)
            self.assertEqual(load_deals(path)[0]["verificationStatus"],
                             "unverified")


class OfflineRunTests(unittest.TestCase):
    def test_offline_fixture_end_to_end_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            deals = Path(tmp) / "deals.json"
            deals.write_text('{"version": 1, "deals": []}', encoding="utf-8")
            rc = pipeline.main([
                "--offline-fixture", str(FIXTURES),
                "--deals", str(deals), "--out-dir", tmp,
                "--now", "2026-12-24T12:00:00+00:00"])
            self.assertEqual(rc, 0)
            payload = json.loads((Path(tmp) / "candidates.json").read_text())
            self.assertTrue(payload["dry_run"])
            self.assertGreater(len(payload["candidates"]), 0)
            self.assertTrue(any(c["verified"] for c in payload["candidates"]))
            report = (Path(tmp) / "candidates.md").read_text()
            self.assertIn("候选报告", report)
            # Dry-run must not touch the deals file.
            self.assertEqual(load_deals(deals), [])


if __name__ == "__main__":
    unittest.main()
