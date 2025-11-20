"""
Database Schemas for Fintech App

Each Pydantic model below maps to a MongoDB collection. The collection name is the lowercase
of the class name (e.g., User -> "user").
"""
from typing import Optional, Literal, Dict, Any, List
from pydantic import BaseModel, Field, EmailStr


class User(BaseModel):
    """
    Users collection schema
    Collection: "user"
    """
    name: str = Field(..., description="Full name")
    email: EmailStr = Field(..., description="Email address")
    phone: str = Field(..., description="E.164 formatted phone number")
    password_hash: str = Field(..., description="BCrypt password hash")
    role: Literal["user", "admin"] = Field("user", description="Access role")
    is_email_verified: bool = Field(False, description="Email verification status")
    is_phone_verified: bool = Field(False, description="Phone verification status")
    kyc_status: Literal["unsubmitted", "pending", "approved", "rejected"] = Field(
        "unsubmitted", description="KYC review state"
    )


class Kyc(BaseModel):
    """
    KYC documents
    Collection: "kyc"
    """
    user_id: str = Field(..., description="User ID (stringified ObjectId)")
    doc_type: Literal["id_card", "passport", "driver_license", "proof_of_residence"]
    file_name: str = Field(..., description="Stored filename")
    file_url: str = Field(..., description="Public or internal file path")
    status: Literal["pending", "approved", "rejected"] = Field("pending")
    notes: Optional[str] = None


class Transaction(BaseModel):
    """
    Generic transaction record for all services
    Collection: "transaction"
    """
    user_id: str = Field(..., description="User ID (stringified ObjectId)")
    type: Literal["send_money", "airtime", "school_fees", "electricity"]
    amount: float = Field(..., ge=0)
    currency: str = Field(..., description="ISO currency code (e.g., USD, ZAR, NGN)")
    status: Literal["initiated", "processing", "completed", "failed"] = Field("initiated")
    fees: float = Field(0, ge=0)
    details: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary metadata per type")


class PaymentIntent(BaseModel):
    """
    Placeholder for payment intents with Stripe/Flutterwave style API
    Collection: "paymentintent"
    """
    user_id: str
    amount: float
    currency: str
    provider: Literal["stripe", "flutterwave", "placeholder"] = "placeholder"
    status: Literal["requires_payment_method", "requires_confirmation", "succeeded", "canceled"] = "requires_payment_method"
    client_secret: str
