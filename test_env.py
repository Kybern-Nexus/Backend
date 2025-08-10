#!/usr/bin/env python3
"""
Test Environment Setup
Sets up environment variables for testing before any modules are imported
"""
import os
import sys

def setup_test_env():
    """Set up test environment variables"""
    os.environ.update({
        'JWT_SECRET': 'test-secret-key-for-testing-only-very-long-key',
        'ALGORITHM': 'HS256', 
        'JWT_ALGORITHM': 'HS256',
        'DATABASE_URL': 'sqlite:///./test.db',
        'REDIS_URL': 'redis://localhost:6379',
        'SUPABASE_URL': 'https://test.supabase.co',
        'SUPABASE_ANON_KEY': 'test-anon-key-' + 'x' * 50,  # Must be long enough
        'SUPABASE_SERVICE_ROLE_KEY': 'test-service-key-' + 'x' * 50,  # Must be long enough
        'TEST_MODE': 'true',
        'DB_PORT': '5432',
        'DB_USER': 'test',
        'DB_PASSWORD': 'test',
        'DB_HOST': 'localhost',
        'DB_NAME': 'test',
        'REDIS_CLOUD_PASSWORD': 'test',
        'REDIS_CLOUD_HOST': 'localhost',
        'PAYSTACK_SECRET_KEY': 'test-key'
    })

if __name__ == "__main__":
    setup_test_env()
    # Now run pytest with the environment set up
    import subprocess
    sys.exit(subprocess.call([sys.executable, '-m', 'pytest'] + sys.argv[1:]))
