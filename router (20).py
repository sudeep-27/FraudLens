import asyncio
import csv
import io
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, get_customer_for_user, require_roles
from app.core.exceptions import AppException
from app.core.security import decode_access_token, from_minor_units, safe_csv_cell
from app.models.auth import User
from app.models.customer import Account, Customer
from app.models.fraud import RiskAssessment, RuleEvaluation
from app.models.investigation import FraudAlert
from app.models.transaction import LedgerEntry, Transaction
from app.transactions.realtime import monitor_hub
from app.transactions.service import process_transaction, reverse_transaction_atomic

router = APIRouter(prefix="/transactions", tags=["Transactions"])


class CreateTransactionRequest(BaseModel):
    sender_account_id: str
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("50000000.00"))
    transaction_type: str = Field(
        pattern="^(upi_payment|bank_transfer|card_payment|atm_withdrawal|merchant_payment|deposit|online_payment)$"
    )
    payment_method: str = Field(default="upi", max_length=40)
    recipient_account_number: Optional[str] = Field(default=None, max_length=64)
    recipient_name: Optional[str] = Field(default=None, max_length=150)
    merchant_id: Optional[str] = None
    merchant_category: str = Field(default="general", max_length=80)
    location_city: Optional[str] = Field(default=None, max_length=100)
    location_country: str = Field(default="India", max_length=100)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    device_identifier: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class ReverseRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def _serialize_txn(t: Transaction, acct: Optional[Account] = None, cust: Optional[Customer] = None) -> dict:
    return {
        "id": t.id,
        "transaction_ref": t.transaction_ref,
        "customer_id": t.customer_id,
        "customer_name": cust.full_name if cust else None,
        "sender_account_id": t.sender_account_id,
        "sender_account_number": acct.account_number if acct else None,
        "recipient_account_id": t.recipient_account_id,
        "recipient_account_number": t.recipient_account_number,
        "recipient_name": t.recipient_name,
        "merchant_id": t.merchant_id,
        "amount": str(from_minor_units(t.amount_minor)),
        "currency": t.currency,
        "transaction_type": t.transaction_type,
        "payment_method": t.payment_method,
        "merchant_category": t.merchant_category,
        "transaction_timestamp": t.transaction_timestamp.isoformat(),
        "location_city": t.location_city,
        "location_country": t.location_country,
        "latitude": t.latitude,
        "longitude": t.longitude,
        "device_identifier": t.device_identifier,
        "ip_address": t.ip_address,
        "status": t.status,
        "risk_score": t.risk_score,
        "risk_level": t.risk_level,
        "triggered_rules_summary": t.triggered_rules_summary,
        "description": t.description,
        "failure_reason": t.failure_reason,
        "is_historical_import": t.is_historical_import,
        "is_simulated": t.is_simulated,
    }


