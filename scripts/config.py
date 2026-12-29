from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"

STATS_PATH = DATA_DIR / "stats.json"
LEDGER_PATH = DATA_DIR / "predictions_ledger.json"

# Budget Twelve Data Free (8/min, 800/jour) -> 53 req max par run
MAX_CREDITS_PER_RUN = 53
REQUESTS_PER_MINUTE = 8
MIN_REQUEST_INTERVAL_SEC = 60.0 / REQUESTS_PER_MINUTE + 0.5  # marge anti-429

BENCHMARKS = ("SPY", "QQQ")
FX_PAIR = "USD/EUR"

# 25 tickers max pour respecter le budget (25 * 2 + 3 = 53)
TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "NFLX",
    "CRM", "COST", "LLY", "JPM", "BAC", "GS", "XOM", "CVX", "UNH", "HD",
    "PG", "KO", "PLTR", "COIN", "MU",
]

# Règles anti-sur-optimisation & qualité de signal
MIN_BARS_1H = 400
MIN_BARS_1D = 200
SLIPPAGE_R = 0.08          # pénalité réaliste (spread + glissement) en unités de R
PRIOR_STRENGTH = 12.0      # shrinkage bayésien vers le prior de marché
PRIOR_WIN_RATE = 0.45

# Seuils stricts de passage en "trade"
MIN_TRADES_FOR_SIGNAL = 15
MIN_WILSON_LB_TRADE = 0.46
MIN_EXPECTANCY_R_TRADE = 0.18
MIN_OOS_PROB_TRADE = 0.48
