"""Cross-book market quality diagnostics from captured odds snapshots.

These diagnostics describe the observed provider sample only. They do not
identify sharp action, true opening/closing lines, or individual large wagers.
"""
from datetime import datetime, timezone
import math

GROUP_KEYS = ("game_id", "home_team", "away_team", "period", "market", "side")


def _parse_time(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _decimal_odds(value, odds_format):
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(price):
        return None
    fmt = str(odds_format or "american").lower()
    if fmt == "decimal":
        return price if price > 1.0 else None
    if price > 0:
        return 1.0 + price / 100.0
    if price < 0:
        return 1.0 + 100.0 / abs(price)
    return None


def _line_threshold(market):
    market = str(market or "").lower()
    if market in ("spread", "handicap"):
        return 1.0
    if market in ("total", "over_under", "ou"):
        return 1.5
    if market.startswith("team_total"):
        return 1.0
    return None


def build_market_quality(rows, now=None, stale_after_minutes=45):
    """Return one diagnostic row per latest book quote in each market group."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    grouped = {}
    for source in rows or []:
        row = dict(source)
        if not row.get("book"):
            continue
        key = tuple(str(row.get(k) or "").strip().lower() for k in GROUP_KEYS)
        if not key[0] or not key[1] or not key[2] or not key[3] or not key[4] or not key[5]:
            continue
        captured = _parse_time(row.get("captured_at") or row.get("observed_at"))
        row["_captured_dt"] = captured
        grouped.setdefault(key, []).append(row)

    output = []
    for key, candidates in grouped.items():
        latest_by_book = {}
        for row in candidates:
            book_key = str(row.get("book")).strip().lower()
            prior = latest_by_book.get(book_key)
            captured = row["_captured_dt"]
            if prior is None:
                latest_by_book[book_key] = row
            elif captured is not None and (prior["_captured_dt"] is None or captured >= prior["_captured_dt"]):
                latest_by_book[book_key] = row

        quotes = list(latest_by_book.values())
        for quote in quotes:
            captured = quote.get("_captured_dt")
            quote["_age_minutes"] = (
                (now - captured).total_seconds() / 60.0 if captured else None
            )
            quote["_fresh"] = (
                quote["_age_minutes"] is not None
                and 0 <= quote["_age_minutes"] <= stale_after_minutes
            )
            quote["_decimal_odds"] = _decimal_odds(
                quote.get("odds"), quote.get("odds_format")
            )

        # Only timestamped, non-stale quotes contribute to consensus and best price.
        fresh_quotes = [q for q in quotes if q["_fresh"]]
        lines, probs = [], []
        for quote in fresh_quotes:
            try:
                line = float(quote.get("line"))
                if math.isfinite(line):
                    lines.append(line)
            except (TypeError, ValueError):
                pass
            if quote["_decimal_odds"]:
                probs.append(1.0 / quote["_decimal_odds"])

        sorted_lines = sorted(lines)
        median_line = sorted_lines[len(sorted_lines)//2] if sorted_lines else None
        if sorted_lines and len(sorted_lines) % 2 == 0:
            mid = len(sorted_lines)//2
            median_line = (sorted_lines[mid-1] + sorted_lines[mid]) / 2.0
        line_range = max(lines) - min(lines) if len(lines) >= 2 else 0.0
        valid_prices = [q for q in fresh_quotes if q.get("_decimal_odds") is not None]
        best = max(valid_prices, key=lambda q: q["_decimal_odds"]) if valid_prices else None
        prob_range = max(probs) - min(probs) if len(probs) >= 2 else 0.0
        threshold = _line_threshold(key[4])
        for quote in quotes:
            try:
                line = float(quote.get("line"))
                if math.isfinite(line):
                    lines.append(line)
            except (TypeError, ValueError):
                pass
            decimal = _decimal_odds(quote.get("odds"), quote.get("odds_format"))
            quote["_decimal_odds"] = decimal
            if decimal:
                probs.append(1.0 / decimal)

        median_line = sorted(lines)[len(lines)//2] if lines else None
        if lines and len(lines) % 2 == 0:
            mid = len(lines)//2
            median_line = (sorted(lines)[mid-1] + sorted(lines)[mid]) / 2.0
        line_range = max(lines) - min(lines) if len(lines) >= 2 else 0.0
        valid_prices = [q for q in quotes if q.get("_decimal_odds") is not None]
        best = max(valid_prices, key=lambda q: q["_decimal_odds"]) if valid_prices else None
        prob_range = max(probs) - min(probs) if len(probs) >= 2 else 0.0
        threshold = _line_threshold(key[4])
        for quote in quotes:
            captured = quote.pop("_captured_dt", None)
            decimal = quote.pop("_decimal_odds", None)
            age = quote.pop("_age_minutes", None)
            is_fresh = quote.pop("_fresh", False)
            try:
                line = float(quote.get("line"))
                if not math.isfinite(line):
                    line = None
            except (TypeError, ValueError):
                line = None
            flags = []
            if len(fresh_quotes) < 2:
                flags.append("LOW_BOOK_COVERAGE")
            if captured is None:
                flags.append("UNKNOWN_TIMESTAMP")
            elif age is not None and (age < 0 or age > stale_after_minutes):
                flags.append("STALE_OR_FUTURE_TIMESTAMP")
            if threshold is not None and median_line is not None and line is not None and abs(line - median_line) >= threshold:
                flags.append("LINE_OUTLIER")
            if prob_range >= 0.04:
                flags.append("WIDE_PRICE_DISPERSION")
            output.append({
                **{k: quote.get(k) for k in GROUP_KEYS},
                "book": quote.get("book"),
                "line": line,
                "odds": quote.get("odds"),
                "odds_format": quote.get("odds_format", "american"),
                "captured_at": quote.get("captured_at") or quote.get("observed_at"),
                "quote_age_minutes": round(age, 1) if age is not None else None,
                "book_count": len(fresh_quotes),
                "observed_book_count": len(quotes),
                "consensus_median_line": median_line,
                "line_range_points": round(line_range, 3),
                "raw_implied_probability_range": round(prob_range, 5),
                "decimal_odds": round(decimal, 5) if decimal is not None else None,
                "best_available_decimal_odds": round(best["_decimal_odds"], 5) if best else None,
                "best_available_book": best.get("book") if best else None,
                "line_outlier_threshold": threshold,
                "market_quality_flags": "|".join(flags) if flags else "NO_FLAG_IN_OBSERVED_SAMPLE",
                "interpretation": "Observed provider sample only; not sharp-money, steam, or true market-wide consensus",
            })
    return sorted(output, key=lambda r: (str(r.get("game_id")), str(r.get("market")), str(r.get("side")), str(r.get("book"))))