@router.get("")
def list_transactions(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    risk_level: Optional[str] = None,
    transaction_type: Optional[str] = None,
    customer_id: Optional[str] = None,
    account_id: Optional[str] = None,
    min_amount: Optional[Decimal] = None,
    max_amount: Optional[Decimal] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    search: Optional[str] = None,
    sort_by: str = Query(default="transaction_timestamp", pattern="^(transaction_timestamp|amount_minor|risk_score|status)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Transaction)
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust:
            return {"total": 0, "page": page, "page_size": page_size, "items": []}
        q = q.filter(Transaction.customer_id == my_cust.id)
    else:
        if customer_id:
            q = q.filter(Transaction.customer_id == customer_id)

    if account_id:
        q = q.filter((Transaction.sender_account_id == account_id) | (Transaction.recipient_account_id == account_id))
    if status_filter:
        q = q.filter(Transaction.status == status_filter)
    if risk_level:
        q = q.filter(Transaction.risk_level == risk_level)
    if transaction_type:
        q = q.filter(Transaction.transaction_type == transaction_type)
    if min_amount is not None:
        q = q.filter(Transaction.amount_minor >= int(min_amount * 100))
    if max_amount is not None:
        q = q.filter(Transaction.amount_minor <= int(max_amount * 100))
    if date_from:
        q = q.filter(Transaction.transaction_timestamp >= date_from)
    if date_to:
        q = q.filter(Transaction.transaction_timestamp <= date_to)
    if search:
        like = f"%{search}%"
        q = q.filter(
            (Transaction.transaction_ref.ilike(like))
            | (Transaction.recipient_name.ilike(like))
            | (Transaction.recipient_account_number.ilike(like))
            | (Transaction.location_city.ilike(like))
            | (Transaction.description.ilike(like))
        )

    total = q.count()
    col = getattr(Transaction, sort_by)
    order_expr = desc(col) if sort_dir == "desc" else asc(col)
    items = q.order_by(order_expr).offset((page - 1) * page_size).limit(page_size).all()

    acct_ids = list({t.sender_account_id for t in items})
    cust_ids = list({t.customer_id for t in items})
    acct_map = {a.id: a for a in db.query(Account).filter(Account.id.in_(acct_ids)).all()} if acct_ids else {}
    cust_map = {c.id: c for c in db.query(Customer).filter(Customer.id.in_(cust_ids)).all()} if cust_ids else {}

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_txn(t, acct_map.get(t.sender_account_id), cust_map.get(t.customer_id)) for t in items],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def submit_transaction(
    body: CreateTransactionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    acct = db.query(Account).filter(Account.id == body.sender_account_id).first()
    if not acct:
        raise AppException(404, "Sender account not found", "ACCOUNT_NOT_FOUND")
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust or acct.customer_id != my_cust.id:
            raise AppException(403, "You can only submit transactions from your own accounts", "FORBIDDEN")

    res = process_transaction(
        db,
        actor_user=current_user,
        sender_account_id=body.sender_account_id,
        amount=body.amount,
        transaction_type=body.transaction_type,
        payment_method=body.payment_method,
        recipient_account_number=body.recipient_account_number,
        recipient_name=body.recipient_name,
        merchant_id=body.merchant_id,
        merchant_category=body.merchant_category,
        location_city=body.location_city,
        location_country=body.location_country,
        latitude=body.latitude,
        longitude=body.longitude,
        device_identifier=body.device_identifier,
        ip_address=request.client.host if request.client else None,
        description=body.description,
        idempotency_key=body.idempotency_key,
    )
    txn: Transaction = res["transaction"]
    cust = db.query(Customer).filter(Customer.id == txn.customer_id).first()
    alert: Optional[FraudAlert] = res.get("alert")
    return {
        "idempotent_replay": res["idempotent_replay"],
        "transaction": _serialize_txn(txn, acct, cust),
        "alert_id": alert.id if alert else None,
        "alert_code": alert.alert_code if alert else None,
    }


@router.get("/export/csv")
def export_transactions_csv(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    risk_level: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Transaction)
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        q = q.filter(Transaction.customer_id == (my_cust.id if my_cust else "none"))
    if status_filter:
        q = q.filter(Transaction.status == status_filter)
    if risk_level:
        q = q.filter(Transaction.risk_level == risk_level)
    rows = q.order_by(desc(Transaction.transaction_timestamp)).limit(2000).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Transaction Ref", "Amount", "Currency", "Type", "Payment Method",
        "Merchant Category", "Recipient", "Location", "Status", "Risk Score", "Risk Level", "Timestamp"
    ])
    for t in rows:
        writer.writerow([
            safe_csv_cell(t.transaction_ref),
            safe_csv_cell(from_minor_units(t.amount_minor)),
            safe_csv_cell(t.currency),
            safe_csv_cell(t.transaction_type),
            safe_csv_cell(t.payment_method),
            safe_csv_cell(t.merchant_category),
            safe_csv_cell(t.recipient_name or t.recipient_account_number or ""),
            safe_csv_cell(f"{t.location_city}, {t.location_country}"),
            safe_csv_cell(t.status),
            safe_csv_cell(t.risk_score),
            safe_csv_cell(t.risk_level),
            safe_csv_cell(t.transaction_timestamp.isoformat()),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=fraudlens_transactions.csv"},
    )


@router.get("/stream/sse")
async def stream_transactions_sse(token: str = Query(...)):
    """Server-Sent Events endpoint for real-time transaction monitoring."""
    try:
        payload = decode_access_token(token)
        if payload.get("role") not in ("admin", "fraud_analyst", "fraud_manager"):
            raise AppException(403, "Staff role required", "FORBIDDEN")
    except Exception:
        raise AppException(401, "Invalid token", "UNAUTHORIZED")

    queue = monitor_hub.register_sse()

    async def event_generator():
        try:
            yield "event: connected\ndata: {\"status\": \"connected\"}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: transaction\ndata: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield "event: ping\ndata: {}\n\n"
        finally:
            monitor_hub.unregister_sse(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.websocket("/stream/ws")
async def stream_transactions_ws(websocket: WebSocket, token: str = Query(...)):
    try:
        payload = decode_access_token(token)
        if payload.get("role") not in ("admin", "fraud_analyst", "fraud_manager"):
            await websocket.close(code=1008)
            return
    except Exception:
        await websocket.close(code=1008)
        return

    await monitor_hub.connect_ws(websocket)
    try:
        await websocket.send_json({"event": "connected", "status": "connected"})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        monitor_hub.disconnect_ws(websocket)


@router.get("/{transaction_id}")
def get_transaction_detail(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise AppException(404, "Transaction not found", "NOT_FOUND")
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust or txn.customer_id != my_cust.id:
            raise AppException(403, "Access denied to transaction", "FORBIDDEN")

    acct = db.query(Account).filter(Account.id == txn.sender_account_id).first()
    cust = db.query(Customer).filter(Customer.id == txn.customer_id).first()
    assessments = (
        db.query(RiskAssessment)
        .filter(RiskAssessment.transaction_id == txn.id)
        .order_by(desc(RiskAssessment.evaluated_at))
        .all()
    )
    latest_assessment = assessments[0] if assessments else None
    rule_evals = (
        db.query(RuleEvaluation)
        .filter(RuleEvaluation.risk_assessment_id == latest_assessment.id)
        .all()
        if latest_assessment
        else []
    )
    alert = db.query(FraudAlert).filter(FraudAlert.transaction_id == txn.id).first()
    ledger = db.query(LedgerEntry).filter(LedgerEntry.transaction_id == txn.id).all()

    previous_txns = (
        db.query(Transaction)
        .filter(Transaction.customer_id == txn.customer_id, Transaction.id != txn.id)
        .order_by(desc(Transaction.transaction_timestamp))
        .limit(8)
        .all()
    )

    data = _serialize_txn(txn, acct, cust)
    data["alert"] = (
        {"id": alert.id, "alert_code": alert.alert_code, "status": alert.status, "severity": alert.severity}
        if alert
        else None
    )
    data["latest_assessment"] = (
        {
            "id": latest_assessment.id,
            "risk_score": latest_assessment.risk_score,
            "risk_level": latest_assessment.risk_level,
            "recommended_action": latest_assessment.recommended_action,
            "explanation_summary": latest_assessment.explanation_summary,
            "explanation_details": latest_assessment.explanation_details,
            "statistical_baseline": latest_assessment.statistical_baseline,
            "category_contributions": latest_assessment.category_contributions,
            "rule_config_version": latest_assessment.rule_config_version,
            "evaluated_at": latest_assessment.evaluated_at.isoformat(),
        }
        if latest_assessment
        else None
    )
    data["assessment_history"] = [
        {
            "id": a.id,
            "risk_score": a.risk_score,
            "risk_level": a.risk_level,
            "is_recalculation": a.is_recalculation,
            "rule_config_version": a.rule_config_version,
            "evaluated_at": a.evaluated_at.isoformat(),
        }
        for a in assessments
    ]
    data["rule_evaluations"] = [
        {
            "rule_code": re.rule_code,
            "rule_name": re.rule_name,
            "rule_version": re.rule_version,
            "triggered": re.triggered,
            "raw_contribution": re.raw_contribution,
            "capped_contribution": re.capped_contribution,
            "severity": re.severity,
            "evidence": re.evidence,
        }
        for re in rule_evals
    ]
    data["ledger_entries"] = [
        {
            "id": le.id,
            "entry_type": le.entry_type,
            "amount": str(from_minor_units(le.amount_minor)),
            "balance_after": str(from_minor_units(le.balance_after_minor)),
            "description": le.description,
            "created_at": le.created_at.isoformat(),
        }
        for le in ledger
    ]
    data["previous_customer_transactions"] = [_serialize_txn(p, acct, cust) for p in previous_txns]
    return data


@router.get("/{transaction_id}/receipt")
def get_transaction_receipt(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise AppException(404, "Transaction not found", "NOT_FOUND")
    if current_user.role.name == "customer":
        my_cust = get_customer_for_user(db, current_user)
        if not my_cust or txn.customer_id != my_cust.id:
            raise AppException(403, "Access denied", "FORBIDDEN")
    acct = db.query(Account).filter(Account.id == txn.sender_account_id).first()
    cust = db.query(Customer).filter(Customer.id == txn.customer_id).first()
    return {
        "receipt_number": f"RCPT-{txn.transaction_ref}",
        "transaction_ref": txn.transaction_ref,
        "customer_name": cust.full_name if cust else "",
        "sender_account_number": acct.account_number if acct else "",
        "recipient_name": txn.recipient_name or txn.recipient_account_number or "Self / Merchant",
        "recipient_account_number": txn.recipient_account_number,
        "amount": str(from_minor_units(txn.amount_minor)),
        "currency": txn.currency,
        "transaction_type": txn.transaction_type,
        "payment_method": txn.payment_method,
        "status": txn.status,
        "timestamp": txn.transaction_timestamp.isoformat(),
        "location": f"{txn.location_city}, {txn.location_country}",
        "note": "Simulated financial transaction receipt generated by FraudLens.",
    }


@router.get("/{transaction_id}/graph")
def get_transaction_relationship_graph(
    transaction_id: str,
    min_amount: Optional[Decimal] = None,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_roles("admin", "fraud_analyst", "fraud_manager")),
):
    """Build dynamic relationship graph of accounts, recipients, merchants, devices, transactions, and alerts."""
    root_txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not root_txn:
        raise AppException(404, "Transaction not found", "NOT_FOUND")

    conditions = [Transaction.customer_id == root_txn.customer_id]
    if root_txn.device_identifier:
        conditions.append(Transaction.device_identifier == root_txn.device_identifier)
    if root_txn.recipient_account_number:
        conditions.append(Transaction.recipient_account_number == root_txn.recipient_account_number)

    related_q = db.query(Transaction).filter(or_(*conditions))
    if min_amount is not None:
        related_q = related_q.filter(Transaction.amount_minor >= int(min_amount * 100))

    txns = related_q.order_by(desc(Transaction.transaction_timestamp)).limit(25).all()
    if all(t.id != root_txn.id for t in txns):
        txns.insert(0, root_txn)

    nodes = {}
    edges = []

    def add_node(nid: str, ntype: str, label: str, meta: dict):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "type": ntype, "label": label, "data": meta}

    acct_ids = {t.sender_account_id for t in txns}
    accts = {a.id: a for a in db.query(Account).filter(Account.id.in_(acct_ids)).all()}
    txn_ids = [t.id for t in txns]
    alerts = {a.transaction_id: a for a in db.query(FraudAlert).filter(FraudAlert.transaction_id.in_(txn_ids)).all()}

    for t in txns:
        acct = accts.get(t.sender_account_id)
        acct_node_id = f"acct:{t.sender_account_id}"
        add_node(
            acct_node_id,
            "account",
            acct.account_number if acct else t.sender_account_id[:8],
            {"account_id": t.sender_account_id, "customer_id": t.customer_id},
        )

        txn_node_id = f"txn:{t.id}"
        add_node(
            txn_node_id,
            "transaction",
            f"{t.transaction_ref} ({t.currency} {from_minor_units(t.amount_minor)})",
            {
                "transaction_id": t.id,
                "risk_score": t.risk_score,
                "risk_level": t.risk_level,
                "status": t.status,
                "is_root": t.id == root_txn.id,
            },
        )
        edges.append({"id": f"e-{acct_node_id}-{txn_node_id}", "source": acct_node_id, "target": txn_node_id, "label": "initiated"})

        if t.recipient_account_number or t.recipient_name:
            rec_key = t.recipient_account_number or t.recipient_name
            rec_node_id = f"rec:{rec_key}"
            add_node(
                rec_node_id,
                "merchant" if t.merchant_id else "recipient",
                t.recipient_name or t.recipient_account_number,
                {"account_number": t.recipient_account_number, "category": t.merchant_category},
            )
            edges.append({"id": f"e-{txn_node_id}-{rec_node_id}", "source": txn_node_id, "target": rec_node_id, "label": "paid_to"})

        if t.device_identifier:
            dev_node_id = f"dev:{t.device_identifier}"
            add_node(dev_node_id, "device", t.device_identifier, {"device_identifier": t.device_identifier})
            edges.append({"id": f"e-{dev_node_id}-{txn_node_id}", "source": dev_node_id, "target": txn_node_id, "label": "used_device"})

        alert = alerts.get(t.id)
        if alert:
            alt_node_id = f"alt:{alert.id}"
            add_node(
                alt_node_id,
                "alert",
                f"{alert.alert_code} ({alert.severity})",
                {"alert_id": alert.id, "status": alert.status, "risk_score": alert.risk_score},
            )
            edges.append({"id": f"e-{txn_node_id}-{alt_node_id}", "source": txn_node_id, "target": alt_node_id, "label": "triggered_alert"})

    return {"root_transaction_id": root_txn.id, "nodes": list(nodes.values()), "edges": edges}


@router.post("/{transaction_id}/reverse")
def reverse_transaction_direct(
    transaction_id: str,
    body: ReverseRequest,
    db: Session = Depends(get_db),
    manager: User = Depends(require_roles("admin", "fraud_manager")),
):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise AppException(404, "Transaction not found", "NOT_FOUND")
    reverse_transaction_atomic(db, txn, manager, body.reason)
    db.commit()
    return {"message": "Transaction reversed", "transaction_id": txn.id, "status": txn.status}
