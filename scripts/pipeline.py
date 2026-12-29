import datetime as dt
import json
from typing import Dict, List

from backtest import evaluate_signal
from config import (
    ASSETS,
    BENCHMARK_SYMBOL,
    DATA_DIR,
    LEDGER_FILE,
    MAX_CREDITS_PER_RUN,
    OUTPUT_FILE,
    RUN_MODE,
    SCHEMA_VERSION,
)
from features import _to_float, extract_features
from fetcher import CreditBudgetExceeded, TwelveDataFetcher
from ledger import load_ledger, reconcile_ledger, save_ledger, upsert_open_signals
from validate_output import validate_stats_payload


def _compute_market_regime(bench_1d: List[dict]) -> str:
    closes = [_to_float(r.get("close")) for r in bench_1d]
    closes = [c for c in closes if c is not None]
    if len(closes) < 50:
        return "neutral"
    sma20 = sum(closes[-20:]) / 20.0
    sma50 = sum(closes[-50:]) / 50.0
    last = closes[-1]
    if last > sma20 * 1.01 and sma20 > sma50:
        return "risk_on"
    if last < sma20 * 0.99 and sma20 < sma50:
        return "risk_off"
    return "neutral"


def _build_alerts(assets_out: List[dict]) -> List[dict]:
    alerts: List[dict] = []
    for a in assets_out:
        if a.get("signal_status") == "trade":
            alerts.append({
                "id": a["id"],
                "symbol": a["symbol"],
                "side": a["suggested_side"],
                "confidence": a["prediction_confidence"],
                "edge_score": a["edge_score"],
                "entry": a["suggested_entry"],
                "sl": a["suggested_sl"],
                "tp1": a["suggested_tp1"],
            })
    alerts.sort(key=lambda x: x["edge_score"], reverse=True)
    return alerts[:6]


def run_pipeline() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now_iso = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    fetcher = TwelveDataFetcher(max_credits=MAX_CREDITS_PER_RUN)
    fetch_statuses: Dict[str, str] = {}

    bench_1d, bench_status = [], "skipped"
    try:
        bench_1d, bench_status = fetcher.fetch_incremental(
            BENCHMARK_SYMBOL, "1day", initial_outputsize=400, refresh_outputsize=30
        )
    except CreditBudgetExceeded as exc:
        bench_status = f"budget_cap:{exc}"
        bench_1d = fetcher.load_cache(BENCHMARK_SYMBOL, "1day")
    fetch_statuses[f"{BENCHMARK_SYMBOL}_1day"] = bench_status

    market_regime_1d = _compute_market_regime(bench_1d)

    assets_out: List[dict] = []
    latest_prices: Dict[str, float] = {}

    for asset in ASSETS:
        aid = asset["id"]
        sym = asset["symbol"]
        rows_1h, st_1h = [], "skipped"
        rows_1d, st_1d = [], "skipped"

        try:
            rows_1h, st_1h = fetcher.fetch_incremental(
                sym, "1h", initial_outputsize=1200, refresh_outputsize=60
            )
            rows_1d, st_1d = fetcher.fetch_incremental(
                sym, "1day", initial_outputsize=400, refresh_outputsize=30
            )
        except CreditBudgetExceeded:
            rows_1h = fetcher.load_cache(sym, "1h")
            rows_1d = fetcher.load_cache(sym, "1day")
            st_1h = st_1h if rows_1h else "budget_cap"
            st_1d = st_1d if rows_1d else "budget_cap"

        fetch_statuses[f"{sym}_1h"] = st_1h
        fetch_statuses[f"{sym}_1day"] = st_1d

        feats = extract_features(rows_1h, rows_1d, bench_1d=bench_1d)
        last_price = feats.get("last_price")
        if isinstance(last_price, (int, float)):
            latest_prices[aid] = float(last_price)

        sig = evaluate_signal(rows_1h, feats, market_regime_1d)

        assets_out.append({
            "id": aid,
            "symbol": sym,
            "name": asset["name"],
            "category": asset["category"],
            "data_source": "twelve_data",
            "fetch_status_1h": st_1h,
            "fetch_status_1d": st_1d,
            **feats,
            **sig,
        })

    ledger = load_ledger(LEDGER_FILE)
    ledger = reconcile_ledger(ledger, latest_prices, now_iso)
    ledger = upsert_open_signals(ledger, assets_out, now_iso)
    save_ledger(LEDGER_FILE, ledger)

    closed = ledger.get("closed", [])
    wins = sum(1 for t in closed if (t.get("pnl_r") or 0.0) > 0)
    total_closed = len(closed)
    win_rate_pct = round((wins / total_closed) * 100.0, 1) if total_closed else 0.0
    expectancy_r = (
        round(sum((t.get("pnl_r") or 0.0) for t in closed) / total_closed, 3)
        if total_closed
        else 0.0
    )

    trade_count = sum(1 for a in assets_out if a["signal_status"] == "trade")
    watch_count = sum(1 for a in assets_out if a["signal_status"] == "watch")
    no_trade_count = sum(1 for a in assets_out if a["signal_status"] == "no_trade")

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso,
        "run_mode": RUN_MODE,
        "provider": "twelve_data",
        "api_credits_used": fetcher.credits_used,
        "api_credits_budget": MAX_CREDITS_PER_RUN,
        "market_regime_1d": market_regime_1d,
        "benchmark_symbol": BENCHMARK_SYMBOL,
        "summary": {
            "assets_total": len(assets_out),
            "signals_trade": trade_count,
            "signals_watch": watch_count,
            "signals_no_trade": no_trade_count,
            "open_positions": len(ledger.get("open", [])),
            "closed_trades": total_closed,
            "win_rate_pct": win_rate_pct,
            "expectancy_r": expectancy_r,
        },
        "alerts": _build_alerts(assets_out),
        "assets": assets_out,
        "fetch_statuses": fetch_statuses,
    }

    errors = validate_stats_payload(payload)
    if errors:
        raise ValueError(f"Validation stats.json échouée: {errors}")

    OUTPUT_FILE.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return payload


if __name__ == "__main__":
    res = run_pipeline()
    print(
        f"OK | credits={res['api_credits_used']}/{res['api_credits_budget']} "
        f"| regime={res['market_regime_1d']} | summary={res['summary']}"
    )
