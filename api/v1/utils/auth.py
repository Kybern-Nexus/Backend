from fastapi import HTTPException, Security, status
from fastapi.security import HTTPBearer
from jose import jwt, JWTError
from typing import Dict, Any
from pydantic import BaseModel
from .config import settings
from datetime import datetime

# Initialize HTTPBearer for extracting Authorization header
security = HTTPBearer()

class User(BaseModel):
    id: str
    email: str
    role: str
    # metadata: Dict[str, Any]


def decode_jwt(token: str) -> Dict[str, Any]:
    """
    Decodes a JWT and returns the payload.
    Raises HTTPException if the token is invalid or expired.
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.ALGORITHM])
        print(payload)
        # Check for expired token
        exp = payload.get("exp")
        if exp and datetime.fromtimestamp(exp) < datetime.now():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has expired."
            )
        
        # Check for required claims
        if not payload.get("sub") or not payload.get("email"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="JWT is missing required claims (sub, email)."
            )
        
        return payload
    
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token."
        )


def get_current_user(token: str = Security(security)) -> User:
    """
    Validates the current user based on the JWT token.
    Extracts user data and returns a User object.
    """
    if not token or not hasattr(token, "credentials") or not token.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid token."
        )

    try:
        decoded_token = decode_jwt(str(token.credentials))
        print(f"Decoded Token: {decoded_token}")
    except HTTPException as e:
        raise e  # Re-raise JWT errors for proper handling

    user_data = {
        "id": decoded_token.get("sub"),
        "email": decoded_token.get("email"),
        "role": decoded_token.get("user_metadata", {}).get("role"),
        "metadata": decoded_token.get("user_metadata", {}),
    }

    # Validate extracted user data
    if not user_data["id"] or not user_data["email"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incomplete user data in token."
        )

    if user_data["role"] not in ["merchant", "admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User role is not authorized."
        )

    return User(**user_data)
