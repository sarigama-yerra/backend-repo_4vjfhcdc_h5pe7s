import os
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from datetime import datetime
from jose import jwt, JWTError
from passlib.context import CryptContext
from bson import ObjectId

from database import db, create_document, get_documents
from schemas import User as UserSchema, Kyc as KycSchema, Transaction as TxSchema, PaymentIntent as PaymentIntentSchema

APP_NAME = "RedRemit"
JWT_SECRET = os.getenv("JWT_SECRET", "devsecret")
JWT_ALG = "HS256"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

app = FastAPI(title=APP_NAME, version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Utility helpers
class TokenData(BaseModel):
    user_id: str


def create_token(user_id: str) -> str:
    payload = {"sub": user_id, "iat": int(datetime.utcnow().timestamp())}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def verify_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        sub = payload.get("sub")
        if not sub:
            raise HTTPException(status_code=401, detail="Invalid token")
        return TokenData(user_id=sub)
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


def get_user(user_id: str) -> Dict[str, Any]:
    user = db["user"].find_one({"_id": ObjectId(user_id)})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user["_id"] = str(user["_id"])
    return user


# Auth models
class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    phone: str
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None


# Public endpoints
@app.get("/")
async def root():
    return {"name": APP_NAME, "status": "ok"}


@app.get("/test")
async def test_database():
    from database import db
    status = {
        "backend": "running",
        "database": "connected" if db is not None else "unavailable",
        "collections": []
    }
    if db is not None:
        try:
            status["collections"] = db.list_collection_names()
        except Exception as e:
            status["database"] = f"error: {str(e)[:80]}"
    return status


# Authentication
@app.post("/api/auth/register")
async def register(payload: RegisterRequest):
    exists = db["user"].find_one({"email": payload.email.lower()})
    if exists:
        raise HTTPException(status_code=400, detail="Email already registered")
    password_hash = pwd_context.hash(payload.password)
    user_data = UserSchema(
        name=payload.name,
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=password_hash,
    )
    user_id = create_document("user", user_data)
    token = create_token(user_id)
    return {"token": token, "user": {"_id": user_id, "name": user_data.name, "email": user_data.email, "phone": user_data.phone}}


@app.post("/api/auth/login")
async def login(payload: LoginRequest):
    user = db["user"].find_one({"email": payload.email.lower()})
    if not user or not pwd_context.verify(payload.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_token(str(user["_id"]))
    user["_id"] = str(user["_id"]) 
    return {"token": token, "user": user}


# Auth dependency
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
security = HTTPBearer()


def require_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    token_data = verify_token(credentials.credentials)
    return get_user(token_data.user_id)


# Profile
@app.get("/api/user/me")
async def me(user=Depends(require_user)):
    return user


@app.put("/api/user/me")
async def update_profile(data: ProfileUpdate, user=Depends(require_user)):
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    if updates:
        db["user"].update_one({"_id": ObjectId(user["_id"])}, {"$set": updates})
    return {"ok": True}


# KYC upload (placeholder storage)
@app.post("/api/kyc/upload")
async def upload_kyc(doc_type: str = Form(...), file: UploadFile = File(...), user=Depends(require_user)):
    # In a real app, store the file in S3 or similar; here we simulate
    stored_name = f"{user['_id']}_{doc_type}_{file.filename}"
    record = KycSchema(
        user_id=user["_id"],
        doc_type=doc_type,  # type: ignore
        file_name=stored_name,
        file_url=f"/uploads/{stored_name}",
    )
    kyc_id = create_document("kyc", record)
    # Mark KYC pending
    db["user"].update_one({"_id": ObjectId(user["_id"])}, {"$set": {"kyc_status": "pending"}})
    return {"id": kyc_id, "status": "pending"}


# Payment placeholder endpoints
class CreateIntentRequest(BaseModel):
    amount: float
    currency: str
    provider: Optional[str] = "placeholder"


@app.post("/api/payments/create-intent")
async def create_payment_intent(payload: CreateIntentRequest, user=Depends(require_user)):
    client_secret = f"pi_{ObjectId()}_secret_{ObjectId()}"
    intent = PaymentIntentSchema(
        user_id=user["_id"],
        amount=payload.amount,
        currency=payload.currency,
        provider=payload.provider or "placeholder",
        client_secret=client_secret,
    )
    intent_id = create_document("paymentintent", intent)
    return {"id": intent_id, "client_secret": client_secret, "status": "requires_payment_method"}


# Services: Send Money, Airtime, School Fees, Electricity
class SendMoneyRequest(BaseModel):
    amount: float
    currency: str
    recipient_name: str
    recipient_country: str
    recipient_bank: Optional[str] = None
    recipient_account: Optional[str] = None
    note: Optional[str] = None


@app.post("/api/send-money")
async def send_money(payload: SendMoneyRequest, user=Depends(require_user)):
    fees = round(max(1.0, payload.amount * 0.02), 2)
    tx = TxSchema(
        user_id=user["_id"],
        type="send_money",
        amount=payload.amount,
        currency=payload.currency,
        fees=fees,
        details={
            "recipient_name": payload.recipient_name,
            "recipient_country": payload.recipient_country,
            "recipient_bank": payload.recipient_bank,
            "recipient_account": payload.recipient_account,
            "note": payload.note,
        },
    )
    tx_id = create_document("transaction", tx)
    return {"id": tx_id, "status": "processing", "fees": fees}


class AirtimeRequest(BaseModel):
    network: str
    phone: str
    amount: float
    currency: str


@app.post("/api/airtime")
async def buy_airtime(payload: AirtimeRequest, user=Depends(require_user)):
    fees = round(max(0.5, payload.amount * 0.015), 2)
    tx = TxSchema(
        user_id=user["_id"],
        type="airtime",
        amount=payload.amount,
        currency=payload.currency,
        fees=fees,
        details={"network": payload.network, "phone": payload.phone},
    )
    tx_id = create_document("transaction", tx)
    return {"id": tx_id, "status": "processing", "fees": fees}


class SchoolFeesRequest(BaseModel):
    school: str
    student_name: str
    student_id: str
    amount: float
    currency: str


@app.post("/api/school-fees")
async def pay_school_fees(payload: SchoolFeesRequest, user=Depends(require_user)):
    fees = round(max(1.0, payload.amount * 0.02), 2)
    tx = TxSchema(
        user_id=user["_id"],
        type="school_fees",
        amount=payload.amount,
        currency=payload.currency,
        fees=fees,
        details={"school": payload.school, "student_name": payload.student_name, "student_id": payload.student_id},
    )
    tx_id = create_document("transaction", tx)
    return {"id": tx_id, "status": "processing", "fees": fees}


class ElectricityRequest(BaseModel):
    meter_number: str
    amount: float
    currency: str


@app.post("/api/electricity")
async def pay_electricity(payload: ElectricityRequest, user=Depends(require_user)):
    fees = round(max(0.5, payload.amount * 0.015), 2)
    token = f"ZETDC-{ObjectId()}"
    tx = TxSchema(
        user_id=user["_id"],
        type="electricity",
        amount=payload.amount,
        currency=payload.currency,
        fees=fees,
        details={"meter_number": payload.meter_number, "token": token},
    )
    tx_id = create_document("transaction", tx)
    return {"id": tx_id, "status": "processing", "fees": fees, "token": token}


# Dashboard endpoints
@app.get("/api/dashboard/recent")
async def dashboard_recent(user=Depends(require_user)):
    txs = db["transaction"].find({"user_id": user["_id"]}).sort("created_at", -1).limit(10)
    items = []
    for t in txs:
        t["_id"] = str(t["_id"]) 
        items.append(t)
    return {"items": items}


# Admin endpoints (basic)
@app.get("/api/admin/users")
async def list_users(user=Depends(require_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    items = []
    for u in db["user"].find().limit(100):
        u["_id"] = str(u["_id"]) 
        items.append(u)
    return {"items": items}


@app.get("/api/admin/kyc")
async def review_kyc(user=Depends(require_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    items = []
    for k in db["kyc"].find().limit(100):
        k["_id"] = str(k["_id"]) 
        items.append(k)
    return {"items": items}


@app.post("/api/admin/kyc/{kyc_id}/status")
async def set_kyc_status(kyc_id: str, status: str, user=Depends(require_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    db["kyc"].update_one({"_id": ObjectId(kyc_id)}, {"$set": {"status": status}})
    return {"ok": True}


# Schema explorer endpoint for viewer
@app.get("/schema")
async def get_schema():
    from schemas import User, Kyc, Transaction, PaymentIntent
    return {
        "user": User.model_json_schema(),
        "kyc": Kyc.model_json_schema(),
        "transaction": Transaction.model_json_schema(),
        "paymentintent": PaymentIntent.model_json_schema(),
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
