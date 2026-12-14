from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.bootstrap import DEFAULT_SETTINGS
from app.core.security import from_minor_units
from app.models.customer import Account, Customer, Merchant
from app.models.fraud import (
    FraudRule,
    RiskAssessment,
    RuleEvaluation,
    Watchlist,
    WatchlistEntry,
)
from app.models.system import SystemSetting
from app.models.transaction import Transaction
from app.risk_engine.statistics import compute_customer_statistics


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _get_setting(db: Session, key: str) -> dict:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return row.value if row and isinstance(row.value, dict) else DEFAULT_SETTINGS.get(key, {})


def _evaluate_single_rule(
    rule: FraudRule,
    txn: Transaction,
    account: Account,
    customer: Customer,
    merchant: Optional[Merchant],
    stats: Dict[str, Any],
    watchlist_entries: List[WatchlistEntry],
) -> Tuple[bool, Dict[str, Any]]:
    cfg = rule.threshold_config or {}
    code = rule.rule_code
    txn_time = _ensure_utc(txn.transaction_timestamp)
    amt_rupees = float(from_minor_units(txn.amount_minor))
    history: List[Transaction] = stats["non_failed_history"]

    if code == "HIGH_VALUE_TXN":
        thresh_minor = int(cfg.get("threshold_minor", 5000000))
        thresh_rupees = float(from_minor_units(thresh_minor))
        triggered = txn.amount_minor >= thresh_minor
        return triggered, {
            "actual_value": f"₹{amt_rupees:,.2f}",
            "expected_baseline": f"₹{stats['mean_amount']:,.2f} historical mean",
            "threshold": f"₹{thresh_rupees:,.2f}",
            "reason": (
                f"Transaction amount ₹{amt_rupees:,.2f} meets or exceeds high-value threshold ₹{thresh_rupees:,.2f}."
                if triggered
                else f"Transaction amount ₹{amt_rupees:,.2f} is below threshold ₹{thresh_rupees:,.2f}."
            ),
        }

    if code == "UNUSUAL_AMOUNT":
        min_hist = int(cfg.get("min_history", 3))
        z_thresh = float(cfg.get("z_score_threshold", 2.5))
        iqr_mult = float(cfg.get("iqr_multiplier", 1.5))
        if not stats["has_sufficient_history"] or stats["history_count"] < min_hist:
            return False, {
                "actual_value": f"₹{amt_rupees:,.2f}",
                "expected_baseline": f"Insufficient history ({stats['history_count']} < {min_hist})",
                "threshold": f"Z >= {z_thresh} or > Q3 + {iqr_mult}*IQR",
                "reason": "Skipped statistical deviation due to limited customer history (new/sparse profile protection).",
            }
        iqr_upper = stats["q3_amount"] + iqr_mult * max(stats["iqr"], stats["median_amount"] * 0.25)
        is_z_outlier = stats["std_amount"] > 0 and stats["z_score"] >= z_thresh
        is_iqr_outlier = iqr_upper > 0 and amt_rupees > iqr_upper and amt_rupees > stats["mean_amount"] * 2.0
        triggered = bool(is_z_outlier or is_iqr_outlier)
        return triggered, {
            "actual_value": f"₹{amt_rupees:,.2f} (Z={stats['z_score']})",
            "expected_baseline": f"Mean ₹{stats['mean_amount']:,.2f}, Median ₹{stats['median_amount']:,.2f}, IQR upper ₹{iqr_upper:,.2f}",
            "threshold": f"Z >= {z_thresh} or amount > ₹{iqr_upper:,.2f}",
            "reason": (
                f"Amount ₹{amt_rupees:,.2f} deviates sharply from historical mean ₹{stats['mean_amount']:,.2f} (Z-score {stats['z_score']})."
                if triggered
                else f"Amount ₹{amt_rupees:,.2f} is within normal customer statistical distribution."
            ),
        }

    if code == "TXN_VELOCITY":
        win_min = int(cfg.get("window_minutes", 15))
        max_txns = int(cfg.get("max_txns_window", 4))
        cutoff = txn_time - timedelta(minutes=win_min)
        recent_count = sum(1 for t in history if _ensure_utc(t.transaction_timestamp) >= cutoff) + 1
        triggered = recent_count >= max_txns
        return triggered, {
            "actual_value": f"{recent_count} transactions in {win_min} min",
            "expected_baseline": f"{stats['avg_daily_txns']} txns/day average",
            "threshold": f">= {max_txns} transactions in {win_min} min",
            "reason": (
                f"High burst activity: {recent_count} transactions within {win_min} minutes."
                if triggered
                else f"Velocity {recent_count} in {win_min} min is within normal limits."
            ),
        }

    if code == "RAPID_REPEATED_PAYMENTS":
        win_min = int(cfg.get("window_minutes", 10))
        min_repeats = int(cfg.get("min_repeats", 2))
        tol_pct = float(cfg.get("amount_tolerance_pct", 10)) / 100.0
        cutoff = txn_time - timedelta(minutes=win_min)
        similar = [
            t
            for t in history
            if _ensure_utc(t.transaction_timestamp) >= cutoff
            and abs(t.amount_minor - txn.amount_minor) <= max(1, int(txn.amount_minor * tol_pct))
        ]
        triggered = len(similar) >= min_repeats
        return triggered, {
            "actual_value": f"{len(similar) + 1} similar payments in {win_min} min",
            "expected_baseline": "1 payment per recipient/amount window",
            "threshold": f">= {min_repeats + 1} similar payments in {win_min} min",
            "reason": (
                f"Detected {len(similar)} prior similar-amount payments within {win_min} minutes."
                if triggered
                else "No rapid repeated similar payments detected."
            ),
        }

    if code == "UNUSUAL_LOCATION":
        dist_thresh = float(cfg.get("distance_km_threshold", 500))
        min_dist = stats["min_trusted_distance_km"]
        if min_dist is None:
            city_match = txn.location_city.lower() == customer.city.lower()
            triggered = not city_match and stats["history_count"] >= 2
            return triggered, {
                "actual_value": f"{txn.location_city}, {txn.location_country}",
                "expected_baseline": f"Primary location: {customer.city}, {customer.country}",
                "threshold": f"Distance > {dist_thresh} km or unfamiliar city",
                "reason": (
                    f"Transaction originated from unfamiliar city {txn.location_city} (home: {customer.city})."
                    if triggered
                    else "Location matches customer's registered city or insufficient geo coordinates."
                ),
            }
        triggered = min_dist > dist_thresh
        return triggered, {
            "actual_value": f"{txn.location_city} ({min_dist:.1f} km from {stats['nearest_trusted_city']})",
            "expected_baseline": f"Trusted location: {stats['nearest_trusted_city']}",
            "threshold": f"> {dist_thresh} km",
            "reason": (
                f"Transaction location {txn.location_city} is {min_dist:.1f} km away from nearest trusted city {stats['nearest_trusted_city']}."
                if triggered
                else f"Location {txn.location_city} is within {min_dist:.1f} km of trusted city."
            ),
        }

    if code == "IMPOSSIBLE_TRAVEL":
        max_speed = float(cfg.get("max_speed_kmh", 900))
        min_dist = float(cfg.get("min_distance_km", 150))
        dist = stats["travel_distance_km"]
        speed = stats["travel_speed_kmh"]
        elapsed = stats["travel_elapsed_hours"]
        triggered = bool(dist is not None and speed is not None and dist >= min_dist and speed > max_speed)
        return triggered, {
            "actual_value": (
                f"{dist:.1f} km in {elapsed * 60:.1f} min ({speed:.0f} km/h)"
                if dist is not None and speed is not None and elapsed is not None
                else "No prior geo-tagged transaction"
            ),
            "expected_baseline": f"Previous location: {stats['previous_geo_city'] or 'N/A'}",
            "threshold": f"> {max_speed:.0f} km/h over >= {min_dist:.0f} km",
            "reason": (
                f"Implausible travel: {dist:.1f} km from {stats['previous_geo_city']} to {txn.location_city} in {elapsed * 60:.1f} min ({speed:.0f} km/h). Treated as risk signal."
                if triggered
                else "Travel speed between consecutive geo-tagged transactions is plausible or unavailable."
            ),
        }

    if code == "NEW_UNRECOGNISED_DEVICE":
        dev_id = txn.device_identifier
        trusted = stats["trusted_device_ids"]
        if not dev_id:
            return False, {
                "actual_value": "Not provided",
                "expected_baseline": f"{len(trusted)} trusted devices",
                "threshold": "Device identifier must be in trusted list",
                "reason": "No device identifier supplied on this channel.",
            }
        # Do not penalize if customer has zero registered devices yet and has < 2 history
        if not trusted and stats["history_count"] == 0:
            return False, {
                "actual_value": dev_id,
                "expected_baseline": "First transaction device enrollment",
                "threshold": "Known trusted device",
                "reason": "First transaction from new customer; device recorded without fraud penalty.",
            }
        triggered = dev_id not in trusted
        return triggered, {
            "actual_value": dev_id,
            "expected_baseline": ", ".join(trusted) if trusted else "None registered",
            "threshold": "Must match customer trusted device",
            "reason": (
                f"Device '{dev_id}' is not in customer's trusted devices."
                if triggered
                else f"Device '{dev_id}' is a recognised trusted device."
            ),
        }

    if code == "UNUSUAL_TIME":
        start_h = int(cfg.get("odd_hours_start", 0))
        end_h = int(cfg.get("odd_hours_end", 5))
        min_hist = int(cfg.get("min_history", 4))
        hour = txn_time.hour
        in_odd = start_h <= hour <= end_h
        typical_hours = stats["typical_hours"]
        triggered = in_odd and len(history) >= min_hist and (hour not in typical_hours)
        return triggered, {
            "actual_value": f"{hour:02d}:00 UTC",
            "expected_baseline": f"Typical hours: {typical_hours[:6]}" if typical_hours else "No baseline",
            "threshold": f"Odd window {start_h:02d}:00–{end_h:02d}:59 UTC outside history",
            "reason": (
                f"Transaction occurred at {hour:02d}:00 UTC, outside customer's historical active hours."
                if triggered
                else f"Transaction hour {hour:02d}:00 UTC is normal for this customer."
            ),
        }

    if code == "SUSPICIOUS_MERCHANT_CATEGORY":
        high_risk = [c.lower() for c in cfg.get("high_risk_categories", [])]
        cat = (txn.merchant_category or "general").lower()
        triggered = cat in high_risk or (merchant is not None and merchant.risk_level in ("high", "critical"))
        return triggered, {
            "actual_value": cat,
            "expected_baseline": "Standard retail / utility / transfer categories",
            "threshold": f"High-risk categories: {', '.join(high_risk)}",
            "reason": (
                f"Merchant category '{cat}' is classified as elevated risk."
                if triggered
                else f"Merchant category '{cat}' is standard risk."
            ),
        }

    if code == "BLACKLISTED_ENTITY":
        matches = []
        for entry in watchlist_entries:
            if not entry.is_active:
                continue
            val = entry.entity_value.strip().lower()
            if entry.entity_type == "account" and txn.recipient_account_number and txn.recipient_account_number.lower() == val:
                matches.append(f"recipient account ({entry.entity_value})")
            elif entry.entity_type == "merchant" and (
                (merchant and (merchant.merchant_code.lower() == val or merchant.name.lower() == val))
                or (txn.recipient_name and txn.recipient_name.lower() == val)
            ):
                matches.append(f"merchant ({entry.entity_value})")
            elif entry.entity_type == "device" and txn.device_identifier and txn.device_identifier.lower() == val:
                matches.append(f"device ({entry.entity_value})")
            elif entry.entity_type == "ip" and txn.ip_address and txn.ip_address.lower() == val:
                matches.append(f"IP ({entry.entity_value})")
        triggered = len(matches) > 0
        return triggered, {
            "actual_value": ", ".join(matches) if matches else "No watchlist match",
            "expected_baseline": "Clean entities not present on active watchlists",
            "threshold": "Zero matches on active watchlists",
            "reason": (
                f"Matched blacklisted watchlist entity: {', '.join(matches)}."
                if triggered
                else "Recipient, merchant, device, and IP are clear of watchlists."
            ),
        }

    if code == "DUPLICATE_TXN":
        win_min = int(cfg.get("window_minutes", 5))
        cutoff = txn_time - timedelta(minutes=win_min)
        dupes = [
            t
            for t in history
            if _ensure_utc(t.transaction_timestamp) >= cutoff
            and t.amount_minor == txn.amount_minor
            and (t.recipient_account_number or "") == (txn.recipient_account_number or "")
            and t.transaction_type == txn.transaction_type
        ]
        triggered = len(dupes) > 0
        return triggered, {
            "actual_value": f"{len(dupes)} matching prior txn(s) in {win_min} min",
            "expected_baseline": "Unique recipient + amount per window",
            "threshold": f"0 identical amount/recipient txns within {win_min} min",
            "reason": (
                f"Found {len(dupes)} identical-amount transaction(s) to the same recipient within {win_min} minutes (distinct from idempotent retry)."
                if triggered
                else "No duplicate transaction pattern detected."
            ),
        }

    if code == "DAILY_SPENDING_LIMIT":
        warn_pct = float(cfg.get("warning_pct", 85))
        today_str = txn_time.strftime("%Y-%m-%d")
        spent_today = account.daily_spent_minor if account.daily_spent_date == today_str else 0
        projected = spent_today + (txn.amount_minor if txn.transaction_type != "deposit" else 0)
        limit_minor = max(account.daily_limit_minor, 1)
        pct = (projected / limit_minor) * 100.0
        triggered = txn.transaction_type != "deposit" and pct >= warn_pct
        return triggered, {
            "actual_value": f"₹{float(from_minor_units(projected)):,.2f} ({pct:.1f}% of daily limit)",
            "expected_baseline": f"Daily limit ₹{float(from_minor_units(account.daily_limit_minor)):,.2f}",
            "threshold": f">= {warn_pct:.0f}% of daily limit",
            "reason": (
                f"Projected daily outflow reaches {pct:.1f}% of configured daily limit."
                if triggered
                else f"Daily spending utilization ({pct:.1f}%) is within limit."
            ),
        }

    if code == "DORMANT_ACCOUNT_ACTIVITY":
        dormant_days = int(cfg.get("dormant_days", 60))
        min_amt_minor = int(cfg.get("min_amount_minor", 500000))
        last_txn = history[0] if history else None
        gap_days = 0.0
        if last_txn:
            gap_days = (txn_time - _ensure_utc(last_txn.transaction_timestamp)).total_seconds() / 86400.0
        elif account.opened_at:
            gap_days = (txn_time - _ensure_utc(account.opened_at)).total_seconds() / 86400.0
        triggered = gap_days >= dormant_days and txn.amount_minor >= min_amt_minor
        return triggered, {
            "actual_value": f"{gap_days:.1f} days since prior activity, ₹{amt_rupees:,.2f}",
            "expected_baseline": f"Active interval < {dormant_days} days",
            "threshold": f">= {dormant_days} dormant days and >= ₹{float(from_minor_units(min_amt_minor)):,.2f}",
            "reason": (
                f"Sudden ₹{amt_rupees:,.2f} activity after {gap_days:.0f} days of account dormancy."
                if triggered
                else "Account activity cadence is not dormant."
            ),
        }

    if code == "MULTIPLE_FAILED_TXNS":
        min_failed = int(cfg.get("min_failed_count", 3))
        failed_cnt = stats["failed_last_24h_count"]
        triggered = failed_cnt >= min_failed
        return triggered, {
            "actual_value": f"{failed_cnt} failed attempts in last 24h",
            "expected_baseline": "0-1 failed attempts",
            "threshold": f">= {min_failed} failed attempts in 24h",
            "reason": (
                f"{failed_cnt} failed transactions recorded in the past 24 hours prior to this attempt."
                if triggered
                else f"Only {failed_cnt} failed transaction(s) in past 24h."
            ),
        }

    if code == "RAPID_FUND_MOVEMENT":
        win_min = int(cfg.get("window_minutes", 45))
        ratio_pct = float(cfg.get("outflow_ratio_pct", 75))
        cutoff = txn_time - timedelta(minutes=win_min)
        recent_deposits_minor = sum(
            t.amount_minor
            for t in history
            if t.transaction_type == "deposit" and _ensure_utc(t.transaction_timestamp) >= cutoff
        )
        if recent_deposits_minor <= 0 or txn.transaction_type == "deposit":
            return False, {
                "actual_value": "No recent inbound deposit spike",
                "expected_baseline": "Normal deposit retention",
                "threshold": f"Outflow >= {ratio_pct:.0f}% of deposit within {win_min} min",
                "reason": "No rapid post-deposit fund movement detected.",
            }
        outflow_pct = (txn.amount_minor / recent_deposits_minor) * 100.0
        triggered = outflow_pct >= ratio_pct
        return triggered, {
            "actual_value": f"{outflow_pct:.1f}% of ₹{float(from_minor_units(recent_deposits_minor)):,.2f} recent deposit",
            "expected_baseline": "Gradual fund utilization",
            "threshold": f">= {ratio_pct:.0f}% moved within {win_min} min",
            "reason": (
                f"Attempting to move {outflow_pct:.1f}% of funds deposited within the last {win_min} minutes."
                if triggered
                else "Fund movement ratio is within normal bounds."
            ),
        }

    if code == "UNUSUAL_RECIPIENT":
        high_amt_minor = int(cfg.get("new_recipient_high_amount_minor", 2000000))
        recip = (txn.recipient_account_number or txn.recipient_name or "").strip().lower()
        prior_recips = {
            (t.recipient_account_number or t.recipient_name or "").strip().lower()
            for t in history
            if (t.recipient_account_number or t.recipient_name)
        }
        is_new_recip = bool(recip) and recip not in prior_recips
        triggered = is_new_recip and txn.amount_minor >= high_amt_minor and stats["history_count"] >= 2
        return triggered, {
            "actual_value": f"Recipient '{txn.recipient_account_number or txn.recipient_name or 'N/A'}' ({'new' if is_new_recip else 'known'})",
            "expected_baseline": f"{len(prior_recips)} previously used recipients",
            "threshold": f"First-time recipient with amount >= ₹{float(from_minor_units(high_amt_minor)):,.2f}",
            "reason": (
                f"High-value transfer (₹{amt_rupees:,.2f}) to a first-time recipient."
                if triggered
                else "Recipient is previously known or amount is below new-recipient threshold."
            ),
        }

    if code == "TXN_FREQUENCY_DEVIATION":
        mult = float(cfg.get("multiplier", 3.0))
        min_days = int(cfg.get("min_baseline_days", 2))
        today_count = stats["txns_today_count"] + 1
        avg_daily = stats["avg_daily_txns"]
        triggered = stats["active_days"] >= min_days and avg_daily > 0 and today_count >= max(4.0, avg_daily * mult)
        return triggered, {
            "actual_value": f"{today_count} transactions today",
            "expected_baseline": f"{avg_daily:.2f} txns/day historical average",
            "threshold": f">= {mult:.1f}x daily average (min 4)",
            "reason": (
                f"Today's frequency ({today_count} txns) is {today_count / max(avg_daily, 0.1):.1f}x higher than historical average ({avg_daily:.2f}/day)."
                if triggered
                else f"Daily transaction frequency ({today_count}) aligns with baseline."
            ),
        }

    if code == "ACCOUNT_RESTRICTION_VIOLATION":
        blocked_statuses = cfg.get("block_statuses", ["frozen", "suspended", "closed"])
        triggered = account.status in blocked_statuses or customer.status in ("suspended", "closed")
        return triggered, {
            "actual_value": f"Account status: {account.status}, Customer status: {customer.status}",
            "expected_baseline": "Account status: active",
            "threshold": f"Restricted if status in {blocked_statuses}",
            "reason": (
                f"Transaction attempted on restricted account/customer ({account.status}/{customer.status})."
                if triggered
                else "Account and customer statuses are active."
            ),
        }

    return False, {
        "actual_value": "N/A",
        "expected_baseline": "N/A",
        "threshold": "N/A",
        "reason": "Rule not matched",
    }


