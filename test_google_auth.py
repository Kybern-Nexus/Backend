#!/usr/bin/env python3
"""
Test script for Google OAuth authentication flow.
Requires: pip install requests
"""

import requests
import json
from urllib.parse import urlparse, parse_qs
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading
import time

# Configuration
BACKEND_URL = "http://localhost:8000"
CALLBACK_URL = "http://localhost:8888/callback"
CALLBACK_PORT = 8888

# Global variables to store callback data
callback_data = {}
server_ready = threading.Event()


class CallbackHandler(BaseHTTPRequestHandler):
    """HTTP handler to capture OAuth callback."""
    
    def do_GET(self):
        """Handle GET request from OAuth callback."""
        # Parse query parameters
        parsed_url = urlparse(self.path)
        query_params = parse_qs(parsed_url.query)
        
        # Extract tokens from callback
        global callback_data
        callback_data = {
            'access_token': query_params.get('access_token', [None])[0],
            'refresh_token': query_params.get('refresh_token', [None])[0],
            'token_type': query_params.get('token_type', [None])[0],
        }
        
        # Send response
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        
        if callback_data['access_token']:
            response = """
            <html>
            <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>✅ Authentication Successful!</h1>
            <p>You can now close this window and return to the terminal.</p>
            <details style="text-align: left; margin: 20px auto; width: 600px;">
            <summary>Token Details</summary>
            <pre>{}</pre>
            </details>
            </body>
            </html>
            """.format(json.dumps(callback_data, indent=2))
        else:
            response = """
            <html>
            <body style="font-family: Arial; text-align: center; padding: 50px; color: red;">
            <h1>❌ Authentication Failed!</h1>
            <p>Error details received from callback.</p>
            </body>
            </html>
            """
        
        self.wfile.write(response.encode())
        
        # Signal that we received the callback
        server_ready.set()
    
    def log_message(self, format, *args):
        """Suppress default logging."""
        pass


def run_callback_server():
    """Run local HTTP server to capture OAuth callback."""
    server = HTTPServer(('localhost', CALLBACK_PORT), CallbackHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()
    return server


def test_google_auth():
    """Test Google OAuth flow."""
    print("🔐 Testing Google OAuth Flow")
    print("=" * 50)
    
    # Step 1: Start callback server
    print("\n1️⃣  Starting callback server on http://localhost:8888...")
    server = run_callback_server()
    print("   ✅ Callback server ready")
    
    # Step 2: Get authorization URL
    print("\n2️⃣  Requesting authorization URL from backend...")
    try:
        response = requests.get(
            f"{BACKEND_URL}/api/v1/auth/google/login",
            allow_redirects=False
        )
        
        if response.status_code != 307 and response.status_code != 302:
            print(f"   ❌ Expected redirect, got {response.status_code}")
            return False
        
        auth_url = response.headers.get('location')
        if not auth_url:
            print("   ❌ No redirect URL found")
            return False
        
        print(f"   ✅ Got authorization URL")
        
    except Exception as e:
        print(f"   ❌ Error getting auth URL: {e}")
        return False
    
    # Step 3: Open browser for user to authenticate
    print("\n3️⃣  Opening browser for Google authentication...")
    print("   📝 Please complete the Google login in your browser")
    print("   ⏳ Waiting for callback...")
    
    try:
        webbrowser.open(auth_url)
    except Exception as e:
        print(f"   ⚠️  Could not open browser automatically: {e}")
        print(f"   📋 Please manually open this URL: {auth_url}")
    
    # Step 4: Wait for callback
    print("\n4️⃣  Waiting for OAuth callback (timeout in 2 minutes)...")
    
    if not server_ready.wait(timeout=120):
        print("   ❌ Timeout waiting for callback")
        server.shutdown()
        return False
    
    server.shutdown()
    
    # Step 5: Display results
    print("\n✅ OAuth callback received!")
    print("\n📋 Token Details:")
    print("=" * 50)
    
    if callback_data.get('access_token'):
        print(f"Access Token: {callback_data['access_token'][:50]}...")
        print(f"Refresh Token: {callback_data['refresh_token'][:50]}...")
        print(f"Token Type: {callback_data['token_type']}")
        print("=" * 50)
        
        # Step 6: Test with protected endpoint
        print("\n5️⃣  Testing access token with protected endpoint...")
        print("   (Assuming there's a protected endpoint at /api/v1/user/profile)")
        
        headers = {
            "Authorization": f"{callback_data['token_type']} {callback_data['access_token']}"
        }
        
        try:
            response = requests.get(
                f"{BACKEND_URL}/api/v1/user/profile",
                headers=headers
            )
            
            if response.status_code == 200:
                print("   ✅ Access token is valid!")
                print(f"   User data: {response.json()}")
            elif response.status_code == 401:
                print("   ⚠️  Access token rejected (401 Unauthorized)")
            else:
                print(f"   ℹ️  Got status code: {response.status_code}")
                
        except Exception as e:
            print(f"   ℹ️  Could not test protected endpoint: {e}")
        
        print("\n🎉 Google OAuth test completed successfully!")
        return True
    else:
        print("   ❌ No access token received")
        print(f"   Callback data: {callback_data}")
        return False


if __name__ == "__main__":
    try:
        success = test_google_auth()
        exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Test interrupted by user")
        exit(1)
