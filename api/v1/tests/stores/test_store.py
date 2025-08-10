from uuid import uuid4
from fastapi.testclient import TestClient
from unittest.mock import MagicMock
import pytest

from api.v1.app.models.user_model import User
from api.v1.app.models.enums import RoleType

@pytest.fixture
def client(fastapi_app):
    return TestClient(fastapi_app)

def test_create_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    merchant_user_id = str(uuid4())
    
    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": merchant_user_id,
            "email": "merchant@example.com",
            "role": RoleType.merchant.value # Use .value for enum comparison
        }
    )

    # Mock existing store check
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.in_.return_value.execute.return_value = MagicMock(data=[])
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])

    # Mock the Supabase table insert for store creation
    mock_supabase_client.table.return_value.insert.return_value.execute.return_value = MagicMock(
        data=[{"id": str(uuid4()), "store_name": "Test Store", "owner_id": merchant_user_id}]
    )

    store_data = {
        "store_name": "Test Store",
        "description": "A test store description",
        "logo_url": "http://example.com/logo.png",
        "location": "Akure",
        "store_status": "active",
    }

    response = client.post("/api/v1/store/create", json=store_data, headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 201
    assert response.json()["data"]["store_name"] == "Test Store"

def test_create_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    buyer_user_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": buyer_user_id,
            "email": "buyer@example.com",
            "role": RoleType.buyer.value # Use .value for enum comparison
        }
    )

    store_data = {
        "store_name": "Forbidden Store",
        "description": "Should not be created",
        "logo_url": "http://example.com/logo.png",
        "location": "Akure",
        "store_status": "active",
    }

    response = client.post("/api/v1/store/create", json=store_data, headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not allowed to perform this operation"}

def test_create_store_as_admin_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    admin_user_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": admin_user_id,
            "email": "admin@example.com",
            "role": RoleType.admin.value # Use .value for enum comparison
        }
    )

    store_data = {
        "store_name": "Admin Store",
        "description": "Managed by admin",
        "logo_url": "http://example.com/logo.png",
        "location": "Akure",
        "store_status": "active",
    }

    response = client.post("/api/v1/store/create", json=store_data, headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not allowed to perform this operation"}

def test_update_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": merchant_user_id,
            "email": "merchant@example.com",
            "role": RoleType.merchant.value
        }
    )
    # Mock store existence check
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": store_id, "owner_id": merchant_user_id, "store_name": "Old Store"}]
    )
    # Mock store update
    mock_supabase_client.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": store_id, "owner_id": merchant_user_id, "store_name": "Updated Store"}]
    )

    update_data = {
        "store_name": "Updated Store",
    }

    response = client.patch(f"/api/v1/store/update/{store_id}", json=update_data, headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 200
    assert response.json()["data"]["store_name"] == "Updated Store"

def test_update_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    buyer_user_id = str(uuid4())
    store_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": buyer_user_id,
            "email": "buyer@example.com",
            "role": RoleType.buyer.value
        }
    )

    update_data = {
        "store_name": "Forbidden Update",
    }

    response = client.patch(f"/api/v1/store/update/{store_id}", json=update_data, headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not allowed to perform this operation"}

def test_get_user_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": merchant_user_id,
            "email": "merchant@example.com",
            "role": RoleType.merchant.value
        }
    )
    # Mock store retrieval
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.in_.return_value.execute.return_value = MagicMock(
        data=[{"id": store_id, "owner_id": merchant_user_id, "store_name": "My Merchant Store"}]
    )

    response = client.get("/api/v1/store/store", headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 200
    assert response.json()["data"]["store_name"] == "My Merchant Store"

def test_get_user_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    buyer_user_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": buyer_user_id,
            "email": "buyer@example.com",
            "role": RoleType.buyer.value
        }
    )

    response = client.get("/api/v1/store/store", headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not allowed to perform this operation"}

def test_delete_store_as_merchant(client: TestClient, mock_supabase_client: MagicMock):
    merchant_user_id = str(uuid4())
    store_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": merchant_user_id,
            "email": "merchant@example.com",
            "role": RoleType.merchant.value
        }
    )
    # Mock store existence check
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": store_id, "owner_id": merchant_user_id, "store_name": "Store to Delete"}]
    )
    # Mock store update (soft delete)
    mock_supabase_client.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": store_id, "store_status": "INACTIVE"}]
    )

    response = client.delete(f"/api/v1/store/delete/{store_id}", headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 200
    assert response.json() == {"message": "Store deleted (soft) successfully."}

def test_delete_store_as_buyer_forbidden(client: TestClient, mock_supabase_client: MagicMock):
    buyer_user_id = str(uuid4())
    store_id = str(uuid4())

    # Mock user authentication
    mock_supabase_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
        data={
            "id": buyer_user_id,
            "email": "buyer@example.com",
            "role": RoleType.buyer.value
        }
    )

    response = client.delete(f"/api/v1/store/delete/{store_id}", headers={"Authorization": "Bearer some_token"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not allowed to perform this operation"}
