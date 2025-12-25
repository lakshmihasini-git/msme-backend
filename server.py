from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, UploadFile, File
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr, ConfigDict
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone, timedelta
import jwt
import bcrypt
import random

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'msme-credit-access-secret-key-2024')
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

app = FastAPI(title="MSME Credit Access System API")
api_router = APIRouter(prefix="/api")
security = HTTPBearer()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ============== MODELS ==============

class UserBase(BaseModel):
    email: EmailStr
    name: str
    phone: str
    role: str  # msme, nbfc, dfu

class UserCreate(UserBase):
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    email: str
    name: str
    phone: str
    role: str
    created_at: str

class TokenResponse(BaseModel):
    token: str
    user: UserResponse

# MSME Models
class MSMEProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    business_name: str
    business_type: str  # manufacturing, trading, services
    sector: str
    aadhaar_number: str
    pan_number: str
    gst_number: Optional[str] = None
    annual_turnover: float
    employee_count: int
    district: str
    address: str
    bank_name: str
    account_number: str
    ifsc_code: str
    documents: List[str] = []
    kyc_verified: bool = False
    risk_score: Optional[float] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class MSMEProfileCreate(BaseModel):
    business_name: str
    business_type: str
    sector: str
    aadhaar_number: str
    pan_number: str
    gst_number: Optional[str] = None
    annual_turnover: float
    employee_count: int
    district: str
    address: str
    bank_name: str
    account_number: str
    ifsc_code: str

