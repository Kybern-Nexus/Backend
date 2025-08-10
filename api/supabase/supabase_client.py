import os
from dotenv import load_dotenv
from supabase import create_client, Client
from unittest.mock import MagicMock

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY")

url: str = SUPABASE_URL
key: str = SUPABASE_KEY
service_key: str = SUPABASE_SERVICE_KEY

# Initialize clients conditionally - use mocks for testing
if os.getenv("TEST_MODE") == "true":
    # Use mock clients for testing
    supabase: Client = MagicMock()
    service_client: Client = MagicMock()
else:
    # Real clients for production
    supabase: Client = create_client(url, key)
    service_client: Client = create_client(url, service_key)
