from fastapi import Depends, status, HTTPException
from sqlalchemy.orm import Session
from ..database.db import get_db


def add_user(new_user, db: Session):
    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        return new_user

    except Exception as ex:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ex),
        )
