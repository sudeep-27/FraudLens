import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.core.security import from_minor_units
from app.models.customer import Account, Device, TrustedLocation
from app.models.transaction import Transaction


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def compute_customer_statistics(
    db: Session,
    customer_id: str,
    account: Account,
    current_txn: Transaction,
    min_history: int = 3,
) -> Dict[str, Any]:
    """Compute non-AI statistical behavioral baseline for a customer from historical records."""
    txn_time = _ensure_utc(current_txn.transaction_timestamp)

    history = (
        db.query(Transaction)
        .filter(
            Transaction.customer_id == customer_id,
            Transaction.id != current_txn.id,
            Transaction.transaction_timestamp <= txn_time,
        )
        .order_by(Transaction.transaction_timestamp.desc())
        .limit(500)
        .all()
    )

    non_failed = [t for t in history if t.status not in ("failed",)]
    spend_history = [t for t in non_failed if t.transaction_type != "deposit"] or non_failed
    amounts_rupees = [float(from_minor_units(t.amount_minor)) for t in spend_history]
    current_amount_rupees = float(from_minor_units(current_txn.amount_minor))

    has_sufficient_history = len(amounts_rupees) >= min_history

    if amounts_rupees:
        arr = np.array(amounts_rupees, dtype=np.float64)
        mean_amt = float(np.mean(arr))
        median_amt = float(np.median(arr))
        std_amt = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
        q1 = float(np.percentile(arr, 25))
        q3 = float(np.percentile(arr, 75))
        iqr = q3 - q1
        z_score = (current_amount_rupees - mean_amt) / std_amt if std_amt > 1e-6 else 0.0
    else:
        mean_amt = 0.0
        median_amt = 0.0
        std_amt = 0.0
        q1 = 0.0
        q3 = 0.0
        iqr = 0.0
        z_score = 0.0

    # Rolling averages via Pandas
    rolling_7d_avg = mean_amt
    rolling_30d_avg = mean_amt
    avg_daily_txns = 0.0
    active_days = 0
    if non_failed:
        df = pd.DataFrame(
            [
                {
                    "ts": _ensure_utc(t.transaction_timestamp),
                    "amount": float(from_minor_units(t.amount_minor)),
                    "category": t.merchant_category,
                    "device": t.device_identifier or "unknown",
                    "hour": _ensure_utc(t.transaction_timestamp).hour,
                }
                for t in non_failed
            ]
        )
        df_7d = df[df["ts"] >= (txn_time - timedelta(days=7))]
        df_30d = df[df["ts"] >= (txn_time - timedelta(days=30))]
        if not df_7d.empty:
            rolling_7d_avg = float(df_7d["amount"].mean())
        if not df_30d.empty:
            rolling_30d_avg = float(df_30d["amount"].mean())
        df["date"] = df["ts"].dt.date
        active_days = int(df["date"].nunique())
        if active_days > 0:
            avg_daily_txns = float(len(df) / max(active_days, 1))

        merchant_freq = df["category"].value_counts().to_dict()
        device_freq = df["device"].value_counts().to_dict()
        typical_hours = sorted(df["hour"].unique().tolist())
    else:
        merchant_freq = {}
        device_freq = {}
        typical_hours = []

    # Time-window counts
    txns_last_10m = [t for t in history if _ensure_utc(t.transaction_timestamp) >= txn_time - timedelta(minutes=10)]
    txns_last_15m = [t for t in history if _ensure_utc(t.transaction_timestamp) >= txn_time - timedelta(minutes=15)]
    txns_today = [t for t in history if _ensure_utc(t.transaction_timestamp).date() == txn_time.date()]
    failed_24h = [
        t for t in history
        if t.status == "failed" and _ensure_utc(t.transaction_timestamp) >= txn_time - timedelta(hours=24)
    ]

    # Geographic distance from trusted locations & last transaction
    trusted_locs = db.query(TrustedLocation).filter(TrustedLocation.customer_id == customer_id).all()
    min_trusted_distance_km: Optional[float] = None
    nearest_trusted_city: Optional[str] = None
    if current_txn.latitude is not None and current_txn.longitude is not None and trusted_locs:
        dists = [
            (haversine_km(current_txn.latitude, current_txn.longitude, loc.latitude, loc.longitude), loc.city)
            for loc in trusted_locs
        ]
        min_trusted_distance_km, nearest_trusted_city = min(dists, key=lambda x: x[0])

    prev_geo_txn: Optional[Transaction] = next(
        (t for t in non_failed if t.latitude is not None and t.longitude is not None), None
    )
    travel_distance_km: Optional[float] = None
    travel_elapsed_hours: Optional[float] = None
    travel_speed_kmh: Optional[float] = None
    if (
        prev_geo_txn is not None
        and current_txn.latitude is not None
        and current_txn.longitude is not None
    ):
        travel_distance_km = haversine_km(
            prev_geo_txn.latitude,
            prev_geo_txn.longitude,
            current_txn.latitude,
            current_txn.longitude,
        )
        elapsed_sec = max((txn_time - _ensure_utc(prev_geo_txn.transaction_timestamp)).total_seconds(), 1.0)
        travel_elapsed_hours = elapsed_sec / 3600.0
        travel_speed_kmh = travel_distance_km / travel_elapsed_hours

    known_devices = db.query(Device).filter(Device.customer_id == customer_id).all()
    trusted_device_ids = {d.device_identifier for d in known_devices if d.is_trusted}

    return {
        "history_count": len(non_failed),
        "has_sufficient_history": has_sufficient_history,
        "insufficient_data_note": (
            None
            if has_sufficient_history
            else f"Limited customer history ({len(non_failed)} prior transactions); statistical outlier rules require >= {min_history}."
        ),
        "current_amount": round(current_amount_rupees, 2),
        "mean_amount": round(mean_amt, 2),
        "median_amount": round(median_amt, 2),
        "std_amount": round(std_amt, 2),
        "q1_amount": round(q1, 2),
        "q3_amount": round(q3, 2),
        "iqr": round(iqr, 2),
        "z_score": round(z_score, 3),
        "rolling_7d_avg": round(rolling_7d_avg, 2),
        "rolling_30d_avg": round(rolling_30d_avg, 2),
        "active_days": active_days,
        "avg_daily_txns": round(avg_daily_txns, 2),
        "txns_today_count": len(txns_today),
        "txns_last_10m_count": len(txns_last_10m),
        "txns_last_15m_count": len(txns_last_15m),
        "failed_last_24h_count": len(failed_24h),
        "merchant_frequency": merchant_freq,
        "device_frequency": device_freq,
        "typical_hours": typical_hours,
        "trusted_device_ids": sorted(trusted_device_ids),
        "min_trusted_distance_km": round(min_trusted_distance_km, 2) if min_trusted_distance_km is not None else None,
        "nearest_trusted_city": nearest_trusted_city,
        "travel_distance_km": round(travel_distance_km, 2) if travel_distance_km is not None else None,
        "travel_elapsed_hours": round(travel_elapsed_hours, 4) if travel_elapsed_hours is not None else None,
        "travel_speed_kmh": round(travel_speed_kmh, 2) if travel_speed_kmh is not None else None,
        "previous_geo_city": prev_geo_txn.location_city if prev_geo_txn else None,
        "recent_txns": history[:10],
        "non_failed_history": non_failed,
    }
