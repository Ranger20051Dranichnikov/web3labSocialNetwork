from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime

# --- Пользователи ---
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserUpdate(BaseModel):
    bio: Optional[str] = None
    email: Optional[EmailStr] = None

class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    bio: Optional[str]

    last_seen: Optional[datetime] = None

    class Config:
        from_attributes = True

# --- Посты ---
class PostCreate(BaseModel):
    title: str
    content: str

class PostResponse(BaseModel):
    id: int
    title: str
    content: str
    created_at: datetime
    author_id: int
    likes_count: int

    class Config:
        from_attributes = True

# --- Токены (для авторизации) ---
class Token(BaseModel):
    access_token: str
    token_type: str