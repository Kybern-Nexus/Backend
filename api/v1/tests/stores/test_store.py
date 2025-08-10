from uuid import uuid4
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
import pytest
from starlette.requests import Request

from api.v1.app.models.user_model import User
from api.v1.app.models.enums import RoleType

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def create_mock_user_override(user: User):
    """Helper function to create a dependency override that sets user in request state"""
    def get_mock_user(request: Request):
        request.state.user = user
        return user
    return get_mock_user

def test_create_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    merchant_user_id = str(uuid4())
    
    # Create a mock merchant user
    merchant_user = User(
        id=merchant_user_id,
        email="merchant@example.com",
        role=RoleType.merchant,
        first_name="Test",
        last_name="Merchant"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(merchant_user)
    
    try:
        with patch("api.v1.app.managers.store_manager.StoreManager.create_store") as mock_create_store:
            mock_create_store.return_value = {"data": {"store_name": "Test Store", "id": str(uuid4())}}
            
            store_data = {
                "store_name": "Test Store",
                "description": "A test store description",
                "logo_url": "http://example.com/logo.png",
                "location": "Akure",
                "store_status": "active",
            }

            response = client.post("/api/v1/store/create", json=store_data)
            assert response.status_code == 201
            assert response.json()["data"]["store_name"] == "Test Store"
    finally:
        app.dependency_overrides.clear()

def test_create_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    buyer_user_id = str(uuid4())
    
    # Create a mock buyer user
    buyer_user = User(
        id=buyer_user_id,
        email="buyer@example.com",
        role=RoleType.buyer,
        first_name="Test",
        last_name="Buyer"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(buyer_user)
    
    try:
        store_data = {
            "store_name": "Forbidden Store",
            "description": "Should not be created",
            "logo_url": "http://example.com/logo.png",
            "location": "Akure",
            "store_status": "active",
        }

        response = client.post("/api/v1/store/create", json=store_data)
        assert response.status_code == 403
        assert response.json() == {"detail": "You are not allowed to perform this operation"}
    finally:
        app.dependency_overrides.clear()

def test_create_store_as_admin_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    admin_user_id = str(uuid4())
    
    # Create a mock admin user
    admin_user = User(
        id=admin_user_id,
        email="admin@example.com",
        role=RoleType.admin,
        first_name="Test",
        last_name="Admin"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(admin_user)
    
    try:
        store_data = {
            "store_name": "Admin Store",
            "description": "Managed by admin",
            "logo_url": "http://example.com/logo.png",
            "location": "Akure",
            "store_status": "active",
        }

        response = client.post("/api/v1/store/create", json=store_data)
        assert response.status_code == 403
        assert response.json() == {"detail": "You are not allowed to perform this operation"}
    finally:
        app.dependency_overrides.clear()

def test_update_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())
    
    # Create a mock merchant user
    merchant_user = User(
        id=merchant_user_id,
        email="merchant@example.com",
        role=RoleType.merchant,
        first_name="Test",
        last_name="Merchant"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(merchant_user)
    
    try:
        with patch("api.v1.app.managers.store_manager.StoreManager.update_store") as mock_update_store:
            mock_update_store.return_value = {"data": {"store_name": "Updated Store", "id": store_id}}
            
            update_data = {
                "store_name": "Updated Store",
            }

            response = client.patch(f"/api/v1/store/update/{store_id}", json=update_data)
            assert response.status_code == 200
            assert response.json()["data"]["store_name"] == "Updated Store"
    finally:
        app.dependency_overrides.clear()

def test_update_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    buyer_user_id = str(uuid4())
    store_id = str(uuid4())
    
    # Create a mock buyer user
    buyer_user = User(
        id=buyer_user_id,
        email="buyer@example.com",
        role=RoleType.buyer,
        first_name="Test",
        last_name="Buyer"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(buyer_user)
    
    try:
        update_data = {
            "store_name": "Forbidden Update",
        }

        response = client.patch(f"/api/v1/store/update/{store_id}", json=update_data)
        assert response.status_code == 403
        assert response.json() == {"detail": "You are not allowed to perform this operation"}
    finally:
        app.dependency_overrides.clear()

def test_get_user_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())
    
    # Create a mock merchant user
    merchant_user = User(
        id=merchant_user_id,
        email="merchant@example.com",
        role=RoleType.merchant,
        first_name="Test",
        last_name="Merchant"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(merchant_user)
    
    try:
        with patch("api.v1.app.managers.store_manager.StoreManager.get_store") as mock_get_store:
            mock_get_store.return_value = {"data": {"store_name": "My Merchant Store", "id": store_id}}
            
            response = client.get("/api/v1/store/store")
            assert response.status_code == 200
            assert response.json()["data"]["store_name"] == "My Merchant Store"
    finally:
        app.dependency_overrides.clear()

def test_get_user_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    buyer_user_id = str(uuid4())
    
    # Create a mock buyer user
    buyer_user = User(
        id=buyer_user_id,
        email="buyer@example.com",
        role=RoleType.buyer,
        first_name="Test",
        last_name="Buyer"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(buyer_user)
    
    try:
        response = client.get("/api/v1/store/store")
        assert response.status_code == 403
        assert response.json() == {"detail": "You are not allowed to perform this operation"}
    finally:
        app.dependency_overrides.clear()

def test_delete_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())
    
    # Create a mock merchant user
    merchant_user = User(
        id=merchant_user_id,
        email="merchant@example.com",
        role=RoleType.merchant,
        first_name="Test",
        last_name="Merchant"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(merchant_user)
    
    try:
        with patch("api.v1.app.managers.store_manager.StoreManager.delete_store") as mock_delete_store:
            mock_delete_store.return_value = {"message": "Store deleted (soft) successfully."}
            
            response = client.delete(f"/api/v1/store/delete/{store_id}")
            assert response.status_code == 200
            assert response.json() == {"message": "Store deleted (soft) successfully."}
    finally:
        app.dependency_overrides.clear()

def test_delete_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    from api.v1.utils.auth2 import oauth2_schema
    from main import app
    
    buyer_user_id = str(uuid4())
    store_id = str(uuid4())
    
    # Create a mock buyer user
    buyer_user = User(
        id=buyer_user_id,
        email="buyer@example.com",
        role=RoleType.buyer,
        first_name="Test",
        last_name="Buyer"
    )
    
    # Override the dependency
    app.dependency_overrides[oauth2_schema] = create_mock_user_override(buyer_user)
    
    try:
        response = client.delete(f"/api/v1/store/delete/{store_id}")
        assert response.status_code == 403
        assert response.json() == {"detail": "You are not allowed to perform this operation"}
    finally:
        app.dependency_overrides.clear()
