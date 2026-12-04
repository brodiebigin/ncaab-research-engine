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
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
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


def _median(values):
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _same_line(left, right):
    try:
        a, b = float(left), float(right)
        if math.isnan(a) and math.isnan(b):
            return True
        return math.isfinite(a) and math.isfinite(b) and abs(a - b) < 1e-9
    except (TypeError, ValueError):
        return left is None and right is None


def build_market_quality(rows, now=None, stale_after_minutes=45):
    """Return one diagnostic row per latest book quote in each market group.

    Only timestamped quotes within the freshness window contribute to the
    consensus, dispersion, and best-price calculations. Unknown/stale quotes
    remain visible but cannot be called current or best available.
    """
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
        if not all(key):
            continue
        provider_time = _parse_time(row.get("captured_at"))
        observed_time = _parse_time(row.get("observed_at"))
        row["_provider_dt"] = provider_time
        # Keep an engine observation time for display/order, but it cannot prove
        # that the upstream sportsbook quote itself is current.
        row["_captured_dt"] = provider_time or observed_time
        row["_timestamp_basis"] = (
            "PROVIDER_CAPTURE_TIMESTAMP" if provider_time is not None
            else "ENGINE_OBSERVATION_TIMESTAMP" if observed_time is not None
            else "UNKNOWN_TIMESTAMP"
        )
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
            captured = quote["_captured_dt"]
            quote["_age_minutes"] = (now - captured).total_seconds() / 60.0 if captured else None
            quote["_fresh"] = (
                quote.get("_provider_dt") is not None
                and quote["_age_minutes"] is not None
                and 0 <= quote["_age_minutes"] <= stale_after_minutes
            )
            quote["_decimal_odds"] = _decimal_odds(quote.get("odds"), quote.get("odds_format"))

        fresh_quotes = [quote for quote in quotes if quote["_fresh"]]
        fresh_lines = []
        for quote in fresh_quotes:
            try:
                line = float(quote.get("line"))
                if math.isfinite(line):
                    fresh_lines.append(line)
            except (TypeError, ValueError):
                pass

        median_line = _median(fresh_lines)
        line_range = max(fresh_lines) - min(fresh_lines) if len(fresh_lines) >= 2 else 0.0
        threshold = _line_threshold(key[4])

        for quote in quotes:
            captured = quote["_captured_dt"]
            age = quote["_age_minutes"]
            decimal = quote["_decimal_odds"]
            try:
                line = float(quote.get("line"))
                if not math.isfinite(line):
                    line = None
            except (TypeError, ValueError):
                line = None

            line_convention = str(quote.get("line_convention") or "home_handicap").lower()
            selected_side_line = line
            if key[4] == "spread" and key[5] == "away" and line_convention != "selected_side" and line is not None:
                selected_side_line = -line
            comparable_quotes = [
                candidate for candidate in fresh_quotes
                if _same_line(candidate.get("line"), quote.get("line"))
            ]
            comparable_probabilities = [
                1.0 / candidate["_decimal_odds"] for candidate in comparable_quotes
                if candidate["_decimal_odds"] is not None
            ]
            probability_range = (
                max(comparable_probabilities) - min(comparable_probabilities)
                if len(comparable_probabilities) >= 2 else 0.0
            )
            valid_prices = [candidate for candidate in comparable_quotes if candidate["_decimal_odds"] is not None]
            best = max(valid_prices, key=lambda candidate: candidate["_decimal_odds"]) if valid_prices else None

            flags = []
            if len(comparable_quotes) < 2:
                flags.append("LOW_BOOK_COVERAGE")
            if quote.get("_provider_dt") is None:
                flags.append("ENGINE_OBSERVATION_ONLY" if captured is not None else "UNKNOWN_TIMESTAMP")
            elif age is None or age < 0 or age > stale_after_minutes:
                flags.append("STALE_OR_FUTURE_TIMESTAMP")
            if quote["_fresh"] and threshold is not None and median_line is not None and line is not None and abs(line - median_line) >= threshold:
                flags.append("LINE_OUTLIER")
            if quote["_fresh"] and probability_range >= 0.04:
                flags.append("WIDE_PRICE_DISPERSION")

            output.append({
                **{field: quote.get(field) for field in GROUP_KEYS},
                "book": quote.get("book"),
                "line": line,
                "line_convention": quote.get("line_convention", "home_handicap"),
                "odds": quote.get("odds"),
                "odds_format": quote.get("odds_format", "american"),
                "captured_at": quote.get("captured_at"),
                "quote_timestamp_utc": captured.isoformat() if captured is not None else None,
                "quote_timestamp_basis": quote["_timestamp_basis"],
                "quote_age_minutes": round(age, 1) if age is not None else None,
                "book_count": len(fresh_quotes),
                "comparable_book_count": len(comparable_quotes),
                "observed_book_count": len(quotes),
                "consensus_median_line": median_line,
                "line_range_points": round(line_range, 3),
                "raw_implied_probability_range": round(probability_range, 5),
                "decimal_odds": round(decimal, 5) if decimal is not None else None,
                "best_available_decimal_odds": round(best["_decimal_odds"], 5) if best else None,
                "best_available_book": best.get("book") if best else None,
                "best_available_line": selected_side_line if best else None,
                "line_outlier_threshold": threshold,
                "market_quality_flags": "|".join(flags) if flags else "NO_FLAG_IN_OBSERVED_SAMPLE",
                "interpretation": "Observed provider sample only; not sharp-money, steam, or true market-wide consensus",
            })
    return sorted(output, key=lambda row: (
        str(row.get("game_id")), str(row.get("market")),
        str(row.get("side")), str(row.get("book")),
    ))


def market_quality_feed_status(rows):
    """Summarize whether the observed odds snapshot is usable as a current market view."""
    if not rows:
        return "NO_MARKET_ROWS"
    flag_sets = [
        {
            flag for flag in str(row.get("market_quality_flags") or "").split("|")
            if flag and flag != "NO_FLAG_IN_OBSERVED_SAMPLE"
        }
        for row in rows
    ]
    fresh_rows = [
        flags for flags in flag_sets
        if not ({"STALE_OR_FUTURE_TIMESTAMP", "UNKNOWN_TIMESTAMP", "ENGINE_OBSERVATION_ONLY"} & flags)
    ]
    if not fresh_rows:
        return "STALE"
    if any(flags for flags in flag_sets):
        return "CHECK"
    return "OK"