def _recommended_steps(triggered_codes: List[str], risk_level: str) -> List[str]:
    steps = []
    if "BLACKLISTED_ENTITY" in triggered_codes:
        steps.append("Verify watchlist match for recipient account, merchant, device, or IP.")
    if "IMPOSSIBLE_TRAVEL" in triggered_codes or "UNUSUAL_LOCATION" in triggered_codes:
        steps.append("Cross-check transaction IP/location with customer travel history; treat location as signal, not sole proof.")
    if "NEW_UNRECOGNISED_DEVICE" in triggered_codes:
        steps.append("Request customer confirmation for unrecognised device fingerprint.")
    if "HIGH_VALUE_TXN" in triggered_codes or "UNUSUAL_AMOUNT" in triggered_codes:
        steps.append("Compare transaction amount against customer's historical spending baseline and income profile.")
    if "TXN_VELOCITY" in triggered_codes or "RAPID_REPEATED_PAYMENTS" in triggered_codes or "RAPID_FUND_MOVEMENT" in triggered_codes:
        steps.append("Inspect rapid sequence of related transactions in the relationship graph for potential account takeover or mule flow.")
    if risk_level in ("high", "critical"):
        steps.append("Open investigation case, verify customer confirmation, and escalate to Fraud Manager if restriction or reversal is required.")
    if not steps:
        steps.append("No immediate fraud investigation action required; continue standard monitoring.")
    return steps


