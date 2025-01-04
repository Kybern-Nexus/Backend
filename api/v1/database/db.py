#!/usr/bin/python3

import databases
from sqlalchemy import create_engine, MetaData
from ..utils.config import settings
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = settings.DATABASE_URL

database = databases.Database(DATABASE_URL)
metadata = MetaData()
Base = declarative_base()


# SQLAlchemy engine
# engine = create_engine(DATABASE_URL)
#
# # Session factory
# SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
#
# # Base for models
# Base = declarative_base()
# metadata = MetaData()
#
#
# # Dependency to get the database session
# def get_db():
#     db = SessionLocal()
#     try:
#         yield db
#     finally:
#         db.close()
