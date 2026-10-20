import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Add the project root to the python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings

def update_users():
    """Update all users to have email_verified = True."""
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        users = db.query(User).all()
        for user in users:
            user.email_verified = True
        db.commit()
        print(f"Successfully updated {len(users)} users.")
    except Exception as e:
        db.rollback()
        print(f"An error occurred: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    update_users()
