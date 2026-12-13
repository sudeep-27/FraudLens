import csv
import io
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.router import CITY_COORDS
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.exceptions import AppException
from app.core.security import safe_csv_cell, sanitize_text, to_minor_units
from app.fraud_detection.engine import evaluate_transaction_risk
from app.models.auth import User
from app.models.customer import Account, Customer
from app.models.system import ImportBatch, ImportError
from app.models.transaction import LedgerEntry, Transaction
from app.transactions.service import _create_alert_if_needed, _next_txn_ref

router = APIRouter(prefix="/imports", tags=["CSV Imports"])

REQUIRED_TXN_COLUMNS = ["account_number", "amount", "transaction_type", "location_city"]


@router.get("/template")
def download_csv_template(
    import_type: str = "transactions",
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    buf = io.StringIO()
    w = csv.writer(buf)
    if import_type == "opening_balances":
        w.writerow(["account_number", "opening_balance", "currency", "notes"])
        w.writerow(["FL-10000001", "150000.00", "INR", "Opening balance adjustment"])
    else:
        w.writerow([
            "account_number", "amount", "transaction_type", "payment_method",
            "merchant_category", "recipient_account_number", "recipient_name",
            "location_city", "location_country", "device_identifier", "timestamp", "description"
        ])
        w.writerow([
            "FL-10000001", "12500.00", "merchant_payment", "card",
            "retail", "MCH-00001", "Metro Mart",
            "Mumbai", "India", "DEV-AARAV-01", "2026-12-10T11:30:00Z", "Monthly groceries"
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=fraudlens_{import_type}_template.csv"},
    )


@router.post("/preview")
async def preview_csv(
    file: UploadFile = File(...),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppException(400, "CSV file must be UTF-8 encoded", "INVALID_ENCODING")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AppException(400, "CSV file has no header columns", "EMPTY_CSV")
    rows = []
    for idx, row in enumerate(reader):
        if idx >= 10:
            break
        rows.append(row)
    return {"columns": list(reader.fieldnames), "preview_rows": rows, "required_columns": REQUIRED_TXN_COLUMNS}


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_csv_dataset(
    request: Request,
    file: UploadFile = File(...),
    import_type: str = Form(default="transactions"),
    column_mapping: str = Form(default="{}"),
    run_fraud_evaluation: bool = Form(default=True),
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles("admin", "fraud_manager")),
):
    if not (file.filename or "").lower().endswith(".csv"):
        raise AppException(400, "Only .csv files are accepted", "INVALID_FILE_TYPE")

    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppException(400, "CSV must be UTF-8 encoded", "INVALID_ENCODING")

    try:
        mapping: dict = json.loads(column_mapping) if column_mapping else {}
    except json.JSONDecodeError:
        raise AppException(400, "Invalid column_mapping JSON", "INVALID_MAPPING")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AppException(400, "Malformed CSV: missing headers", "MALFORMED_CSV")

    batch = ImportBatch(
        file_name=sanitize_text(file.filename) or "dataset.csv",
        uploaded_by=staff.id,
        import_type=import_type,
        column_mapping=mapping,
        status="processing",
    )
    db.add(batch)
    db.flush()

    total_rows = 0
    imported_rows = 0
    duplicate_rows = 0
    error_rows = 0
    flagged_rows = 0
    seen_signatures = set()

    for idx, raw_row in enumerate(reader, start=2):
        total_rows += 1
        row = {mapping.get(k, k): v for k, v in raw_row.items() if k is not None}

        if import_type == "opening_balances":
            acct_num = (row.get("account_number") or "").strip()
            bal_str = (row.get("opening_balance") or "").strip()
            acct = db.query(Account).filter(Account.account_number == acct_num).first()
            if not acct:
                error_rows += 1
                db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Account '{acct_num}' not found"))
                continue
            try:
                bal_dec = Decimal(bal_str)
                if bal_dec < 0:
                    raise InvalidOperation()
            except (InvalidOperation, ValueError):
                error_rows += 1
                db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Invalid opening_balance '{bal_str}'"))
                continue

            minor = to_minor_units(bal_dec)
            acct.balance_minor = minor
            acct.available_balance_minor = minor
            imported_rows += 1
            continue

        # Standard historical transaction dataset import (does NOT mutate live balances)
        acct_num = (row.get("account_number") or "").strip()
        amt_str = (row.get("amount") or "").strip()
        txn_type = (row.get("transaction_type") or "merchant_payment").strip().lower()
        city = (row.get("location_city") or "Mumbai").strip()

        acct = db.query(Account).filter(Account.account_number == acct_num).first()
        if not acct:
            error_rows += 1
            db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Unknown account_number '{acct_num}'"))
            continue

        try:
            amt_dec = Decimal(amt_str)
            if amt_dec <= 0:
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            error_rows += 1
            db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Invalid amount '{amt_str}'"))
            continue

        valid_types = {"upi_payment", "bank_transfer", "card_payment", "atm_withdrawal", "merchant_payment", "deposit", "online_payment"}
        if txn_type not in valid_types:
            error_rows += 1
            db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Unsupported transaction_type '{txn_type}'"))
            continue

        ts_str = (row.get("timestamp") or "").strip()
        ts = datetime.now(timezone.utc)
        if ts_str:
            try:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
            except ValueError:
                error_rows += 1
                db.add(ImportError(batch_id=batch.id, row_number=idx, raw_data=raw_row, error_message=f"Invalid ISO timestamp '{ts_str}'"))
                continue

        sig = (acct_num, str(amt_dec), txn_type, (row.get("recipient_account_number") or "").strip(), ts.isoformat())
        if sig in seen_signatures:
            duplicate_rows += 1
            continue
        seen_signatures.add(sig)

        coords = CITY_COORDS.get(city.lower(), (19.0760, 72.8777))
        cust = db.query(Customer).filter(Customer.id == acct.customer_id).first()
        txn = Transaction(
            transaction_ref=_next_txn_ref(db, ts.year),
            customer_id=acct.customer_id,
            sender_account_id=acct.id,
            recipient_account_number=sanitize_text(row.get("recipient_account_number")),
            recipient_name=sanitize_text(row.get("recipient_name")),
            amount_minor=to_minor_units(amt_dec),
            currency=acct.currency,
            transaction_type=txn_type,
            payment_method=sanitize_text(row.get("payment_method")) or "card",
            merchant_category=(row.get("merchant_category") or "general").strip().lower(),
            transaction_timestamp=ts,
            location_city=sanitize_text(city) or "Mumbai",
            location_country=sanitize_text(row.get("location_country")) or "India",
            latitude=coords[0],
            longitude=coords[1],
            device_identifier=sanitize_text(row.get("device_identifier")),
            status="completed",
            description=sanitize_text(row.get("description")) or "Historical CSV import",
            is_historical_import=True,
            import_batch_id=batch.id,
            synthetic_label=(row.get("synthetic_label") or "").strip().lower() or None,
        )
        db.add(txn)
        db.flush()

        if run_fraud_evaluation and cust:
            assessment = evaluate_transaction_risk(db, txn, acct, cust, None)
            if assessment.risk_level != "low":
                flagged_rows += 1
                _create_alert_if_needed(
                    db, txn, assessment.risk_score, assessment.risk_level, txn.triggered_rules_summary
                )
        imported_rows += 1

    batch.total_rows = total_rows
    batch.imported_rows = imported_rows
    batch.duplicate_rows = duplicate_rows
    batch.error_rows = error_rows
    batch.flagged_rows = flagged_rows
    batch.status = "completed"

    record_audit_log(
        db,
        action="DATASET_IMPORTED",
        resource_type="import_batch",
        resource_id=batch.id,
        user_id=staff.id,
        user_email=staff.email,
        updated_values={
            "file_name": batch.file_name,
            "import_type": import_type,
            "imported_rows": imported_rows,
            "error_rows": error_rows,
            "flagged_rows": flagged_rows,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(batch)
    return {
        "id": batch.id,
        "file_name": batch.file_name,
        "import_type": batch.import_type,
        "total_rows": batch.total_rows,
        "imported_rows": batch.imported_rows,
        "duplicate_rows": batch.duplicate_rows,
        "error_rows": batch.error_rows,
        "flagged_rows": batch.flagged_rows,
        "status": batch.status,
    }


@router.get("")
def list_import_batches(
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    batches = db.query(ImportBatch).order_by(desc(ImportBatch.created_at)).limit(50).all()
    return [
        {
            "id": b.id,
            "file_name": b.file_name,
            "import_type": b.import_type,
            "total_rows": b.total_rows,
            "imported_rows": b.imported_rows,
            "duplicate_rows": b.duplicate_rows,
            "error_rows": b.error_rows,
            "flagged_rows": b.flagged_rows,
            "status": b.status,
            "created_at": b.created_at.isoformat(),
        }
        for b in batches
    ]


@router.get("/{batch_id}/errors/csv")
def download_import_errors_csv(
    batch_id: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    errors = db.query(ImportError).filter(ImportError.batch_id == batch_id).order_by(ImportError.row_number).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Row Number", "Error Message", "Raw Data"])
    for e in errors:
        w.writerow([e.row_number, safe_csv_cell(e.error_message), safe_csv_cell(json.dumps(e.raw_data))])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=import_errors_{batch_id[:8]}.csv"},
    )
