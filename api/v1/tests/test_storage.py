import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

@pytest.fixture
def mock_r2_client():
    with patch('api.v1.app.storage.resources.storage_resource.r2_client') as mock:
        yield mock

def test_upload_file(mock_r2_client):
    # Setup mock
    mock_r2_client.upload_file.return_value = {
        "file_name": "mocked_file.png",
        "url": "https://r2.example.com/mocked_file.png"
    }
    
    # Create a dummy file
    file_content = b"fake image content"
    files = {"file": ("test.png", file_content, "image/png")}
    
    response = client.post("/api/v1/storage/upload", files=files)
    
    assert response.status_code == 200
    assert response.json()["message"] == "File uploaded successfully"
    assert response.json()["data"]["file_name"].endswith(".png")
    assert "https://r2.example.com/" in response.json()["data"]["url"]
    
    # Verify mock was called
    mock_r2_client.upload_file.assert_called_once()

def test_delete_file(mock_r2_client):
    # Setup mock
    mock_r2_client.delete_file.return_value = True
    
    file_name = "test_file.png"
    response = client.delete(f"/api/v1/storage/delete/{file_name}")
    
    assert response.status_code == 200
    assert response.json()["message"] == f"File {file_name} deleted successfully"
    
    # Verify mock was called
    mock_r2_client.delete_file.assert_called_once_with(
        file_name, 
        bucket_type='product', 
        bucket_name=None, 
        folder=None
    )

def test_upload_file_error(mock_r2_client):
    # Setup mock to raise exception
    mock_r2_client.upload_file.side_effect = Exception("R2 upload failed")
    
    files = {"file": ("test.png", b"content", "image/png")}
    response = client.post("/api/v1/storage/upload", files=files)
    
    assert response.status_code == 500
    assert "Failed to upload file" in response.json()["detail"]
