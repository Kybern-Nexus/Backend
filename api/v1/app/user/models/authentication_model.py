"""authentication model."""

from pydantic import BaseModel, EmailStr


class EmailInput(BaseModel):
    """email output class."""

    email: EmailStr
