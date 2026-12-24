#!/usr/bin/env python3
"""Metagraph Doctor — a zero-dependency preflight checker for Bittensor subnets.

Reads a metagraph export (JSON) and answers, in plain language:
"Is this subnet healthy enough to join, mine on, validate on, or build on?"

No wallet, no TAO, no chain writes. Input can come from:
  btcli subnets metagraph --netuid <N> --network finney --json-output > sn.json
or from the bundled synthetic example.

Built for the 2026 Bittensor Global Hackathon (HackQuest),
Track 2: Developer Tools & Infrastructure. AI-assisted development is
disclosed in the README, per hackathon rules.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Flexible field aliases: btcli / SDK exports differ across versions.
ALIASES = {
    "uid": ("uid", "UID"),
    "hotkey": ("hotkey", "Hotkey"),
    "coldkey": ("coldkey", "Coldkey"),
    "stake": ("total_stake", "stake", "S", "Stake"),
    "incentive": ("incentive", "I", "Incentive"),
    "dividends": ("dividends", "D", "Dividends"),
    "emission": ("emission", "emissions", "E", "Emission", "Emissions"),
    "trust": ("trust", "T", "Trust"),
    "consensus": ("consensus", "C", "Consensus"),
    "rank": ("rank", "R", "Rank"),
    "validator_permit": ("validator_permit", "validatorPermit", "ValidatorPermit"),
    "active": ("active", "Active"),
    "last_update": ("last_update", "lastUpdate", "LastUpdate"),
    "axon": ("axon", "Axon"),
}


def _pick(row: dict, key: str, default=None):
    for name in ALIASES[key]:
        if name in row and row[name] is not None:
            return row[name]
    return default


def _num(value, default=0.0) -> float:
    try:
        if isinstance(value, dict):  # Balance-like {"tao": x} / {"rao": x}
            if "tao" in value:
                return float(value["tao"])
            if "rao" in value:
                return float(value["rao"]) / 1e9
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _has_axon(row: dict) -> bool:
    axon = _pick(row, "axon")
    if isinstance(axon, dict):
        ip = str(axon.get("ip", "0.0.0.0"))
        port = _num(axon.get("port", 0))
        return ip not in ("", "0.0.0.0") and port > 0
    if isinstance(axon, str):
        return bool(axon.strip()) and not axon.startswith("0.0.0.0")
    return False


def load_neurons(data) -> tuple[list[dict], dict]:
    """Normalise the many shapes a metagraph export can take."""
    meta: dict = {}
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        meta = {k: data[k] for k in ("netuid", "name", "tempo", "block",
                                      "current_block", "network") if k in data}
        for key in ("neurons", "metagraph", "uids", "data", "rows"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break
        if rows is None and "hotkeys" in data:  # columnar SDK-style export
            n = len(data["hotkeys"])
            rows = [{k: v[i] for k, v in data.items()
                     if isinstance(v, list) and len(v) == n} for i in range(n)]
    if rows is None:
        raise ValueError("Unrecognised metagraph JSON shape: expected a list of "
                         "neurons, or an object with a 'neurons' list.")
    neurons = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        neurons.append({
            "uid": int(_num(_pick(row, "uid", i), i)),
            "hotkey": str(_pick(row, "hotkey", "") or ""),
            "coldkey": str(_pick(row, "coldkey", "") or ""),
            "stake": _num(_pick(row, "stake")),
            "incentive": _num(_pick(row, "incentive")),
            "dividends": _num(_pick(row, "dividends")),
            "emission": _num(_pick(row, "emission")),
            "trust": _num(_pick(row, "trust")),
            "consensus": _num(_pick(row, "consensus")),
            "rank": _num(_pick(row, "rank")),
            "validator_permit": bool(_pick(row, "validator_permit", False)),
            "active": bool(_pick(row, "active", True)),
            "last_update": _pick(row, "last_update"),
            "has_axon": _has_axon(row),
        })
    if not neurons:
        raise ValueError("No neurons found in input.")
    return neurons, meta


def hhi(values: list[float]) -> float:
    """Herfindahl-Hirschman concentration index, 0..1 (1 = one holder)."""
    total = sum(values)
    if total <= 0:
        return 0.0
    return sum((v / total) ** 2 for v in values)


def gini(values: list[float]) -> float:
    xs = sorted(v for v in values if v >= 0)
    n = len(xs)
    if n == 0 or sum(xs) == 0:
        return 0.0
    weighted = sum((i + 1) * x for i, x in enumerate(xs))
    return (2 * weighted) / (n * sum(xs)) - (n + 1) / n


def top_share(values: list[float], k: int) -> float:
    total = sum(values)
    if total <= 0:
        return 0.0
    return sum(sorted(values, reverse=True)[:k]) / total


@dataclass
class Finding:
    severity: str  # ok | warn | bad
    en: str
    id: str


@dataclass
class Report:
    meta: dict
    metrics: dict
    score: int
    grade: str
    findings: list[Finding] = field(default_factory=list)


def diagnose(neurons: list[dict], meta: dict) -> Report:
    n = len(neurons)
    validators = [x for x in neurons if x["validator_permit"]]
    miners = [x for x in neurons if not x["validator_permit"]]
    active = [x for x in neurons if x["active"]]
    with_axon = [x for x in miners if x["has_axon"]]
    stakes = [x["stake"] for x in neurons]
    incentives = [x["incentive"] for x in miners] or [0.0]
    coldkeys = {x["coldkey"] for x in neurons if x["coldkey"]}
    zero_incentive = [x for x in miners if x["incentive"] <= 0]
    tempo = _num(meta.get("tempo"), 0) or None
    block = _num(meta.get("current_block", meta.get("block")), 0) or None
    stale = []
    if tempo and block:
        stale = [x for x in validators
                 if x["last_update"] is not None
                 and block - _num(x["last_update"]) > tempo]

    metrics = {
        "neurons": n,
        "validators": len(validators),
        "miners": len(miners),
        "unique_coldkeys": len(coldkeys),
        "active_ratio": round(len(active) / n, 4),
        "miner_axon_ratio": round(len(with_axon) / len(miners), 4) if miners else 0,
        "stake_hhi": round(hhi(stakes), 4),
        "stake_top5_share": round(top_share(stakes, 5), 4),
        "incentive_hhi": round(hhi(incentives), 4),
        "incentive_gini": round(gini(incentives), 4),
        "incentive_top1_share": round(top_share(incentives, 1), 4),
        "zero_incentive_miners": len(zero_incentive),
        "mean_trust": round(sum(x["trust"] for x in neurons) / n, 4),
        "mean_consensus": round(sum(x["consensus"] for x in neurons) / n, 4),
        "stale_validators": len(stale),
        "total_emission": round(sum(x["emission"] for x in neurons), 6),
    }

    findings: list[Finding] = []
    score = 100

    def add(sev, en, idn, penalty):
        nonlocal score
        findings.append(Finding(sev, en, idn))
        score -= penalty

    if len(validators) < 3:
        add("bad", f"Only {len(validators)} validator(s) — consensus rests on very few keys.",
            f"Hanya {len(validators)} validator — konsensus bergantung pada sangat sedikit kunci.", 25)
    elif len(validators) < 8:
        add("warn", f"{len(validators)} validators — workable, but a thin validator set.",
            f"{len(validators)} validator — bisa jalan, tapi set validatornya tipis.", 10)
    else:
        add("ok", f"{len(validators)} validators — a healthy validator set.",
            f"{len(validators)} validator — set validator sehat.", 0)

    if metrics["stake_top5_share"] > 0.8:
        add("bad", f"Top 5 neurons hold {metrics['stake_top5_share']:.0%} of stake — highly concentrated.",
            f"5 neuron teratas memegang {metrics['stake_top5_share']:.0%} stake — sangat terkonsentrasi.", 20)
    elif metrics["stake_top5_share"] > 0.6:
        add("warn", f"Top 5 neurons hold {metrics['stake_top5_share']:.0%} of stake — concentrated.",
            f"5 neuron teratas memegang {metrics['stake_top5_share']:.0%} stake — terkonsentrasi.", 10)
    else:
        add("ok", f"Top 5 stake share is {metrics['stake_top5_share']:.0%} — reasonably spread.",
            f"Porsi stake 5 teratas {metrics['stake_top5_share']:.0%} — cukup menyebar.", 0)

    if metrics["incentive_top1_share"] > 0.5:
        add("bad", f"One miner takes {metrics['incentive_top1_share']:.0%} of incentive — winner-take-all.",
            f"Satu miner mengambil {metrics['incentive_top1_share']:.0%} insentif — pemenang mengambil semua.", 20)
    elif metrics["incentive_gini"] > 0.8:
        add("warn", f"Incentive Gini is {metrics['incentive_gini']:.2f} — rewards are very unequal.",
            f"Gini insentif {metrics['incentive_gini']:.2f} — reward sangat timpang.", 10)
    else:
        add("ok", f"Incentive Gini is {metrics['incentive_gini']:.2f} — rewards are spread across miners.",
            f"Gini insentif {metrics['incentive_gini']:.2f} — reward menyebar ke miner.", 0)

    if miners and len(zero_incentive) / len(miners) > 0.5:
        add("warn", f"{len(zero_incentive)}/{len(miners)} miners earn zero incentive — most slots pay nothing.",
            f"{len(zero_incentive)}/{len(miners)} miner insentifnya nol — kebanyakan slot tidak membayar.", 10)

    if metrics["active_ratio"] < 0.5:
        add("bad", f"Only {metrics['active_ratio']:.0%} of neurons are active.",
            f"Hanya {metrics['active_ratio']:.0%} neuron yang aktif.", 15)
    elif metrics["active_ratio"] < 0.8:
        add("warn", f"{metrics['active_ratio']:.0%} of neurons are active — some dead slots.",
            f"{metrics['active_ratio']:.0%} neuron aktif — ada slot mati.", 5)

    if miners and metrics["miner_axon_ratio"] < 0.5:
        add("warn", f"Only {metrics['miner_axon_ratio']:.0%} of miners expose an axon — many are unreachable.",
            f"Hanya {metrics['miner_axon_ratio']:.0%} miner membuka axon — banyak yang tidak terjangkau.", 10)

    if stale:
        add("warn", f"{len(stale)} validator(s) have not updated weights within one tempo.",
            f"{len(stale)} validator belum update weights dalam satu tempo.", 10)

    if coldkeys and len(coldkeys) < max(3, n // 4):
        add("warn", f"Only {len(coldkeys)} unique coldkeys for {n} neurons — possible operator concentration.",
            f"Hanya {len(coldkeys)} coldkey unik untuk {n} neuron — kemungkinan konsentrasi operator.", 10)

    score = max(0, min(100, score))
    grade = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D"
    return Report(meta=meta, metrics=metrics, score=score, grade=grade,
                  findings=findings)


LABELS = {
    "en": {"title": "Metagraph Doctor — subnet preflight report",
           "score": "Health score", "metrics": "Metrics", "findings": "Findings",
           "note": "Point-in-time check from one metagraph export. Not financial advice; "
                   "verify live state before registering or staking."},
    "id": {"title": "Metagraph Doctor — laporan preflight subnet",
           "score": "Skor kesehatan", "metrics": "Metrik", "findings": "Temuan",
           "note": "Cek sesaat dari satu export metagraph. Bukan saran finansial; "
                   "verifikasi kondisi live sebelum register atau staking."},
}
ICON = {"ok": "OK  ", "warn": "WARN", "bad": "BAD "}


def render_text(report: Report, lang: str = "en") -> str:
    L = LABELS[lang]
    name = report.meta.get("name", "unknown subnet")
    netuid = report.meta.get("netuid", "?")
    lines = [L["title"], f"Subnet: {name} (netuid {netuid})",
             f"{L['score']}: {report.score}/100  (grade {report.grade})", "",
             L["metrics"] + ":"]
    lines += [f"  {k}: {v}" for k, v in report.metrics.items()]
    lines += ["", L["findings"] + ":"]
    lines += [f"  [{ICON[f.severity]}] {getattr(f, lang)}" for f in report.findings]
    lines += ["", L["note"]]
    return "\n".join(lines)


def render_markdown(report: Report, lang: str = "en") -> str:
    L = LABELS[lang]
    name = report.meta.get("name", "unknown subnet")
    netuid = report.meta.get("netuid", "?")
    lines = [f"# {L['title']}", "",
             f"**Subnet:** {name} (netuid {netuid})  ",
             f"**{L['score']}:** {report.score}/100 (grade {report.grade})", "",
             f"## {L['metrics']}", "", "| Metric | Value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in report.metrics.items()]
    lines += ["", f"## {L['findings']}", ""]
    lines += [f"- **{ICON[f.severity].strip()}** — {getattr(f, lang)}"
              for f in report.findings]
    lines += ["", f"_{L['note']}_"]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Preflight health check for a "
                                             "Bittensor subnet metagraph export.")
    ap.add_argument("input", help="Metagraph JSON file (or - for stdin)")
    ap.add_argument("--lang", choices=("en", "id"), default="en",
                    help="Report language: en (default) or id (Bahasa Indonesia)")
    ap.add_argument("--format", choices=("text", "md", "json"), default="text")
    ap.add_argument("--min-score", type=int, default=None,
                    help="Exit 2 if the health score is below this (CI gate)")
    args = ap.parse_args(argv)

    raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text()
    try:
        neurons, meta = load_neurons(json.loads(raw))
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    report = diagnose(neurons, meta)

    if args.format == "json":
        print(json.dumps({"meta": report.meta, "score": report.score,
                          "grade": report.grade, "metrics": report.metrics,
                          "findings": [{"severity": f.severity, "en": f.en,
                                        "id": f.id} for f in report.findings]},
                         indent=2))
    elif args.format == "md":
        print(render_markdown(report, args.lang))
    else:
        print(render_text(report, args.lang))

    if args.min_score is not None and report.score < args.min_score:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
