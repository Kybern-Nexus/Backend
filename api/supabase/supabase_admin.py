import os
from supabase import create_client
from supabase.lib.client_options import ClientOptions
from unittest.mock import MagicMock

from .supabase_client import service_key, url

# Initialize admin client conditionally - use mocks for testing
if os.getenv("TEST_MODE") == "true":
    # Use mock client for testing
    supabase = MagicMock()
    admin_auth_client = MagicMock()
else:
    # Real client for production
    supabase = create_client(url, service_key, options=ClientOptions(auto_refresh_token=False, persist_session=False,))
    # Access auth admin api
    admin_auth_client = supabase.auth.admin
