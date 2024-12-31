from Backend.api.v1.app.resources.dependencies import get_current_user
from Backend.api.v1.database.db import get_db
import pytest  # type: ignore
from fastapi.testclient import TestClient
from unittest.mock import MagicMock
from sqlalchemy.orm import Session
from uuid import uuid4
from .....main import app
from ...app.models.user_model import User, RoleType
from ...app.models.store import Store, StoreStatus

client = TestClient(app)

# Mock fixtures
@pytest.fixture
def mock_db():
    db = MagicMock(spec=Session)
    return db

@pytest.fixture
def mock_current_user_merchant():
    return User(id=uuid4(), email="merchant@example.com", role=RoleType.merchant)

@pytest.fixture
def mock_current_user_admin():
    return User(id=uuid4(), email="admin@example.com", role=RoleType.admin)

@pytest.fixture
def mock_current_user_buyer():
    return User(id=uuid4(), email="buyer@example.com", role=RoleType.buyer)

# Cleanup overrides
@pytest.fixture(autouse=True)
def cleanup_overrides():
    yield
    app.dependency_overrides = {}

# Test unauthorized access
def test_create_store_unauthorized():
    response = client.post("/api/store/create", json={})
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}

# Test access for merchant
def test_create_store_as_merchant(mock_db, mock_current_user_merchant):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: mock_current_user_merchant

    store_data = {
        "store_name": "Test Store",
        "description": "A test store description",
        "logo_url": "http://example.com/logo.png",
        "store_status": "active",
    }

    mock_db.add.return_value = None
    mock_db.commit.return_value = None

    response = client.post("/api/store/create", json=store_data)
    assert response.status_code == 201
    assert response.json()["store_name"] == "Test Store"

# Test access for admin
def test_create_store_as_admin(mock_db, mock_current_user_admin):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: mock_current_user_admin

    store_data = {
        "store_name": "Admin Store",
        "description": "Managed by admin",
        "logo_url": "http://example.com/logo.png",
        "store_status": "active",
    }

    mock_db.add.return_value = None
    mock_db.commit.return_value = None

    response = client.post("/api/store/create", json=store_data)
    assert response.status_code == 201
    assert response.json()["store_name"] == "Admin Store"

# Test forbidden access for buyer
def test_create_store_as_buyer_forbidden(mock_db, mock_current_user_buyer):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: mock_current_user_buyer

    store_data = {
        "store_name": "Forbidden Store",
        "description": "Should not be created",
        "logo_url": "http://example.com/logo.png",
        "store_status": "active",
    }

    response = client.post("/api/store/create", json=store_data)
    assert response.status_code == 403
    assert response.json() == {"detail": "You do not have the required permissions."}