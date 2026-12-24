import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report import build_report  # noqa: E402
from validate import load_deals, validate_deals  # noqa: E402


def sample_deal(**overrides):
    deal = {
        "id": "example-deal",
        "product": "Example",
        "benefit": "Free credits",
        "originalPrice": "$10",
        "category": "api-credits",
        "tier": "A",
        "claimUrl": "https://example.com/claim",
        "sourceUrl": "https://example.com/source",
        "verificationStatus": "verified",
        "discoveredAt": "2026-12-24",
        "expiresAt": "2026-12-25T00:00:00+08:00",
        "permanent": False,
        "conditions": "None",
        "risks": {
            "cardRequired": "no",
            "realNameRequired": "unknown",
            "autoRenew": "no",
            "regionRestriction": "unknown",
            "newUserOnly": "yes",
        },
    }
    deal.update(overrides)
    return deal


class ValidateTests(unittest.TestCase):
    def test_valid_deal_passes(self):
        self.assertEqual(validate_deals([sample_deal()]), [])

    def test_bundled_sample_data_is_valid(self):
        deals = load_deals(ROOT / "data" / "deals.json")
        self.assertGreater(len(deals), 0)
        self.assertEqual(validate_deals(deals), [])

    def test_missing_field_and_bad_tier(self):
        deal = sample_deal(tier="Z")
        del deal["benefit"]
        errors = validate_deals([deal])
        self.assertTrue(any("benefit" in e for e in errors))
        self.assertTrue(any("tier" in e for e in errors))

    def test_bad_url_and_dates(self):
        deal = sample_deal(claimUrl="not-a-url", discoveredAt="24/12/2026",
                           expiresAt="2026-12-01T00:00:00+08:00")
        errors = validate_deals([deal])
        self.assertTrue(any("claimUrl" in e for e in errors))
        self.assertTrue(any("discoveredAt" in e for e in errors))

    def test_expiry_before_discovery(self):
        deal = sample_deal(expiresAt="2026-12-01T00:00:00+08:00")
        self.assertTrue(any("before discoveredAt" in e
                            for e in validate_deals([deal])))

    def test_risk_labels_must_be_complete(self):
        deal = sample_deal()
        deal["risks"] = {"cardRequired": "maybe"}
        errors = validate_deals([deal])
        self.assertTrue(any("cardRequired" in e for e in errors))
        self.assertTrue(any("realNameRequired" in e for e in errors))

    def test_duplicate_id_and_offer_detected(self):
        first = sample_deal()
        second = copy.deepcopy(first)
        errors = validate_deals([first, second])
        self.assertTrue(any("duplicate id" in e for e in errors))
        self.assertTrue(any("duplicate offer" in e for e in errors))

    def test_same_product_different_url_is_not_duplicate(self):
        first = sample_deal()
        second = sample_deal(id="example-deal-2",
                             claimUrl="https://example.com/other")
        self.assertEqual(validate_deals([first, second]), [])


class ReportTests(unittest.TestCase):
    def test_report_counts_and_sections(self):
        deals = [sample_deal(),
                 sample_deal(id="perm", product="Perm", tier="S",
                             claimUrl="https://example.com/perm",
                             expiresAt=None, permanent=True)]
        now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        report = build_report(deals, now=now)
        self.assertIn("共收录 2 条", report)
        self.assertIn("S级 1", report)
        self.assertIn("永久免费", report)
        self.assertIn("Perm", report)

    def test_report_flags_expiring_within_24h(self):
        now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        # expires 2026-12-25T00:00+08:00 == 2026-12-24T16:00Z, within 24h
        report = build_report([sample_deal()], now=now)
        soon_section = report.split("24 小时内截止")[1].split("##")[0]
        self.assertIn("Example", soon_section)

    def test_report_risk_labels(self):
        report = build_report([sample_deal()],
                              now=datetime(2026, 12, 24, tzinfo=timezone.utc))
        self.assertIn("实名待确认", report)
        self.assertIn("仅新用户", report)


if __name__ == "__main__":
    unittest.main()