# LEG Models
class LEGMember(BaseModel):
    user_id: str
    name: str
    is_committee_member: bool = False
    joined_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class LEG(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    district: str
    description: str
    members: List[LEGMember] = []
    credit_committee: List[str] = []  # user_ids
    status: str = "pending"  # pending, approved, rejected
    bylaws: Optional[str] = None
    created_by: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    approved_at: Optional[str] = None

class LEGCreate(BaseModel):
    name: str
    district: str
    description: str
    bylaws: Optional[str] = None

# Credit Application Models
class CreditApplication(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    applicant_id: str
    applicant_type: str  # individual, leg
    leg_id: Optional[str] = None
    amount: float
    tenure_months: int
    purpose: str
    documents: List[str] = []
    risk_score: float = 0.0
    selected_nbfcs: List[str] = []
    status: str = "submitted"  # submitted, under_review, approved, rejected, disbursed
    district: str
    sector: str
    nbfc_responses: List[Dict[str, Any]] = []
    committee_approval: Optional[Dict[str, Any]] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class CreditApplicationCreate(BaseModel):
    amount: float
    tenure_months: int
    purpose: str
    selected_nbfcs: List[str] = []
    leg_id: Optional[str] = None

# NBFC Models
class LoanProduct(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    min_amount: float
    max_amount: float
    interest_rate: float
    tenure_min: int
    tenure_max: int
    sectors: List[str]
    processing_fee: float
    description: str

class NBFCProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    company_name: str
    registration_number: str
    license_number: str
    headquarters: str
    districts_served: List[str]
    min_loan_amount: float
    max_loan_amount: float
    interest_rate_min: float
    interest_rate_max: float
    sectors_focus: List[str]
    loan_products: List[LoanProduct] = []
    documents: List[str] = []
    verified: bool = False
    total_disbursed: float = 0.0
    active_loans: int = 0
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class NBFCProfileCreate(BaseModel):
    company_name: str
    registration_number: str
    license_number: str
    headquarters: str
    districts_served: List[str]
    min_loan_amount: float
    max_loan_amount: float
    interest_rate_min: float
    interest_rate_max: float
    sectors_focus: List[str]

class LoanProductCreate(BaseModel):
    name: str
    min_amount: float
    max_amount: float
    interest_rate: float
    tenure_min: int
    tenure_max: int
    sectors: List[str]
    processing_fee: float
    description: str

# DFU Models
class DistrictConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    district: str
    threshold_x: float  # Credit threshold for individual vs group
    review_period_days: int
    max_leg_size: int = 50
    min_leg_size: int = 4
    created_by: str
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class DistrictConfigCreate(BaseModel):
    district: str
    threshold_x: float
    review_period_days: int
    max_leg_size: int = 50
    min_leg_size: int = 4

# Notification Model
class Notification(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    title: str
    message: str
    type: str  # info, success, warning, error
    read: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

# Message Model
class Message(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    sender_id: str
    receiver_id: str
    application_id: Optional[str] = None
    content: str
    read: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class MessageCreate(BaseModel):
    receiver_id: str
    application_id: Optional[str] = None
    content: str

# Loan Model
class Loan(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    application_id: str
    borrower_id: str
    nbfc_id: str
    amount: float
    interest_rate: float
    tenure_months: int
    emi_amount: float
    disbursed_at: str
    status: str = "active"  # active, closed, defaulted
    payments: List[Dict[str, Any]] = []
    next_emi_date: str
    outstanding_amount: float

# NBFC Application Response
class NBFCResponse(BaseModel):
    nbfc_id: str
    status: str  # pending, approved, rejected, counter_offer
    interest_rate: Optional[float] = None
    processing_fee: Optional[float] = None
    comments: Optional[str] = None
    counter_offer_amount: Optional[float] = None
    responded_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

# Fraud Alert
class FraudAlert(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: str  # duplicate_application, suspicious_pattern, document_mismatch
    entity_type: str  # msme, leg, application
    entity_id: str
    description: str
    severity: str  # low, medium, high
    status: str = "open"  # open, investigating, resolved, false_positive
    district: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

# ============== AUTH HELPERS ==============

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_token(user_id: str, role: str) -> str:
    payload = {
        "user_id": user_id,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user = await db.users.find_one({"id": payload["user_id"]}, {"_id": 0})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

def calculate_risk_score(amount: float, business_type: str, documents_count: int, is_group: bool) -> float:
    """Simple mock risk scoring algorithm"""
    base_score = 50.0
    
    # Amount factor
    if amount < 100000:
        base_score += 20
    elif amount < 500000:
        base_score += 10
    elif amount > 1000000:
        base_score -= 10
    
    # Business type factor
    if business_type in ["manufacturing", "services"]:
        base_score += 10
    
    # Documents factor
    base_score += min(documents_count * 5, 15)
    
    # Group factor
    if is_group:
        base_score += 10
    
    return min(max(base_score, 0), 100)

# ============== AUTH ROUTES ==============

@api_router.post("/auth/register", response_model=TokenResponse)
async def register(user: UserCreate):
    existing = await db.users.find_one({"email": user.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user_id = str(uuid.uuid4())
    user_doc = {
        "id": user_id,
        "email": user.email,
        "name": user.name,
        "phone": user.phone,
        "role": user.role,
        "password": hash_password(user.password),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.users.insert_one(user_doc)
    
    token = create_token(user_id, user.role)
    user_response = UserResponse(
        id=user_id,
        email=user.email,
        name=user.name,
        phone=user.phone,
        role=user.role,
        created_at=user_doc["created_at"]
    )
    
    return TokenResponse(token=token, user=user_response)

@api_router.post("/auth/login", response_model=TokenResponse)
async def login(credentials: UserLogin):
    user = await db.users.find_one({"email": credentials.email}, {"_id": 0})
    if not user or not verify_password(credentials.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_token(user["id"], user["role"])
    user_response = UserResponse(
        id=user["id"],
        email=user["email"],
        name=user["name"],
        phone=user["phone"],
        role=user["role"],
        created_at=user["created_at"]
    )
    
    return TokenResponse(token=token, user=user_response)

@api_router.get("/auth/me", response_model=UserResponse)
async def get_me(user: dict = Depends(get_current_user)):
    return UserResponse(**user)

# ============== MSME ROUTES ==============

@api_router.post("/msme/profile", response_model=dict)
async def create_msme_profile(profile: MSMEProfileCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "msme":
        raise HTTPException(status_code=403, detail="Only MSMEs can create MSME profiles")
    
    existing = await db.msme_profiles.find_one({"user_id": user["id"]})
    if existing:
        raise HTTPException(status_code=400, detail="Profile already exists")
    
    profile_doc = MSMEProfile(
        user_id=user["id"],
        **profile.model_dump(),
        risk_score=calculate_risk_score(profile.annual_turnover, profile.business_type, 0, False)
    )
    await db.msme_profiles.insert_one(profile_doc.model_dump())
    
    return {"message": "Profile created successfully", "profile_id": profile_doc.id}

@api_router.get("/msme/profile", response_model=dict)
async def get_msme_profile(user: dict = Depends(get_current_user)):
    profile = await db.msme_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@api_router.get("/msme/profiles", response_model=List[dict])
async def get_all_msme_profiles(user: dict = Depends(get_current_user)):
    if user["role"] not in ["nbfc", "dfu"]:
        raise HTTPException(status_code=403, detail="Access denied")
    profiles = await db.msme_profiles.find({}, {"_id": 0}).to_list(1000)
    return profiles

@api_router.get("/msme/dashboard", response_model=dict)
async def get_msme_dashboard(user: dict = Depends(get_current_user)):
    if user["role"] != "msme":
        raise HTTPException(status_code=403, detail="Access denied")
    
    profile = await db.msme_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    applications = await db.applications.find({"applicant_id": user["id"]}, {"_id": 0}).to_list(100)
    loans = await db.loans.find({"borrower_id": user["id"]}, {"_id": 0}).to_list(100)
    legs = await db.legs.find({"members.user_id": user["id"]}, {"_id": 0}).to_list(100)
    notifications = await db.notifications.find({"user_id": user["id"], "read": False}, {"_id": 0}).to_list(10)
    
    return {
        "profile": profile,
        "applications": applications,
        "loans": loans,
        "legs": legs,
        "notifications": notifications,
        "stats": {
            "total_applications": len(applications),
            "approved_applications": len([a for a in applications if a["status"] == "approved"]),
            "active_loans": len([l for l in loans if l["status"] == "active"]),
            "total_borrowed": sum(l["amount"] for l in loans if l["status"] == "active")
        }
    }

# ============== LEG ROUTES ==============

@api_router.post("/leg", response_model=dict)
async def create_leg(leg: LEGCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "msme":
        raise HTTPException(status_code=403, detail="Only MSMEs can create LEGs")
    
    leg_doc = LEG(
        **leg.model_dump(),
        created_by=user["id"],
        members=[LEGMember(user_id=user["id"], name=user["name"], is_committee_member=True)]
    )
    await db.legs.insert_one(leg_doc.model_dump())
    
    return {"message": "LEG created successfully", "leg_id": leg_doc.id}

@api_router.get("/leg", response_model=List[dict])
async def get_legs(user: dict = Depends(get_current_user)):
    if user["role"] == "msme":
        legs = await db.legs.find({"members.user_id": user["id"]}, {"_id": 0}).to_list(100)
    else:
        legs = await db.legs.find({}, {"_id": 0}).to_list(1000)
    return legs

@api_router.get("/leg/{leg_id}", response_model=dict)
async def get_leg(leg_id: str, user: dict = Depends(get_current_user)):
    leg = await db.legs.find_one({"id": leg_id}, {"_id": 0})
    if not leg:
        raise HTTPException(status_code=404, detail="LEG not found")
    return leg

@api_router.post("/leg/{leg_id}/members", response_model=dict)
async def add_leg_member(leg_id: str, member_email: str, user: dict = Depends(get_current_user)):
    leg = await db.legs.find_one({"id": leg_id})
    if not leg:
        raise HTTPException(status_code=404, detail="LEG not found")
    
    if leg["created_by"] != user["id"]:
        raise HTTPException(status_code=403, detail="Only LEG creator can add members")
    
    member_user = await db.users.find_one({"email": member_email}, {"_id": 0})
    if not member_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    new_member = LEGMember(user_id=member_user["id"], name=member_user["name"])
    await db.legs.update_one(
        {"id": leg_id},
        {"$push": {"members": new_member.model_dump()}}
    )
    
    return {"message": "Member added successfully"}

@api_router.post("/leg/{leg_id}/committee", response_model=dict)
async def set_credit_committee(leg_id: str, committee_ids: List[str], user: dict = Depends(get_current_user)):
    leg = await db.legs.find_one({"id": leg_id})
    if not leg:
        raise HTTPException(status_code=404, detail="LEG not found")
    
    if len(committee_ids) < 3 or len(committee_ids) > 5:
        raise HTTPException(status_code=400, detail="Committee must have 3-5 members")
    
    await db.legs.update_one(
        {"id": leg_id},
        {"$set": {"credit_committee": committee_ids}}
    )
    
    # Update committee member flags
    for member in leg["members"]:
        is_committee = member["user_id"] in committee_ids
        await db.legs.update_one(
            {"id": leg_id, "members.user_id": member["user_id"]},
            {"$set": {"members.$.is_committee_member": is_committee}}
        )
    
    return {"message": "Credit committee updated"}

@api_router.put("/leg/{leg_id}/status", response_model=dict)
async def update_leg_status(leg_id: str, status: str, user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Only DFU can approve/reject LEGs")
    
    update_data = {"status": status}
    if status == "approved":
        update_data["approved_at"] = datetime.now(timezone.utc).isoformat()
    
    await db.legs.update_one({"id": leg_id}, {"$set": update_data})
    
    # Create notification for LEG creator
    leg = await db.legs.find_one({"id": leg_id}, {"_id": 0})
    notification = Notification(
        user_id=leg["created_by"],
        title=f"LEG {status.capitalize()}",
        message=f"Your LEG '{leg['name']}' has been {status}",
        type="success" if status == "approved" else "warning"
    )
    await db.notifications.insert_one(notification.model_dump())
    
    return {"message": f"LEG status updated to {status}"}

# ============== CREDIT APPLICATION ROUTES ==============

@api_router.post("/applications", response_model=dict)
async def create_application(application: CreditApplicationCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "msme":
        raise HTTPException(status_code=403, detail="Only MSMEs can create applications")
    
    profile = await db.msme_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    if not profile:
        raise HTTPException(status_code=400, detail="Please complete your profile first")
    
    # Check if group application is required
    district_config = await db.district_configs.find_one({"district": profile["district"]}, {"_id": 0})
    threshold_x = district_config["threshold_x"] if district_config else 500000
    
    applicant_type = "individual"
    if application.amount > threshold_x:
        if not application.leg_id:
            raise HTTPException(
                status_code=400, 
                detail=f"Amount exceeds threshold ₹{threshold_x}. Group application through LEG required."
            )
        applicant_type = "leg"
    
    risk_score = calculate_risk_score(
        application.amount, 
        profile["business_type"], 
        len(profile.get("documents", [])),
        applicant_type == "leg"
    )
    
    app_doc = CreditApplication(
        applicant_id=user["id"],
        applicant_type=applicant_type,
        leg_id=application.leg_id,
        amount=application.amount,
        tenure_months=application.tenure_months,
        purpose=application.purpose,
        selected_nbfcs=application.selected_nbfcs,
        risk_score=risk_score,
        district=profile["district"],
        sector=profile["sector"]
    )
    await db.applications.insert_one(app_doc.model_dump())
    
    # Create notifications for selected NBFCs
    for nbfc_id in application.selected_nbfcs:
        nbfc_user = await db.nbfc_profiles.find_one({"id": nbfc_id}, {"_id": 0})
        if nbfc_user:
            notification = Notification(
                user_id=nbfc_user["user_id"],
                title="New Loan Application",
                message=f"New application for ₹{application.amount} from {profile['business_name']}",
                type="info"
            )
            await db.notifications.insert_one(notification.model_dump())
    
    return {"message": "Application submitted successfully", "application_id": app_doc.id}

@api_router.get("/applications", response_model=List[dict])
async def get_applications(
    status: Optional[str] = None,
    district: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    query = {}
    
    if user["role"] == "msme":
        query["applicant_id"] = user["id"]
    elif user["role"] == "nbfc":
        nbfc_profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
        if nbfc_profile:
            query["$or"] = [
                {"selected_nbfcs": nbfc_profile["id"]},
                {"district": {"$in": nbfc_profile.get("districts_served", [])}}
            ]
    
    if status:
        query["status"] = status
    if district and user["role"] != "msme":
        query["district"] = district
    
    applications = await db.applications.find(query, {"_id": 0}).to_list(1000)
    
    # Enrich with applicant details
    for app in applications:
        profile = await db.msme_profiles.find_one({"user_id": app["applicant_id"]}, {"_id": 0})
        if profile:
            app["applicant_name"] = profile["business_name"]
            app["applicant_details"] = profile
    
    return applications

@api_router.get("/applications/{app_id}", response_model=dict)
async def get_application(app_id: str, user: dict = Depends(get_current_user)):
    application = await db.applications.find_one({"id": app_id}, {"_id": 0})
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    
    # Get applicant profile
    profile = await db.msme_profiles.find_one({"user_id": application["applicant_id"]}, {"_id": 0})
    application["applicant_profile"] = profile
    
    # Get LEG details if group application
    if application.get("leg_id"):
        leg = await db.legs.find_one({"id": application["leg_id"]}, {"_id": 0})
        application["leg_details"] = leg
    
    return application

@api_router.post("/applications/{app_id}/respond", response_model=dict)
async def respond_to_application(app_id: str, response: NBFCResponse, user: dict = Depends(get_current_user)):
    if user["role"] != "nbfc":
        raise HTTPException(status_code=403, detail="Only NBFCs can respond to applications")
    
    nbfc_profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    if not nbfc_profile:
        raise HTTPException(status_code=400, detail="NBFC profile not found")
    
    response_doc = response.model_dump()
    response_doc["nbfc_id"] = nbfc_profile["id"]
    response_doc["nbfc_name"] = nbfc_profile["company_name"]
    
    await db.applications.update_one(
        {"id": app_id},
        {
            "$push": {"nbfc_responses": response_doc},
            "$set": {"status": "under_review", "updated_at": datetime.now(timezone.utc).isoformat()}
        }
    )
    
    # Notify applicant
    application = await db.applications.find_one({"id": app_id}, {"_id": 0})
    notification = Notification(
        user_id=application["applicant_id"],
        title=f"NBFC Response Received",
        message=f"{nbfc_profile['company_name']} has responded to your application",
        type="info"
    )
    await db.notifications.insert_one(notification.model_dump())
    
    return {"message": "Response submitted successfully"}

@api_router.put("/applications/{app_id}/status", response_model=dict)
async def update_application_status(app_id: str, new_status: str, user: dict = Depends(get_current_user)):
    allowed_statuses = ["submitted", "under_review", "approved", "rejected", "disbursed"]
    if new_status not in allowed_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Allowed: {allowed_statuses}")
    
    await db.applications.update_one(
        {"id": app_id},
        {"$set": {"status": new_status, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    application = await db.applications.find_one({"id": app_id}, {"_id": 0})
    
    # Create loan if disbursed
    if new_status == "disbursed" and user["role"] == "nbfc":
        nbfc_profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
        emi = (application["amount"] * (1 + nbfc_profile["interest_rate_min"]/100)) / application["tenure_months"]
        
        loan = Loan(
            application_id=app_id,
            borrower_id=application["applicant_id"],
            nbfc_id=nbfc_profile["id"],
            amount=application["amount"],
            interest_rate=nbfc_profile["interest_rate_min"],
            tenure_months=application["tenure_months"],
            emi_amount=round(emi, 2),
            disbursed_at=datetime.now(timezone.utc).isoformat(),
            next_emi_date=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
            outstanding_amount=application["amount"]
        )
        await db.loans.insert_one(loan.model_dump())
        
        # Update NBFC portfolio
        await db.nbfc_profiles.update_one(
            {"id": nbfc_profile["id"]},
            {
                "$inc": {"total_disbursed": application["amount"], "active_loans": 1}
            }
        )
    
    return {"message": f"Status updated to {new_status}"}

# ============== NBFC ROUTES ==============

@api_router.post("/nbfc/profile", response_model=dict)
async def create_nbfc_profile(profile: NBFCProfileCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "nbfc":
        raise HTTPException(status_code=403, detail="Only NBFCs can create NBFC profiles")
    
    existing = await db.nbfc_profiles.find_one({"user_id": user["id"]})
    if existing:
        raise HTTPException(status_code=400, detail="Profile already exists")
    
    profile_doc = NBFCProfile(user_id=user["id"], **profile.model_dump())
    await db.nbfc_profiles.insert_one(profile_doc.model_dump())
    
    return {"message": "Profile created successfully", "profile_id": profile_doc.id}

@api_router.get("/nbfc/profile", response_model=dict)
async def get_nbfc_profile(user: dict = Depends(get_current_user)):
    profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile

@api_router.get("/nbfc/all", response_model=List[dict])
async def get_all_nbfcs():
    nbfcs = await db.nbfc_profiles.find({"verified": True}, {"_id": 0}).to_list(100)
    return nbfcs

@api_router.post("/nbfc/products", response_model=dict)
async def create_loan_product(product: LoanProductCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "nbfc":
        raise HTTPException(status_code=403, detail="Only NBFCs can create loan products")
    
    product_doc = LoanProduct(**product.model_dump())
    await db.nbfc_profiles.update_one(
        {"user_id": user["id"]},
        {"$push": {"loan_products": product_doc.model_dump()}}
    )
    
    return {"message": "Loan product created", "product_id": product_doc.id}

@api_router.get("/nbfc/dashboard", response_model=dict)
async def get_nbfc_dashboard(user: dict = Depends(get_current_user)):
    if user["role"] != "nbfc":
        raise HTTPException(status_code=403, detail="Access denied")
    
    profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
    if not profile:
        return {"profile": None, "applications": [], "loans": [], "stats": {}}
    
    # Get applications where NBFC was selected or serves the district
    applications = await db.applications.find(
        {"$or": [
            {"selected_nbfcs": profile["id"]},
            {"district": {"$in": profile.get("districts_served", [])}}
        ]},
        {"_id": 0}
    ).to_list(100)
    
    loans = await db.loans.find({"nbfc_id": profile["id"]}, {"_id": 0}).to_list(100)
    notifications = await db.notifications.find({"user_id": user["id"], "read": False}, {"_id": 0}).to_list(10)
    
    return {
        "profile": profile,
        "applications": applications,
        "loans": loans,
        "notifications": notifications,
        "stats": {
            "pending_applications": len([a for a in applications if a["status"] == "submitted"]),
            "approved_applications": len([a for a in applications if a["status"] == "approved"]),
            "active_loans": len([l for l in loans if l["status"] == "active"]),
            "total_disbursed": profile.get("total_disbursed", 0),
            "total_outstanding": sum(l.get("outstanding_amount", 0) for l in loans if l["status"] == "active")
        }
    }

# ============== DFU ROUTES ==============

@api_router.post("/dfu/config", response_model=dict)
async def create_district_config(config: DistrictConfigCreate, user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Only DFU can configure districts")
    
    existing = await db.district_configs.find_one({"district": config.district})
    if existing:
        await db.district_configs.update_one(
            {"district": config.district},
            {"$set": {**config.model_dump(), "updated_at": datetime.now(timezone.utc).isoformat()}}
        )
        return {"message": "District configuration updated"}
    
    config_doc = DistrictConfig(created_by=user["id"], **config.model_dump())
    await db.district_configs.insert_one(config_doc.model_dump())
    
    return {"message": "District configuration created", "config_id": config_doc.id}

@api_router.get("/dfu/config", response_model=List[dict])
async def get_district_configs(user: dict = Depends(get_current_user)):
    configs = await db.district_configs.find({}, {"_id": 0}).to_list(100)
    return configs

@api_router.get("/dfu/config/{district}", response_model=dict)
async def get_district_config(district: str):
    config = await db.district_configs.find_one({"district": district}, {"_id": 0})
    if not config:
        return {"district": district, "threshold_x": 500000, "review_period_days": 7}
    return config

@api_router.get("/dfu/dashboard", response_model=dict)
async def get_dfu_dashboard(user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Get all statistics
    msme_count = await db.msme_profiles.count_documents({})
    leg_count = await db.legs.count_documents({})
    pending_legs = await db.legs.count_documents({"status": "pending"})
    application_count = await db.applications.count_documents({})
    approved_count = await db.applications.count_documents({"status": "approved"})
    
    # Get applications by district
    district_stats = await db.applications.aggregate([
        {"$group": {"_id": "$district", "count": {"$sum": 1}, "total_amount": {"$sum": "$amount"}}}
    ]).to_list(100)
    
    # Get NBFC statistics
    nbfc_stats = await db.nbfc_profiles.aggregate([
        {"$group": {"_id": None, "total_disbursed": {"$sum": "$total_disbursed"}, "count": {"$sum": 1}}}
    ]).to_list(1)
    
    # Get fraud alerts
    fraud_alerts = await db.fraud_alerts.find({"status": "open"}, {"_id": 0}).to_list(50)
    
    # Recent applications
    recent_apps = await db.applications.find({}, {"_id": 0}).sort("created_at", -1).to_list(10)
    
    return {
        "stats": {
            "total_msmes": msme_count,
            "total_legs": leg_count,
            "pending_legs": pending_legs,
            "total_applications": application_count,
            "approved_applications": approved_count,
            "approval_rate": round((approved_count / application_count * 100) if application_count > 0 else 0, 2),
            "total_disbursed": nbfc_stats[0]["total_disbursed"] if nbfc_stats else 0,
            "active_nbfcs": nbfc_stats[0]["count"] if nbfc_stats else 0
        },
        "district_stats": district_stats,
        "fraud_alerts": fraud_alerts,
        "recent_applications": recent_apps
    }

@api_router.get("/dfu/legs", response_model=List[dict])
async def get_all_legs_for_dfu(status: Optional[str] = None, user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Access denied")
    
    query = {}
    if status:
        query["status"] = status
    
    legs = await db.legs.find(query, {"_id": 0}).to_list(1000)
    return legs

# ============== FRAUD DETECTION ROUTES ==============

@api_router.get("/dfu/fraud-alerts", response_model=List[dict])
async def get_fraud_alerts(user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Access denied")
    
    alerts = await db.fraud_alerts.find({}, {"_id": 0}).to_list(100)
    return alerts

@api_router.put("/dfu/fraud-alerts/{alert_id}", response_model=dict)
async def update_fraud_alert(alert_id: str, new_status: str, user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Access denied")
    
    await db.fraud_alerts.update_one(
        {"id": alert_id},
        {"$set": {"status": new_status}}
    )
    
    return {"message": f"Alert status updated to {new_status}"}

# ============== NOTIFICATION ROUTES ==============

@api_router.get("/notifications", response_model=List[dict])
async def get_notifications(user: dict = Depends(get_current_user)):
    notifications = await db.notifications.find(
        {"user_id": user["id"]},
        {"_id": 0}
    ).sort("created_at", -1).to_list(50)
    return notifications

@api_router.put("/notifications/{notif_id}/read", response_model=dict)
async def mark_notification_read(notif_id: str, user: dict = Depends(get_current_user)):
    await db.notifications.update_one(
        {"id": notif_id, "user_id": user["id"]},
        {"$set": {"read": True}}
    )
    return {"message": "Notification marked as read"}

@api_router.put("/notifications/read-all", response_model=dict)
async def mark_all_notifications_read(user: dict = Depends(get_current_user)):
    await db.notifications.update_many(
        {"user_id": user["id"]},
        {"$set": {"read": True}}
    )
    return {"message": "All notifications marked as read"}

# ============== MESSAGING ROUTES ==============

@api_router.post("/messages", response_model=dict)
async def send_message(message: MessageCreate, user: dict = Depends(get_current_user)):
    msg_doc = Message(sender_id=user["id"], **message.model_dump())
    await db.messages.insert_one(msg_doc.model_dump())
    
    # Create notification for receiver
    notification = Notification(
        user_id=message.receiver_id,
        title="New Message",
        message=f"You have a new message from {user['name']}",
        type="info"
    )
    await db.notifications.insert_one(notification.model_dump())
    
    return {"message": "Message sent", "message_id": msg_doc.id}

@api_router.get("/messages", response_model=List[dict])
async def get_messages(user: dict = Depends(get_current_user)):
    messages = await db.messages.find(
        {"$or": [{"sender_id": user["id"]}, {"receiver_id": user["id"]}]},
        {"_id": 0}
    ).sort("created_at", -1).to_list(100)
    return messages

@api_router.get("/messages/{application_id}", response_model=List[dict])
async def get_application_messages(application_id: str, user: dict = Depends(get_current_user)):
    messages = await db.messages.find(
        {"application_id": application_id},
        {"_id": 0}
    ).sort("created_at", 1).to_list(100)
    return messages

# ============== LOANS ROUTES ==============

@api_router.get("/loans", response_model=List[dict])
async def get_loans(user: dict = Depends(get_current_user)):
    if user["role"] == "msme":
        loans = await db.loans.find({"borrower_id": user["id"]}, {"_id": 0}).to_list(100)
    elif user["role"] == "nbfc":
        nbfc_profile = await db.nbfc_profiles.find_one({"user_id": user["id"]}, {"_id": 0})
        if nbfc_profile:
            loans = await db.loans.find({"nbfc_id": nbfc_profile["id"]}, {"_id": 0}).to_list(100)
        else:
            loans = []
    else:
        loans = await db.loans.find({}, {"_id": 0}).to_list(1000)
    
    return loans

@api_router.get("/loans/{loan_id}", response_model=dict)
async def get_loan(loan_id: str, user: dict = Depends(get_current_user)):
    loan = await db.loans.find_one({"id": loan_id}, {"_id": 0})
    if not loan:
        raise HTTPException(status_code=404, detail="Loan not found")
    return loan

# ============== REPORTS ROUTES ==============

@api_router.get("/reports/summary", response_model=dict)
async def get_reports_summary(user: dict = Depends(get_current_user)):
    if user["role"] != "dfu":
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Monthly application trends
    monthly_apps = await db.applications.aggregate([
        {"$group": {
            "_id": {"$substr": ["$created_at", 0, 7]},
            "count": {"$sum": 1},
            "total_amount": {"$sum": "$amount"}
        }},
        {"$sort": {"_id": 1}}
    ]).to_list(12)
    
    # Sector-wise distribution
    sector_dist = await db.applications.aggregate([
        {"$group": {"_id": "$sector", "count": {"$sum": 1}, "amount": {"$sum": "$amount"}}}
    ]).to_list(20)
    
    # NBFC performance
    nbfc_performance = await db.nbfc_profiles.find(
        {},
        {"_id": 0, "company_name": 1, "total_disbursed": 1, "active_loans": 1}
    ).to_list(20)
    
    return {
        "monthly_trends": monthly_apps,
        "sector_distribution": sector_dist,
        "nbfc_performance": nbfc_performance
    }

# ============== SEED DATA ==============

@api_router.post("/seed", response_model=dict)
async def seed_data():
    """Seed database with mock data"""
    
    # Clear existing data
    collections = ["users", "msme_profiles", "nbfc_profiles", "legs", "applications", 
                   "loans", "district_configs", "notifications", "fraud_alerts"]
    for coll in collections:
        await db[coll].delete_many({})
    
    # Districts in J&K
    districts = ["Srinagar", "Jammu", "Anantnag", "Baramulla", "Pulwama", 
                 "Kupwara", "Budgam", "Ganderbal", "Shopian", "Kulgam"]
    
    sectors = ["Handicrafts", "Textiles", "Food Processing", "Agriculture", 
               "Tourism", "IT Services", "Manufacturing", "Retail"]
    
    # Create DFU user
    dfu_user = {
        "id": str(uuid.uuid4()),
        "email": "dfu@jkmsme.gov.in",
        "name": "District Facilitation Unit",
        "phone": "9876543210",
        "role": "dfu",
        "password": hash_password("dfu123"),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.users.insert_one(dfu_user)
    
    # Create district configs
    for district in districts:
        config = DistrictConfig(
            district=district,
            threshold_x=random.choice([300000, 400000, 500000, 600000]),
            review_period_days=7,
            created_by=dfu_user["id"]
        )
        await db.district_configs.insert_one(config.model_dump())
    
    # Create NBFCs
    nbfc_names = [
        ("J&K Grameen Bank", "Srinagar"),
        ("Kashmir Mercantile Finance", "Srinagar"),
        ("Himalayan Credit Corporation", "Jammu"),
        ("Valley Finance Ltd", "Baramulla"),
        ("Chenab Capital", "Jammu")
    ]
    
    nbfc_profiles = []
    for nbfc_name, hq in nbfc_names:
        nbfc_user = {
            "id": str(uuid.uuid4()),
            "email": f"{nbfc_name.lower().replace(' ', '').replace('&', '')}@nbfc.in",
            "name": nbfc_name,
            "phone": f"98{random.randint(10000000, 99999999)}",
            "role": "nbfc",
            "password": hash_password("nbfc123"),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(nbfc_user)
        
        nbfc_profile = NBFCProfile(
            user_id=nbfc_user["id"],
            company_name=nbfc_name,
            registration_number=f"NBFC{random.randint(100000, 999999)}",
            license_number=f"RBI/NBFC/{random.randint(1000, 9999)}",
            headquarters=hq,
            districts_served=random.sample(districts, 5),
            min_loan_amount=50000,
            max_loan_amount=5000000,
            interest_rate_min=random.uniform(10, 12),
            interest_rate_max=random.uniform(14, 18),
            sectors_focus=random.sample(sectors, 4),
            verified=True,
            total_disbursed=random.randint(1000000, 10000000),
            active_loans=random.randint(10, 50),
            loan_products=[
                LoanProduct(
                    name="MSME Quick Loan",
                    min_amount=50000,
                    max_amount=500000,
                    interest_rate=12.5,
                    tenure_min=6,
                    tenure_max=36,
                    sectors=sectors[:4],
                    processing_fee=1.5,
                    description="Quick financing for working capital needs"
                ).model_dump(),
                LoanProduct(
                    name="Business Expansion Loan",
                    min_amount=500000,
                    max_amount=5000000,
                    interest_rate=14.0,
                    tenure_min=12,
                    tenure_max=60,
                    sectors=sectors,
                    processing_fee=2.0,
                    description="For business expansion and equipment purchase"
                ).model_dump()
            ]
        )
        await db.nbfc_profiles.insert_one(nbfc_profile.model_dump())
        nbfc_profiles.append(nbfc_profile)
    
    # Create MSME users and profiles
    msme_businesses = [
        ("Gulmarg Textiles", "Textiles", "Srinagar"),
        ("Baramulla Handicrafts", "Handicrafts", "Baramulla"),
        ("Kashmir Saffron Exports", "Agriculture", "Pulwama"),
        ("Jammu Food Industries", "Food Processing", "Jammu"),
        ("Dal Lake Houseboats", "Tourism", "Srinagar"),
        ("Pahalgam Adventures", "Tourism", "Anantnag"),
        ("Kupwara Walnut Trading", "Agriculture", "Kupwara"),
        ("Budgam IT Solutions", "IT Services", "Budgam"),
        ("Ganderbal Paper Crafts", "Handicrafts", "Ganderbal"),
        ("Shopian Apple Exports", "Agriculture", "Shopian"),
        ("Kulgam Carpet Works", "Textiles", "Kulgam"),
        ("Srinagar Shawl House", "Textiles", "Srinagar"),
        ("Valley Dry Fruits", "Food Processing", "Baramulla"),
        ("Paradise Trekking", "Tourism", "Anantnag"),
        ("Chenab Electronics", "Manufacturing", "Jammu")
    ]
    
    msme_users = []
    for business_name, sector, district in msme_businesses:
        msme_user = {
            "id": str(uuid.uuid4()),
            "email": f"{business_name.lower().replace(' ', '')}@msme.in",
            "name": business_name.split()[0] + " Enterprises",
            "phone": f"98{random.randint(10000000, 99999999)}",
            "role": "msme",
            "password": hash_password("msme123"),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(msme_user)
        msme_users.append(msme_user)
        
        msme_profile = MSMEProfile(
            user_id=msme_user["id"],
            business_name=business_name,
            business_type=random.choice(["manufacturing", "trading", "services"]),
            sector=sector,
            aadhaar_number=f"{random.randint(100000000000, 999999999999)}",
            pan_number=f"ABCDE{random.randint(1000, 9999)}F",
            gst_number=f"01ABCDE{random.randint(1000, 9999)}F1Z5",
            annual_turnover=random.randint(500000, 5000000),
            employee_count=random.randint(5, 50),
            district=district,
            address=f"Main Market, {district}, J&K",
            bank_name="J&K Bank",
            account_number=f"{random.randint(10000000000, 99999999999)}",
            ifsc_code="JAKA0BRANCH",
            kyc_verified=random.choice([True, True, True, False]),
            risk_score=random.uniform(50, 90)
        )
        await db.msme_profiles.insert_one(msme_profile.model_dump())
    
    # Create LEGs
    leg_data = [
        ("Srinagar Handicrafts Collective", "Srinagar"),
        ("Jammu Artisans Group", "Jammu"),
        ("Valley Farmers Association", "Baramulla")
    ]
    
    for leg_name, district in leg_data:
        leg_members = random.sample(msme_users, min(8, len(msme_users)))
        leg = LEG(
            name=leg_name,
            district=district,
            description=f"Collective of MSMEs from {district} working together for better credit access",
            members=[LEGMember(
                user_id=m["id"],
                name=m["name"],
                is_committee_member=(i < 3)
            ).model_dump() for i, m in enumerate(leg_members)],
            credit_committee=[m["id"] for m in leg_members[:3]],
            status=random.choice(["approved", "approved", "pending"]),
            bylaws="Standard bylaws for LEG operations",
            created_by=leg_members[0]["id"]
        )
        await db.legs.insert_one(leg.model_dump())
    
    # Create sample applications
    statuses = ["submitted", "under_review", "approved", "rejected", "disbursed"]
    for i in range(15):
        msme = random.choice(msme_users)
        msme_profile = await db.msme_profiles.find_one({"user_id": msme["id"]}, {"_id": 0})
        nbfc = random.choice(nbfc_profiles)
        
        status = random.choice(statuses)
        amount = random.choice([100000, 200000, 300000, 500000, 750000, 1000000])
        
        app = CreditApplication(
            applicant_id=msme["id"],
            applicant_type="individual" if amount <= 500000 else "leg",
            amount=amount,
            tenure_months=random.choice([12, 24, 36, 48]),
            purpose=random.choice([
                "Working capital",
                "Equipment purchase",
                "Business expansion",
                "Raw material procurement",
                "Shop renovation"
            ]),
            risk_score=random.uniform(50, 90),
            selected_nbfcs=[nbfc.id],
            status=status,
            district=msme_profile["district"] if msme_profile else "Srinagar",
            sector=msme_profile["sector"] if msme_profile else "Manufacturing",
            nbfc_responses=[{
                "nbfc_id": nbfc.id,
                "nbfc_name": nbfc.company_name,
                "status": "approved" if status in ["approved", "disbursed"] else "pending",
                "interest_rate": nbfc.interest_rate_min,
                "processing_fee": 1.5,
                "responded_at": datetime.now(timezone.utc).isoformat()
            }] if status != "submitted" else []
        )
        await db.applications.insert_one(app.model_dump())
        
        # Create loan if disbursed
        if status == "disbursed":
            emi = (amount * 1.12) / 24
            loan = Loan(
                application_id=app.id,
                borrower_id=msme["id"],
                nbfc_id=nbfc.id,
                amount=amount,
                interest_rate=12.0,
                tenure_months=24,
                emi_amount=round(emi, 2),
                disbursed_at=(datetime.now(timezone.utc) - timedelta(days=random.randint(30, 180))).isoformat(),
                next_emi_date=(datetime.now(timezone.utc) + timedelta(days=random.randint(1, 30))).isoformat(),
                outstanding_amount=amount * random.uniform(0.5, 0.95)
            )
            await db.loans.insert_one(loan.model_dump())
    
    # Create fraud alerts
    alert_types = [
        ("duplicate_application", "Potential duplicate application detected", "medium"),
        ("suspicious_pattern", "Unusual application pattern from same IP", "high"),
        ("document_mismatch", "PAN and Aadhaar name mismatch", "low")
    ]
    
    for alert_type, desc, severity in alert_types:
        alert = FraudAlert(
            type=alert_type,
            entity_type="application",
            entity_id=str(uuid.uuid4()),
            description=desc,
            severity=severity,
            district=random.choice(districts)
        )
        await db.fraud_alerts.insert_one(alert.model_dump())
    
    return {
        "message": "Database seeded successfully",
        "data": {
            "dfu_users": 1,
            "nbfc_users": len(nbfc_names),
            "msme_users": len(msme_businesses),
            "legs": len(leg_data),
            "applications": 15,
            "district_configs": len(districts)
        },
        "credentials": {
            "dfu": {"email": "dfu@jkmsme.gov.in", "password": "dfu123"},
            "nbfc": {"email": "jkgrameenbank@nbfc.in", "password": "nbfc123"},
            "msme": {"email": "gulmartextiles@msme.in", "password": "msme123"}
        }
    }

# ============== HEALTH CHECK ==============

@api_router.get("/")
async def root():
    return {"message": "MSME Credit Access System API", "version": "1.0.0"}

@api_router.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}

# Include router and add CORS
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
