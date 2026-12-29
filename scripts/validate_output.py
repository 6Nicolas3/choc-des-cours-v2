import json
import math
import sys
from pathlib import Path

REQUIRED_TOP_KEYS = {
    "schema_version", "updated_at", "updated_at_cet", "model",
    "market_regime_1d", "tech_regime_1d", "summary", "tickers",
}
ALLOWED_STATUS = {"trade", "watch", "no_trade"}
ALLOWED_SIDES = {"long", "short", "none"}


def _has_invalid_number(obj):
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if isinstance(obj, dict):
        return any(_has_invalid_number(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_invalid_number(v) for v in obj)
    return False


def validate_stats(path: Path) -> None:
    if not path.exists():
        raise ValueError(f"stats.json introuvable: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    missing = REQUIRED_TOP_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"Clés manquantes dans stats.json: {sorted(missing)}")

    if _has_invalid_number(data):
        raise ValueError("NaN ou Inf détecté dans stats.json")

    tickers = data["tickers"]
    if not isinstance(tickers, dict) or len(tickers) == 0:
        raise ValueError("tickers doit être un objet non vide")

    for sym, info in tickers.items():
        status = info.get("signal_status")
        side = info.get("suggested_side")
        if status not in ALLOWED_STATUS:
            raise ValueError(f"{sym}: signal_status invalide ({status})")
        if side not in ALLOWED_SIDES:
            raise ValueError(f"{sym}: suggested_side invalide ({side})")
        if status == "trade" and side == "none":
            raise ValueError(f"{sym}: signal_status='trade' sans suggested_side")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/stats.json")
    validate_stats(target)
    print(f"OK: {target} valide")