def evaluate_transaction_risk(
    db: Session,
    txn: Transaction,
    account: Account,
    customer: Customer,
    merchant: Optional[Merchant] = None,
    is_recalculation: bool = False,
) -> RiskAssessment:
    """Evaluate a transaction deterministically using configured fraud rules and statistical baseline."""
    rules = db.query(FraudRule).order_by(FraudRule.rule_code).all()
    watchlist_entries = (
        db.query(WatchlistEntry)
        .join(Watchlist, WatchlistEntry.watchlist_id == Watchlist.id)
        .filter(Watchlist.is_active.is_(True), WatchlistEntry.is_active.is_(True))
        .all()
    )

    stats = compute_customer_statistics(db, customer.id, account, txn)
    thresholds = _get_setting(db, "risk_thresholds")
    category_caps = _get_setting(db, "category_caps")

    low_max = int(thresholds.get("low_max", 29))
    medium_max = int(thresholds.get("medium_max", 59))
    high_max = int(thresholds.get("high_max", 79))

    category_totals: Dict[str, int] = {}
    eval_records: List[Dict[str, Any]] = []
    triggered_items: List[Dict[str, Any]] = []

    for rule in rules:
        if not rule.enabled:
            eval_records.append(
                {
                    "rule": rule,
                    "triggered": False,
                    "raw": 0,
                    "capped": 0,
                    "evidence": {"reason": "Rule disabled by administrator"},
                }
            )
            continue

        triggered, evidence = _evaluate_single_rule(
            rule, txn, account, customer, merchant, stats, watchlist_entries
        )
        raw_pts = rule.weight if triggered else 0
        cap = int(category_caps.get(rule.category, 45))
        already = category_totals.get(rule.category, 0)
        capped_pts = min(raw_pts, max(0, cap - already)) if triggered else 0
        if triggered:
            category_totals[rule.category] = already + capped_pts
            triggered_items.append(
                {
                    "rule_code": rule.rule_code,
                    "rule_name": rule.name,
                    "category": rule.category,
                    "severity": rule.severity,
                    "raw_contribution": raw_pts,
                    "contribution": capped_pts,
                    "evidence": evidence,
                }
            )

        eval_records.append(
            {
                "rule": rule,
                "triggered": triggered,
                "raw": raw_pts,
                "capped": capped_pts,
                "evidence": evidence,
            }
        )

    final_score = min(100, sum(category_totals.values()))

    if final_score <= low_max:
        risk_level = "low"
        recommended_action = "Allow normal processing and retain standard monitoring."
    elif final_score <= medium_max:
        risk_level = "medium"
        recommended_action = "Complete transaction with monitoring alert for analyst review."
    elif final_score <= high_max:
        risk_level = "high"
        recommended_action = "Route transaction for fraud analyst investigation and customer verification."
    else:
        risk_level = "critical"
        recommended_action = "Place transaction on hold and require urgent human analyst & manager review."

    amt_rupees = float(from_minor_units(txn.amount_minor))
    lines = [
        f"Transaction: {txn.transaction_ref}",
        f"Amount: {txn.currency} {amt_rupees:,.2f}",
        f"Risk score: {final_score}/100",
        f"Risk level: {risk_level.capitalize()}",
    ]
    if triggered_items:
        lines.append("Triggered rules:")
        for item in triggered_items:
            lines.append(f"- {item['rule_name']}: +{item['contribution']} ({item['evidence'].get('reason', '')})")
    else:
        lines.append("Triggered rules: None. Transaction aligns with baseline behavior.")
    lines.append(f"Recommended action: {recommended_action}")
    explanation_summary = "\n".join(lines)

    rule_config_ver = f"v{sum(r.version for r in rules)}"
    serializable_stats = {k: v for k, v in stats.items() if k not in ("recent_txns", "non_failed_history")}
    triggered_codes = [t["rule_code"] for t in triggered_items]

    assessment = RiskAssessment(
        transaction_id=txn.id,
        risk_score=final_score,
        risk_level=risk_level,
        recommended_action=recommended_action,
        explanation_summary=explanation_summary,
        explanation_details={
            "triggered_rules": triggered_items,
            "recommended_steps": _recommended_steps(triggered_codes, risk_level),
            "category_caps_applied": category_caps,
            "score_note": "Deterministic rule-based risk indicator (0-100), not a probabilistic ML score.",
        },
        statistical_baseline=serializable_stats,
        category_contributions=category_totals,
        rule_config_version=rule_config_ver,
        is_recalculation=is_recalculation,
    )
    db.add(assessment)
    db.flush()

    for rec in eval_records:
        r: FraudRule = rec["rule"]
        db.add(
            RuleEvaluation(
                risk_assessment_id=assessment.id,
                transaction_id=txn.id,
                rule_id=r.id,
                rule_code=r.rule_code,
                rule_name=r.name,
                rule_version=r.version,
                triggered=rec["triggered"],
                raw_contribution=rec["raw"],
                capped_contribution=rec["capped"],
                severity=r.severity,
                evidence=rec["evidence"],
            )
        )

    txn.risk_score = final_score
    txn.risk_level = risk_level
    txn.triggered_rules_summary = [
        {
            "rule_code": t["rule_code"],
            "rule_name": t["rule_name"],
            "contribution": t["contribution"],
            "severity": t["severity"],
        }
        for t in triggered_items
    ]
    db.flush()
    return assessment
