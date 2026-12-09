"""Pydantic v2 schemas for user authentication, OTP flow, registration, and admin portal."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.services.validators import (
    normalize_and_validate_otp,
    normalize_and_validate_whatsapp,
)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=256)


class LdapUserProfile(BaseModel):
    username: str
    name: Optional[str] = None
    email: Optional[str] = None
    designation: Optional[str] = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: LdapUserProfile


class SendOtpRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    designation: str = Field(..., min_length=2, max_length=150)
    whatsapp_number: str = Field(..., min_length=1, max_length=20)

    @field_validator("name", "designation")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Must be at least 2 characters.")
        return cleaned

    @field_validator("whatsapp_number")
    @classmethod
    def validate_whatsapp(cls, value: str) -> str:
        return normalize_and_validate_whatsapp(value)


class VerifyOtpRequest(BaseModel):
    whatsapp_number: str = Field(..., min_length=1, max_length=20)
    otp: str = Field(..., min_length=1, max_length=10)

    @field_validator("whatsapp_number")
    @classmethod
    def validate_whatsapp(cls, value: str) -> str:
        return normalize_and_validate_whatsapp(value)

    @field_validator("otp")
    @classmethod
    def validate_otp(cls, value: str) -> str:
        return normalize_and_validate_otp(value)


class ResetOtpRequest(BaseModel):
    whatsapp_number: str = Field(..., min_length=1, max_length=20)
    name: Optional[str] = Field(default=None, max_length=150)
    email: Optional[EmailStr] = None
    designation: Optional[str] = Field(default=None, max_length=150)

    @field_validator("whatsapp_number")
    @classmethod
    def validate_whatsapp(cls, value: str) -> str:
        return normalize_and_validate_whatsapp(value)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    designation: str = Field(..., min_length=2, max_length=150)
    whatsapp_number: str = Field(..., min_length=1, max_length=20)

    @field_validator("name", "designation")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Must be at least 2 characters.")
        return cleaned

    @field_validator("whatsapp_number")
    @classmethod
    def validate_whatsapp(cls, value: str) -> str:
        return normalize_and_validate_whatsapp(value)


class AttemptStatusResponse(BaseModel):
    ldap_username: str
    whatsapp_number: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    designation: Optional[str] = None
    otp_attempt_count: int = 0
    otp_max_attempts: int = 3
    reset_attempt_count: int = 0
    reset_max_attempts: int = 3
    is_blocked: bool = False
    blocked_reason: Optional[str] = None
    otp_active: bool = False
    otp_verified: bool = False
    expires_in_seconds: int = 0
    already_registered: bool = False
    registration_status: Optional[str] = None
    message: Optional[str] = None


class RegisterResponse(BaseModel):
    status: str
    message: str
    registration_id: int
    registration_status: str


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=256)


class AdminProfile(BaseModel):
    id: int
    username: str
    full_name: str


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: AdminProfile


class DashboardStatsResponse(BaseModel):
    total_registered_users: int
    total_verified_users: int
    blocked_users: int
    pending_registrations: int


class RegistrationRecordOut(BaseModel):
    id: int
    ldap_username: str
    name: str
    email: str
    designation: str
    whatsapp_number: str
    registration_status: str
    is_verified: bool
    verified_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RegistrationsListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[RegistrationRecordOut]


class BlockedUserOut(BaseModel):
    id: int
    ldap_username: str
    name: Optional[str] = None
    email: Optional[str] = None
    designation: Optional[str] = None
    whatsapp_number: str
    otp_attempt_count: int
    reset_attempt_count: int
    is_blocked: bool
    blocked_reason: Optional[str] = None
    blocked_at: Optional[datetime] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class BlockedUsersListResponse(BaseModel):
    total: int
    items: List[BlockedUserOut]


class AuditLogOut(BaseModel):
    id: int
    admin_id: Optional[int] = None
    admin_username: str
    action: str
    target_user: Optional[str] = None
    description: str
    ip_address: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogsListResponse(BaseModel):
    total: int
    items: List[AuditLogOut]
