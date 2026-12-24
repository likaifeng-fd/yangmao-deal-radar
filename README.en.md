# 🐑 Yangmao Deal Radar · 羊毛情报局

A free-deal radar: AI memberships, free APIs / tokens, servers, domains,
legit software, games and other memberships — **verified against official
pages first**, graded by value, with the fine print (card required, real-name
verification, auto-renewal) spelled out.

[中文说明](README.md)

## Features

- **Six sections**: New today, Top deals, Expiring soon, Always free,
  Claimed, Favorites
- **Search & filters**: keyword search, category and tier filters, S-tier first
- **Deal cards**: product, benefit, original price, conditions, deadline with
  live countdown, official link
- **Risk labels**: card / real-name / auto-renew / region / new-user-only;
  unknown is shown as "to confirm", never assumed to be "not required"
- **Verification status**: verified deals show "Claim on official site";
  unverified ones show "View source" instead of pretending to be official
- **Local persistence**: favorites and claimed state in `localStorage`
- **Mobile friendly** card layout
- **Data tools** (Python standard library only): validation and a Markdown
  daily report generator

## Tiers

| Tier | Meaning |
| --- | --- |
| 🔴 S | High-value memberships, perpetual licenses, large compute credits, free servers |
| 🟠 A | High-value limited-time freebies, paid software, long-term free resources |
| 🟢 B | Ordinary trials, small credits, game bundles |
| ⚪ C | Low value or high claiming barriers |

## Quick start

Open `index.html` directly to see the bundled sample data.
To load the real `data/deals.json`, serve the folder locally:

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

Validate data and generate the daily report:

```bash
python3 tools/validate.py data/deals.json
python3 tools/report.py data/deals.json
python3 -m unittest discover -s tests -v
```

## Data format

See [docs/data-format.md](docs/data-format.md) and `data/schema.json`.
The bundled `data/deals.json` contains **sample data**; always check the
official page before claiming anything.

## Safety boundaries

This project only organizes information. It never pays, binds cards, submits
personal information, or registers/claims anything on your behalf. Claiming is
always done by you, on the official page. Phishing sites, look-alike domains,
fake offers and sketchy redemption codes are filtered out; claim links for
verified deals must be on official domains.

## Contributing

New deals, expired-deal reports and code improvements are welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- [x] Static site (sections, filters, favorites/claimed persistence)
- [x] Data format + JSON Schema + validator + report generator
- [ ] Automated fetching & official-page verification pipeline
- [ ] Validity checks: 24h deadline reminders, auto-archiving expired deals
- [ ] Scheduled updates and daily report delivery (GitHub Actions)
- [ ] Manual "add a deal" form

## License

[MIT](LICENSE)
