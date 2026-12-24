# Metagraph Doctor

![Metagraph Doctor logo](logo.svg)

**A preflight health checker for Bittensor subnets.** Before you register a
miner, delegate to a validator, or build on a subnet, run one command and get
a plain-language health report: validator set size, stake concentration,
incentive fairness (HHI + Gini), dead slots, unreachable miners, stale
validators, and operator concentration — with an explainable 0–100 score.

No wallet. No TAO. No chain writes. Zero dependencies (Python 3.10+ stdlib).

Built for the **2026 Bittensor Global Hackathon** (HackQuest),
**Track 2: Developer Tools & Infrastructure** — monitoring/analytics and
developer-experience category.

## Quickstart

```bash
# 1. Try the bundled synthetic example (clearly labelled, not a real subnet)
python3 metagraph_doctor.py examples/synthetic-metagraph.json

# 2. Bahasa Indonesia report
python3 metagraph_doctor.py examples/unhealthy-metagraph.json --lang id

# 3. Markdown / JSON output, and a CI gate
python3 metagraph_doctor.py examples/synthetic-metagraph.json --format md
python3 metagraph_doctor.py examples/synthetic-metagraph.json --format json --min-score 70
```

## Checking a real subnet

Export the metagraph with the official Bittensor CLI, then diagnose it:

```bash
btcli subnets metagraph --netuid 14 --network finney --json-output > sn14.json
python3 metagraph_doctor.py sn14.json
```

Field aliases from different btcli/SDK versions (`S`/`stake`/`total_stake`,
`I`/`incentive`, columnar exports, Balance objects) are normalised
automatically.

## What it checks

| Check | Why it matters |
|---|---|
| Validator count | Consensus resting on 1–2 keys is fragile |
| Top-5 stake share + stake HHI | Concentrated stake = concentrated power |
| Incentive Gini + top-1 share | Winner-take-all subnets pay most miners nothing |
| Zero-incentive miners | How many slots currently earn zero |
| Active ratio | Dead registrations waste slots |
| Miner axon ratio | Miners without an axon cannot be queried |
| Stale validators | No weight update within one tempo |
| Unique coldkeys | Few coldkeys for many neurons hints at one operator |

Every deduction is printed as a finding, so the score is auditable — no
black box. Reports are available in English and Bahasa Indonesia, because
many new Bittensor builders are in Southeast Asia and onboarding docs are
English-only.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Roadmap (hackathon window)

- Live mode via the Bittensor Python SDK (`--netuid`, finney/test) with the
  same report engine
- Compare two snapshots (`--diff before.json after.json`) to spot drift
- HTML report for sharing with a team
- Registration-cost + burn context next to the health score

## Disclosure

- **Pre-existing code:** none. This project was started during the hackathon
  window (24 Dec 2026) specifically for Track 2.
- **AI assistance:** AI tools were used to help write and test the code, as
  allowed by the hackathon rules; design decisions and verification are the
  builder's.
- **Data:** bundled examples are synthetic and labelled as such. A report is
  a point-in-time check of one export, not financial advice.

## License

MIT — see [LICENSE](LICENSE).
