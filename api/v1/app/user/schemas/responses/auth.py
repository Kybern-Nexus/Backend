"""auth response schemas."""


from typing import Optional
from pydantic import BaseModel, ConfigDict, field_serializer
from api.v1.app.enums.enums import RoleType

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # <- replaces v1 orm_mode

    id: int
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: Optional[RoleType] = None  # or Optional[str]

    # If role is an Enum or relationship, serialize as its name/string
    @field_serializer("role", when_used="json")
    def serialize_role(self, v: Optional[RoleType]):
        if v is None:
            return None
        return v.name if hasattr(v, "name") else str(v)

class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class AuthResponse(BaseModel):
    user: UserOut
    tokens: TokenPair