"""Synthetic paper-trading stats dashboard for zone-based signals.

Run: uv run python examples/paper_dashboard.py [--csv FILE] [--host HOST] [--port PORT]

All results are simulated from zones on historical bars. There is no broker, no order
execution and no financial advice. Analysis runs once at startup and is cached.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import numpy as np
import pandas as pd

import smc_engine as smc

STOP_R = 1.0
TARGET_R = 2.0
CONFIRM_BARS = 2
DISCLAIMER = "SYNTHETIC SIMULATION · NO LIVE TRADING · NOT FINANCIAL ADVICE"

HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SMC paper dashboard (synthetic)</title>
<style>
body{font:14px system-ui,sans-serif;margin:2rem;background:#10151c;color:#e6edf3}
h1{font-size:1.3rem;margin:0 0 .2rem}
.warn{color:#ffb454;font-size:.8rem;letter-spacing:.06em}
#meta{color:#9aa7b4;font-size:.85rem}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
gap:.7rem;margin:1.2rem 0}
.card{background:#18202a;border:1px solid #2a3744;border-radius:8px;padding:.8rem}
.card span{display:block;color:#9aa7b4;font-size:.75rem;text-transform:uppercase}
.card strong{font-size:1.5rem;color:#7ee2a8}
svg{width:100%;height:160px;background:#18202a;border:1px solid #2a3744;border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:.85rem}
th,td{text-align:right;padding:.4rem .5rem;border-bottom:1px solid #2a3744}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
thead th{color:#9aa7b4}
td.r-pos{color:#7ee2a8}
td.r-neg{color:#ff7b72}
#status{color:#9aa7b4;font-size:.8rem;margin-top:.7rem}
</style>
</head>
<body>
<h1>SMC zone dashboard <span class="warn">SYNTHETIC PAPER TRADING · NOT FINANCIAL ADVICE</span></h1>
<div id="meta">loading…</div>
<div class="kpis">
<div class="card"><span>Trades</span><strong id="trades">–</strong></div>
<div class="card"><span>Wins</span><strong id="wins">–</strong></div>
<div class="card"><span>Win rate</span><strong id="win_rate">–</strong></div>
<div class="card"><span>Total R</span><strong id="total_r">–</strong></div>
<div class="card"><span>Profit factor</span><strong id="profit_factor">–</strong></div>
<div class="card"><span>Avg score</span><strong id="avg_score">–</strong></div>
</div>
<h2>Cumulative R (simulated)</h2>
<svg viewBox="0 0 600 140" preserveAspectRatio="none">
<line id="zero" x1="0" x2="600" y1="70" y2="70" stroke="#2a3744"/>
<polyline id="spark" fill="none" stroke="#7ee2a8" stroke-width="2" points=""/>
</svg>
<h2>Zones and simulated outcomes</h2>
<table><thead><tr><th>Time</th><th>Zone</th><th>Dir</th><th>Score</th><th>Entry</th><th>Risk</th><th>R</th><th>Outcome</th></tr></thead>
<tbody id="rows"></tbody></table>
<div id="status">waiting for first snapshot…</div>
<script>
const el = (id) => document.getElementById(id);
const fmt = (v, d = 2) => Number(v).toFixed(d);

function draw(curve) {
  const spark = el('spark');
  if (!curve || curve.length < 2) { spark.setAttribute('points', ''); return; }
  const lo = Math.min(0, ...curve), hi = Math.max(0, ...curve);
  const span = hi - lo || 1;
  const pts = curve.map((v, i) => {
    const x = (i / (curve.length - 1)) * 600;
    const y = 140 - ((v - lo) / span) * 130 - 5;
    return x.toFixed(1) + ',' + y.toFixed(1);
  }).join(' ');
  spark.setAttribute('points', pts);
  const zeroY = 140 - ((0 - lo) / span) * 130 - 5;
  el('zero').setAttribute('y1', zeroY);
  el('zero').setAttribute('y2', zeroY);
}

function renderZones(zones) {
  const body = el('rows');
  body.replaceChildren();
  for (const z of zones) {
    const tr = document.createElement('tr');
    const cells = [
      String(z.time || '').slice(0, 16).replace('T', ' '),
      z.label, z.direction, String(z.score), fmt(z.entry), fmt(z.risk),
      z.r === null ? '–' : fmt(z.r, 1), z.outcome
    ];
    for (const value of cells) {
      const td = document.createElement('td');
      td.textContent = value;
      tr.appendChild(td);
    }
    if (typeof z.r === 'number') tr.children[6].className = z.r > 0 ? 'r-pos' : 'r-neg';
    tr.title = (z.reasons || []).join(' | ');
    body.appendChild(tr);
  }
}

async function refresh() {
  try {
    const res = await fetch('/api/snapshot', { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const d = await res.json();
    el('meta').textContent = d.symbol + ' ' + d.timeframe + ' · ' + d.bars +
      ' bars · trend ' + d.trend + ' · HTF H1 ' + d.htf_bias.H1 + ' · ' + d.disclaimer;
    for (const k of ['trades', 'wins', 'win_rate', 'total_r', 'profit_factor', 'avg_score']) {
      const v = d.metrics[k];
      el(k).textContent = k === 'profit_factor' && v === null ? '∞'
        : k === 'win_rate' ? fmt(v, 1) + '%'
        : k === 'trades' || k === 'wins' ? String(v) : fmt(v);
    }
    draw(d.equity_curve);
    renderZones(d.zones);
    el('status').textContent = 'Updated ' + new Date().toLocaleTimeString() +
      ' · synthetic ledger, 1R stop / 2R target, close-based · refresh every 10s';
  } catch (err) {
    el('status').textContent = 'Snapshot error: ' + err.message;
  }
}
refresh();
setInterval(refresh, 10000);
</script>
</body></html>
"""


