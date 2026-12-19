import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db as dbmod
from app.db import Base, get_db
from app.main import create_app


@pytest.fixture()
def client(monkeypatch, tmp_path):
    # A file database, one connection per thread: agent runs write from background threads, and
    # sharing one in-memory connection across threads can crash SQLite.
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    # Background workers (agent runs) open their own sessions: point them at the test DB.
    monkeypatch.setattr(dbmod, "SessionLocal", TestSession)
    app = create_app()
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        yield c
    engine.dispose()
