import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.bootstrap import ensure_bootstrap_data
from app.core.database import Base, get_db
from app.core.middleware import auth_rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models.auth import Role, User


@pytest.fixture(scope="session")
def test_engine(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("db") / "test_fraudlens.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _rec):
        c = dbapi_conn.cursor()
        c.execute("PRAGMA foreign_keys=ON")
        c.close()

    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_engine):
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    db = SessionTesting()
    ensure_bootstrap_data(db)
    yield db
    db.close()


@pytest.fixture()
def client(db_session):
    auth_rate_limiter.reset()

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def staff_tokens(client, db_session):
    roles = {r.name: r for r in db_session.query(Role).all()}
    staff_specs = [
        ("admin_test@fraudlens.local", "Admin Test", "admin", "AdminPass123!"),
        ("analyst_test@fraudlens.local", "Analyst Test", "fraud_analyst", "AnalystPass123!"),
        ("manager_test@fraudlens.local", "Manager Test", "fraud_manager", "ManagerPass123!"),
    ]
    for email, name, role_name, pwd in staff_specs:
        if not db_session.query(User).filter(User.email == email).first():
            db_session.add(
                User(
                    email=email,
                    full_name=name,
                    password_hash=hash_password(pwd),
                    role_id=roles[role_name].id,
                    is_active=True,
                )
            )
    db_session.commit()

    tokens = {}
    for email, _name, role_name, pwd in staff_specs:
        res = client.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        assert res.status_code == 200
        tokens[role_name] = res.json()["access_token"]
    return tokens


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
