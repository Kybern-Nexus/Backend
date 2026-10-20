from fastapi import APIRouter, Depends, status
from pydantic import EmailStr
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from ..schemas.requests.admin import AdminRegister, AdminSignIn, AdminUpdateProfile
from ..managers.auth import AdminAuthManager

router = APIRouter(prefix="/api/v1/admin/auth", tags=["Admin Endpoints"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_admin(user_data: AdminRegister, db: Session = Depends(get_db)):
    """Register a new admin user."""
    return await AdminAuthManager.create_user(user_data.model_dump(), db)


@router.post("/login")
async def login_admin(login_data: AdminSignIn, db: Session = Depends(get_db)):
    """Admin login and token generation."""
    return await AdminAuthManager.login(login_data.model_dump(), db)


@router.put("/user/{user_id}")
async def update_user(
    user_id: str, 
    user_data_to_update: AdminUpdateProfile, 
    db: Session = Depends(get_db)
):
    """Update admin profile."""
    return await AdminAuthManager.update_a_user_by_id(user_id, user_data_to_update.model_dump(exclude_unset=True), db)


@router.delete("/user/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: str, db: Session = Depends(get_db)):
    """Delete an admin user."""
    return await AdminAuthManager.delete_user(user_id, db)


@router.get("/user/{user_id}")
async def get_user_by_id(user_id: str, db: Session = Depends(get_db)):
    """Get admin user by ID."""
    return await AdminAuthManager.get_user_by_id(_id=user_id, db=db)


@router.get("/users")
async def get_all_users(db: Session = Depends(get_db)):
    """List all admin users."""
    return await AdminAuthManager.get_all_users(db)
