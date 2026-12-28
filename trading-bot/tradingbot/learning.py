"""Learns from past setups which conditions tended to win. A small logistic regression, fitted on older trades and
judged on newer ones. It is only used if it beats plain guessing on trades it has never seen."""
import json
import os
from dataclasses import dataclass
from math import exp, log
from pathlib import Path

from .strategy import WARMUP, Indicators, candidates, position_from

MIN_TRAIN, MIN_TEST = 100, 40


@dataclass
class Model:
    mean: list
    std: list
    weights: list
    bias: float
    base: float  # normal win rate

    def probability(self, x):
        z = self.bias + sum(w * (v - m) / s for w, v, m, s in zip(self.weights, x, self.mean, self.std))
        return 1 / (1 + exp(-max(-30, min(30, z))))

    def adjust(self, confidence, x):
        """Scales the rule score by how this setup compares with the normal win rate, within limits."""
        return min(100.0, confidence * max(0.7, min(1.3, self.probability(x) / self.base)))


def fit(xs, ys, l2=0.05, rounds=500, rate=0.3):
    n, k = len(xs), len(xs[0])
    mean = [sum(x[j] for x in xs) / n for j in range(k)]
    std = [(sum((x[j] - mean[j]) ** 2 for x in xs) / n) ** 0.5 or 1.0 for j in range(k)]
    zs = [[(x[j] - mean[j]) / std[j] for j in range(k)] for x in xs]
    base = min(0.95, max(0.05, sum(ys) / n))
    weights, bias = [0.0] * k, log(base / (1 - base))
    for _ in range(rounds):
        grad, gb = [0.0] * k, 0.0
        for z, y in zip(zs, ys):
            e = 1 / (1 + exp(-max(-30, min(30, bias + sum(w * v for w, v in zip(weights, z)))))) - y
            gb += e
            for j in range(k):
                grad[j] += e * z[j]
        bias -= rate * gb / n
        weights = [w - rate * (g / n + l2 * w) for w, g in zip(weights, grad)]
    return Model(mean, std, weights, bias, base)


def samples(symbol, bars, market, strategy):
    """Plays out every setup in the history. Returns (entry time, exit time, features, won after costs)."""
    ind, out = Indicators(bars), []
    for i in range(WARMUP - 1, len(bars) - 1):
        for sig in candidates(ind, i, symbol, strategy, market.cost, market.allow_short):
            start = bars[i + 1]
            pos = position_from(sig, 1, start.open, 0, 0, start.time, strategy)
            for j in range(i + 1, len(bars)):
                hit = pos.exit_on_bar(bars[j])
                if hit:
                    net = pos.pnl(hit[1]) - market.cost * (pos.entry + hit[1])
                    out.append((start.time, bars[j].time, sig.features, int(net > 0)))
                    break
                pos.stop = pos.trailed_stop(bars[j].close, ind.atr[j], strategy)
    return out


def _loss(probabilities, ys):
    return -sum(log(p if y else 1 - p) for p, y in zip(probabilities, ys)) / len(ys)


def train(data):
    """Returns (Model or None, report)."""
    data = sorted(data, key=lambda s: s[0])
    report = {"samples": len(data), "adopted": False}
    if len(data) < 2:
        return None, {**report, "note": "Not enough past setups to learn from yet."}
    split = data[int(len(data) * 0.7)][0]
    # Older trades still open at the split are dropped, so the model never sees results from the test period.
    old, new = [s for s in data if s[1] < split], [s for s in data if s[0] >= split]
    if len(old) < MIN_TRAIN or len(new) < MIN_TEST:
        return None, {**report, "note": "Not enough past setups to learn from yet."}
    model = fit([s[2] for s in old], [s[3] for s in old])
    ys = [s[3] for s in new]
    guess, learned = _loss([model.base] * len(ys), ys), _loss([model.probability(s[2]) for s in new], ys)
    report.update(tested_on=len(new), guess_error=round(guess, 4), model_error=round(learned, 4), win_rate=round(sum(ys) / len(ys), 3))
    if learned >= guess:
        return None, {**report, "note": "The learned model did no better than guessing on newer trades, so it is switched off."}
    # It earned its place; refit on everything so it knows recent history too.
    return fit([s[2] for s in data], [s[3] for s in data]), {
        **report, "adopted": True, "note": "The learned model beat guessing on newer trades, so it adjusts confidence."}


def save(path, model, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"model": model.__dict__ if model else None, "report": report}))
    os.replace(tmp, path)


def load(path):
    try:
        d = json.loads(Path(path).read_text())
        return (Model(**d["model"]) if d["model"] else None), d["report"]
    except FileNotFoundError:
        return None, {"adopted": False, "samples": 0, "note": "Not trained yet."}
