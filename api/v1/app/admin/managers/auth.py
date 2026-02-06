from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from ..models.admin_model import User as AdminUser
from api.v1.utils.decorators import service_handler
from api.v1.utils.jwt_handler import create_access_token
import logging

logger = logging.getLogger(__name__)
pwd_context = CryptContext(schemes=["bcrypt", "argon2"], deprecated="auto")

class AdminAuthManager:
    @staticmethod
    @service_handler("Register Admin User")
    async def create_user(user_data: dict, db: Session):
        """register a new admin."""
        existing_user = db.query(AdminUser).filter(AdminUser.email == user_data["email"]).first()
        if existing_user:
            raise HTTPException(status_code=400, detail="Admin with this email already exists.")
        
        hashed_password = pwd_context.hash(user_data["password"])
        new_admin = AdminUser(
            first_name=user_data["first_name"],
            last_name=user_data["last_name"],
            email=user_data["email"],
            password=hashed_password,
            location=user_data["location"],
            phone=user_data["phone"],
            role=user_data.get("role", "admin"),
            photo_url=user_data.get("photo_url")
        )
        db.add(new_admin)
        db.commit()
        db.refresh(new_admin)
        return new_admin

    @staticmethod
    @service_handler("Admin Login")
    async def login(login_data: dict, db: Session):
        """admin login."""
        admin = db.query(AdminUser).filter(AdminUser.email == login_data["email"]).first()
        if not admin or not pwd_context.verify(login_data["password"], admin.password):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        
        if hasattr(admin, 'is_active') and not admin.is_active:
             raise HTTPException(status_code=403, detail="Your account has been suspended. Please contact support.")
        
        access_token = create_access_token(data={"sub": str(admin.id), "role": admin.role.value})
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "admin": {
                "id": str(admin.id),
                "email": admin.email,
                "first_name": admin.first_name,
                "last_name": admin.last_name,
                "role": admin.role.value
            }
        }

    @staticmethod
    @service_handler("Get Admin by ID")
    async def get_user_by_id(_id, db: Session):
        admin = db.query(AdminUser).filter(AdminUser.id == _id).first()
        if not admin:
            raise HTTPException(status_code=404, detail="Admin user not found.")
        return admin

    @staticmethod
    @service_handler("Get All Admins")
    async def get_all_users(db: Session):
        return db.query(AdminUser).all()

    @staticmethod
    @service_handler("Delete Admin")
    async def delete_user(user_id, db: Session):
        admin = db.query(AdminUser).filter(AdminUser.id == user_id).first()
        if not admin:
            raise HTTPException(status_code=404, detail="Admin user not found.")
        db.delete(admin)
        db.commit()
        return {"message": "Admin user deleted successfully."}

    @staticmethod
    @service_handler("Update Admin Profile")
    async def update_a_user_by_id(_id, user_data: dict, db: Session):
        admin = db.query(AdminUser).filter(AdminUser.id == _id).first()
        if not admin:
            raise HTTPException(status_code=404, detail="Admin user not found.")
        
        for key, value in user_data.items():
            if value is not None:
                setattr(admin, key, value)
        
        db.commit()
        db.refresh(admin)
        return admin
