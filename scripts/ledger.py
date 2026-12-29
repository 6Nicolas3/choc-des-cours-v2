import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from config import LEDGER_PATH
from features import _to_float


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_ledger() -> dict:
    if not LEDGER_PATH.exists():
        return {"schema_version": "2.0", "entries": []}
    try:
        data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data
    except Exception:
        pass
    return {"schema_version": "2.0", "entries": []}


def save_ledger(ledger: dict) -> None:
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(
        json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def update_and_record_ledger(
    ticker_results: Dict[str, dict],
    cache_rows_1h: Dict[str, List[dict]],
    max_hold_hours: int = 48,
) -> dict:
    ledger = load_ledger()
    entries: List[dict] = ledger.get("entries", [])
    now = datetime.now(timezone.utc)
    now_str = _now_iso()

    # 1. Clôturer les positions ouvertes avec les bougies 1h disponibles
    for e in entries:
        if e.get("status") != "open":
            continue
        sym = e.get("ticker")
        side = e.get("side")
        sl = _to_float(e.get("sl"))
        tp1 = _to_float(e.get("tp1"))
        created_raw = e.get("created_at", "")

        rows = cache_rows_1h.get(sym, [])
        resolved = False
        for r in rows[-max_hold_hours:]:
            dt_str = str(r.get("datetime", ""))
            if created_raw and dt_str < created_raw[:19].replace("T", " "):
                continue
            h = _to_float(r.get("high"))
            l = _to_float(r.get("low"))
            if None in (h, l, sl, tp1):
                continue
            if side == "long":
                if l <= sl:
                    e["status"] = "hit_sl"
                    e["realized_r"] = -1.0
                    e["resolved_at"] = now_str
                    resolved = True
                    break
                if h >= tp1:
                    e["status"] = "hit_tp1"
                    e["realized_r"] = 1.5
                    e["resolved_at"] = now_str
                    resolved = True
                    break
            elif side == "short":
                if h >= sl:
                    e["status"] = "hit_sl"
                    e["realized_r"] = -1.0
                    e["resolved_at"] = now_str
                    resolved = True
                    break
                if l <= tp1:
                    e["status"] = "hit_tp1"
                    e["realized_r"] = 1.5
                    e["resolved_at"] = now_str
                    resolved = True
                    break

        if not resolved:
            exp_raw = e.get("expires_at")
            if exp_raw:
                try:
                    exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
                    if now >= exp_dt:
                        e["status"] = "expired"
                        e["realized_r"] = 0.0
                        e["resolved_at"] = now_str
                except ValueError:
                    pass

    # 2. Ouvrir une nouvelle entrée max par ticker si signal_status == "trade"
    open_keys = {
        (e.get("ticker"), e.get("side"))
        for e in entries
        if e.get("status") == "open"
    }
    day_tag = now.strftime("%Y%m%d")

    for sym, info in ticker_results.items():
        if info.get("signal_status") != "trade":
            continue
        side = info.get("suggested_side")
        entry = _to_float(info.get("suggested_entry"))
        sl = _to_float(info.get("suggested_sl"))
        tp1 = _to_float(info.get("suggested_tp1"))
        if side not in ("long", "short") or None in (entry, sl, tp1):
            continue
        if (sym, side) in open_keys:
            continue

        entries.append({
            "id": f"{day_tag}-{sym}-{side}",
            "ticker": sym,
            "side": side,
            "signal_status": "trade",
            "entry": entry,
            "sl": sl,
            "tp1": tp1,
            "created_at": now_str,
            "expires_at": (now + timedelta(hours=max_hold_hours)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "open",
            "realized_r": None,
            "resolved_at": None,
        })
        open_keys.add((sym, side))

    # Garder un historique borné pour éviter un JSON géant dans git
    ledger["entries"] = entries[-1500:]
    ledger["updated_at"] = now_str
    save_ledger(ledger)

    closed = [e for e in ledger["entries"] if e.get("status") in ("hit_tp1", "hit_sl")]
    wins = sum(1 for e in closed if e.get("status") == "hit_tp1")
    return {
        "open_count": sum(1 for e in ledger["entries"] if e.get("status") == "open"),
        "closed_count": len(closed),
        "live_win_rate_tp1": round(wins / len(closed), 3) if closed else None,
    }
