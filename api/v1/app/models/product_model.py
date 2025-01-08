#!/usr/bin/python3


import uuid
from datetime import datetime

from sqlalchemy import Column, String, Text, ForeignKey, DateTime, Enum, Index, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from .enums import ProductStatus
from ...database.db import Base


class Product(Base):
    pass
