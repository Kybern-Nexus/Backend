import pytest
from unittest.mock import MagicMock, patch
from main import app as fastapi_app_instance # Import the actual app here

@pytest.fixture(scope="session")
def fastapi_app():
    """Fixture to provide the FastAPI app instance for testing."""
    return fastapi_app_instance

@pytest.fixture(scope="function")
def mock_supabase_client():
    """Fixture to mock the Supabase client for testing."""
    with patch("api.v1.app.managers.auth_manager.supabase") as mock_auth_manager_supabase:
        with patch("api.v1.app.managers.user_manager.supabase") as mock_user_manager_supabase:
            with patch("api.v1.app.managers.store_manager.supabase") as mock_store_manager_supabase:
                with patch("api.v1.app.managers.product_manager.supabase") as mock_product_manager_supabase:
                    with patch("api.v1.app.managers.negotiation_manager.supabase") as mock_negotiation_manager_supabase:
                        with patch("api.v1.app.managers.notification_manager.supabase") as mock_notification_manager_supabase:
                            with patch("api.v1.app.managers.payment_manager.supabase") as mock_payment_manager_supabase:
                                with patch("api.v1.app.managers.wallet_manager.supabase") as mock_wallet_manager_supabase:
                                    with patch("api.v1.app.managers.anonymous_user.supabase") as mock_anonymous_user_supabase:
                                        with patch("api.v1.utils.auth2.service_client") as mock_auth2_service_client:
                                            with patch("api.v1.app.managers.auth_manager.service_client") as mock_auth_manager_service_client:
                                                with patch("api.v1.app.admin.managers.auth.admin_auth_client") as mock_admin_auth_client:

                                                    # Create a single mock object that can be configured for all patched instances
                                                    mock_client = MagicMock()

                                                    # Assign the same mock_client to all patched supabase instances
                                                    mock_auth_manager_supabase.return_value = mock_client
                                                    mock_user_manager_supabase.return_value = mock_client
                                                    mock_store_manager_supabase.return_value = mock_client
                                                    mock_product_manager_supabase.return_value = mock_client
                                                    mock_negotiation_manager_supabase.return_value = mock_client
                                                    mock_notification_manager_supabase.return_value = mock_client
                                                    mock_payment_manager_supabase.return_value = mock_client
                                                    mock_wallet_manager_supabase.return_value = mock_client
                                                    mock_anonymous_user_supabase.return_value = mock_client
                                                    mock_auth2_service_client.return_value = mock_client
                                                    mock_auth_manager_service_client.return_value = mock_client
                                                    mock_admin_auth_client.return_value = mock_client

                                                    yield mock_client