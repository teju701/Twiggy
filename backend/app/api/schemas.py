from typing import Literal

from pydantic import BaseModel, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", max_length=120)
    address: str = Field(default="City Centre", max_length=255)
    city: str = Field(default="Bengaluru", max_length=64)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=0)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0)


class TokenResponse(BaseModel):
    token: str


class ProfileOut(BaseModel):
    user_id: str
    email: str
    name: str
    address: str
    city: str
    lat: float
    lng: float
    diet: DietType
    allergens: list[str]
    default_budget: int
    default_budget_paise: int


class AuthResponse(BaseModel):
    token: str
    profile: ProfileOut


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=64)
    diet: DietType | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, ge=0)


class CreateTokenRequest(BaseModel):
    label: str = Field(default="mcp-client", max_length=64)