def sample_data(n: int = 500, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 2350 + np.cumsum(rng.normal(0, 2.5, n))
    open_ = np.r_[close[0], close[:-1]]
    spread = np.abs(rng.normal(0, 1.5, n))
    return pd.DataFrame({
        "time": pd.date_range("2026-03-02", periods=n, freq="15min"),
        "open": open_,
        "high": np.maximum(open_, close) + spread,
        "low": np.minimum(open_, close) - spread,
        "close": close,
    })


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path).rename(columns=str.lower)
    if "time" not in df.columns:
        raise ValueError("CSV needs a time column")
    df["time"] = pd.to_datetime(df["time"])
    return df


def htf_bias(df: pd.DataFrame) -> dict[str, str]:
    data = smc.prepare(df)
    h1 = (data.set_index("time").resample("1h")
          .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
          .dropna())
    return {"H1": smc.ema_bias(h1)}


def simulate(zones: list[smc.Zone], analysis: smc.Analysis) -> list[dict]:
    closes = analysis.df["close"].to_numpy() if analysis.df is not None else []
    ledger = []
    for z in zones:
        entry = float(z.mid)
        risk = max(float(z.height), 0.2 * float(analysis.atr))
        bullish = z.direction == smc.Direction.BULLISH
        stop = entry - risk if bullish else entry + risk
        target = entry + TARGET_R * risk if bullish else entry - TARGET_R * risk
        r_value, outcome = None, "NO HIT"
        if risk > 0:
            for i in range(z.index + CONFIRM_BARS, len(closes)):
                close = float(closes[i])
                if (bullish and close <= stop) or (not bullish and close >= stop):
                    r_value, outcome = -STOP_R, "STOP"
                    break
                if (bullish and close >= target) or (not bullish and close <= target):
                    r_value, outcome = TARGET_R, "TARGET"
                    break
        ledger.append({"entry": entry, "risk": risk, "stop": stop, "target": target,
                       "r": r_value, "outcome": outcome})
    return ledger


def summarize(ledger: list[dict]) -> dict:
    resolved = [t["r"] for t in ledger if t["r"] is not None]
    wins = sum(r > 0 for r in resolved)
    gross_profit = sum(r for r in resolved if r > 0)
    gross_loss = -sum(r for r in resolved if r < 0)
    n = len(resolved)
    return {
        "trades": n,
        "wins": wins,
        "win_rate": round(100 * wins / n, 1) if n else 0.0,
        "total_r": round(sum(resolved), 2),
        "profit_factor": (round(gross_profit / gross_loss, 2) if gross_loss
                          else None if gross_profit else 0.0),
    }


def build_snapshot(df: pd.DataFrame) -> dict:
    analysis = smc.analyze(df, symbol="DEMO", timeframe="M15")
    bias = htf_bias(df)
    zone_rows = json.loads(analysis.zones_frame().to_json(orient="records", date_format="iso"))
    ledger = simulate(analysis.zones, analysis)
    scores = []
    for z, row, trade in zip(analysis.zones, zone_rows, ledger, strict=True):
        score, reasons = smc.score_zone(z, analysis, bias)
        row.update(score=score, reasons=reasons, label=z.label, **trade)
        scores.append(score)
    resolved_scores = [s for s, t in zip(scores, ledger, strict=True) if t["r"] is not None]
    curve = [0.0]
    for trade in ledger:
        if trade["r"] is not None:
            curve.append(round(curve[-1] + trade["r"], 3))
    metrics = summarize(ledger)
    metrics["avg_score"] = round(sum(resolved_scores) / len(resolved_scores), 1) \
        if resolved_scores else 0.0
    return {
        "mode": "synthetic",
        "disclaimer": DISCLAIMER,
        "symbol": analysis.symbol,
        "timeframe": analysis.timeframe or "M15",
        "bars": len(df),
        "trend": analysis.trend,
        "atr": round(float(analysis.atr), 4),
        "htf_bias": bias,
        "metrics": metrics,
        "equity_curve": curve,
        "zones": zone_rows,
    }


def make_handler(snapshot: dict) -> type[BaseHTTPRequestHandler]:
    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/":
                self._respond(200, HTML, "text/html; charset=utf-8")
            elif path == "/api/health":
                body = json.dumps({"status": "ok", "mode": "synthetic"})
                self._respond(200, body, "application/json; charset=utf-8")
            elif path == "/api/snapshot":
                self._respond(200, json.dumps(snapshot), "application/json; charset=utf-8")
            else:
                body = json.dumps({"status": "error", "message": "not found"})
                self._respond(404, body, "application/json; charset=utf-8")

        def _respond(self, status: int, body: str, content_type: str) -> None:
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

    return DashboardHandler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="port (default: 8765)")
    parser.add_argument("--csv", help="CSV with time, open, high, low, close columns")
    args = parser.parse_args()
    df = load_csv(args.csv) if args.csv else sample_data()
    snapshot = build_snapshot(df)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(snapshot))
    print(f"Synthetic dashboard on http://{args.host}:{args.port}/ (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
