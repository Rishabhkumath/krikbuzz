from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(..., min_length=1, max_length=80)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        email = v.strip().lower()
        if "@" not in email or "." not in email.split("@", 1)[-1]:
            raise ValueError("Please provide a valid email address")
        return email

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        name = v.strip()
        if not name:
            raise ValueError("Name cannot be empty")
        return name


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class PredictionRequest(BaseModel):
    innings: int = Field(..., ge=1, le=2)
    over: int = Field(..., ge=1, le=50)
    bucket: Literal["0-5", "6-10", "11+"]


class ChatRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty")
        return cleaned


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=400)

    @field_validator("question")
    @classmethod
    def clean_question(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Question cannot be empty")
        return cleaned


class SimulateRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=60)
    outcome: Literal["auto", "0", "1", "2", "3", "4", "6", "wide", "noball", "bye", "legbye", "wicket"] = "auto"
    paused: bool | None = None
    reset_cycle: bool = False
