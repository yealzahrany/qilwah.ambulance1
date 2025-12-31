from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from passlib.context import CryptContext
import jwt
from bson import ObjectId

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Makkah timezone
MAKKAH_TZ = ZoneInfo("Asia/Riyadh")

def get_makkah_time():
    """Get current time in Makkah timezone"""
    return datetime.now(MAKKAH_TZ)

def utc_to_makkah(utc_time):
    """Convert UTC time to Makkah timezone"""
    if utc_time.tzinfo is None:
        utc_time = utc_time.replace(tzinfo=ZoneInfo("UTC"))
    return utc_time.astimezone(MAKKAH_TZ)

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT settings
SECRET_KEY = os.environ.get("SECRET_KEY", "k8174QJyw2ABMZpQWAdh-HuJC2ZpDJnU2A8X_FzVrYY")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 24 * 60  # 24 hours

# Security
security = HTTPBearer()

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# ==================== MODELS ====================

class UserRole:
    ADMIN = "admin"
    MANAGER = "manager"
    DRIVER = "driver"
    CASE_ENTRY = "case_entry"
    NURSING = "nursing"
    MAINTENANCE = "maintenance"
    VIEWER = "viewer"
    HOME_CARE = "home_care"

class UserCreate(BaseModel):
    email: EmailStr
    employee_number: str
    password: str
    role: str
    name: str
    phone: Optional[str] = None

class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    employee_number: Optional[str] = None
    password: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None

class UserLogin(BaseModel):
    login: str  # email or employee_number
    password: str

class UserResponse(BaseModel):
    id: str
    email: str
    employee_number: str
    role: str
    name: str
    phone: Optional[str] = None
    created_at: datetime

class AmbulanceCreate(BaseModel):
    vehicle_number: str
    model: str
    year: int
    status: str = "active"  # active, maintenance, inactive

class AmbulanceResponse(BaseModel):
    id: str
    vehicle_number: str
    model: str
    year: int
    status: str
    assigned_driver_id: Optional[str] = None
    assigned_driver_name: Optional[str] = None

class ScheduleCreate(BaseModel):
    driver_id: str
    ambulance_id: str
    shift_date: str
    shift_start: str  # HH:MM
    shift_end: str    # HH:MM
    notes: Optional[str] = None

class ScheduleResponse(BaseModel):
    id: str
    driver_id: str
    driver_name: str
    ambulance_id: str
    ambulance_number: str
    shift_date: str
    shift_start: str
    shift_end: str
    notes: Optional[str] = None

class DailyCheckCreate(BaseModel):
    ambulance_id: str
    check_type: str  # "driver" or "nursing"
    
    # Driver checks
    fuel_level: Optional[str] = None  # full, half, low, quarter
    exterior_condition: Optional[str] = None  # excellent, good, needs_attention
    tire_condition: Optional[str] = None  # excellent, good, needs_replacement
    cabin_condition: Optional[str] = None  # excellent, good, needs_cleaning
    cleanliness: Optional[str] = None  # excellent, good, needs_cleaning
    
    # Nursing checks
    cabin_cleanliness: Optional[str] = None  # excellent, good, needs_cleaning
    medical_equipment: Optional[str] = None  # complete, incomplete, needs_maintenance
    oxygen_level: Optional[str] = None  # full, half, low, empty
    
    notes: Optional[str] = None

class DailyCheckResponse(BaseModel):
    id: str
    ambulance_id: str
    ambulance_number: str
    checker_id: str
    checker_name: str
    checker_role: str
    check_type: str
    date: str
    time: str
    
    # Driver checks
    fuel_level: Optional[str] = None
    exterior_condition: Optional[str] = None
    tire_condition: Optional[str] = None
    cabin_condition: Optional[str] = None
    cleanliness: Optional[str] = None
    
    # Nursing checks
    cabin_cleanliness: Optional[str] = None
    medical_equipment: Optional[str] = None
    oxygen_level: Optional[str] = None
    
    notes: Optional[str] = None
    status: str

class TripStart(BaseModel):
    ambulance_id: str
    case_id: Optional[str] = None
    destination: Optional[str] = None
    notes: Optional[str] = None

class TripEnd(BaseModel):
    notes: Optional[str] = None

class TripResponse(BaseModel):
    id: str
    ambulance_id: str
    driver_id: str
    driver_name: str
    departure_time: Optional[datetime] = None
    arrival_time: Optional[datetime] = None
    destination: Optional[str] = None
    notes: Optional[str] = None
    date: str
    status: str  # in_progress, completed

class CaseCreate(BaseModel):
    referral_number: str
    patient_name: str
    age: int
    gender: str
    case_description: str
    referral_type: str  # life_saving, emergency
    department: str
    transfer_from: str
    transfer_to: str  # المخواه، الملك فهد، الأمير مشاري
    priority: str = "normal"  # urgent, normal

class CaseUpdate(BaseModel):
    status: Optional[str] = None  # pending, approved, in_progress, completed
    assigned_ambulance_id: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    approved_by_hospital: Optional[bool] = None
    notes: Optional[str] = None

class CaseResponse(BaseModel):
    id: str
    referral_number: str
    patient_name: str
    age: int
    gender: str
    case_description: str
    referral_type: str
    department: str
    transfer_from: str
    transfer_to: str
    priority: str
    status: str  # pending, approved, in_progress, completed
    approved_by_hospital: bool
    created_by: str
    created_by_name: str
    created_at: datetime
    assigned_ambulance_id: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    assigned_driver_name: Optional[str] = None

class MaintenanceCreate(BaseModel):
    ambulance_id: str
    issue_description: str
    maintenance_type: str  # routine, repair, emergency
    priority: str = "medium"  # high, medium, low
    images: Optional[List[str]] = None  # base64 images
    invoice_amount: Optional[float] = None

class MaintenanceUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    completed_date: Optional[datetime] = None
    invoice_amount: Optional[float] = None
    images: Optional[List[str]] = None

class MaintenanceResponse(BaseModel):
    id: str
    ambulance_id: str
    ambulance_number: str
    issue_description: str
    maintenance_type: str
    priority: str
    status: str
    reported_by: str
    reported_by_name: str
    reported_date: datetime
    completed_date: Optional[datetime] = None
    notes: Optional[str] = None
    images: Optional[List[str]] = None
    invoice_amount: Optional[float] = None

class DashboardStats(BaseModel):
    total_ambulances: int
    active_ambulances: int
    total_drivers: int
    active_trips: int
    pending_cases: int
    pending_maintenance: int

# Home Care Models
class HomeCareCreate(BaseModel):
    medical_record_number: str
    patient_name: str
    age: int
    department: str
    home_address: str

class HomeCareResponse(BaseModel):
    id: str
    medical_record_number: str
    patient_name: str
    age: int
    department: str
    home_address: str
    created_by: str
    created_by_name: str
    created_at: str

# ==================== HELPER FUNCTIONS ====================

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = get_makkah_time() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid authentication credentials")
        
        user = await db.users.find_one({"_id": ObjectId(user_id)})
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.JWTError:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

def require_role(*allowed_roles):
    async def role_checker(current_user: dict = Depends(get_current_user)):
        if current_user["role"] not in allowed_roles:
            raise HTTPException(status_code=403, detail="Not enough permissions")
        return current_user
    return role_checker

# ==================== ROUTES ====================

# Authentication
@api_router.post("/auth/login")
async def login(user_login: UserLogin):
    # Try to find user by email or employee number
    user = await db.users.find_one({
        "$or": [
            {"email": user_login.login},
            {"employee_number": user_login.login}
        ]
    })
    
    if not user or not verify_password(user_login.password, user["password"]):
        raise HTTPException(status_code=401, detail="Incorrect credentials")
    
    access_token = create_access_token(data={"sub": str(user["_id"]), "role": user["role"]})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": str(user["_id"]),
            "email": user["email"],
            "employee_number": user["employee_number"],
            "role": user["role"],
            "name": user["name"]
        }
    }

@api_router.get("/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return {
        "id": str(current_user["_id"]),
        "email": current_user["email"],
        "employee_number": current_user["employee_number"],
        "role": current_user["role"],
        "name": current_user["name"],
        "phone": current_user.get("phone"),
        "created_at": current_user["created_at"]
    }

# Users Management (Admin only)
@api_router.post("/users/create")
async def create_user(user: UserCreate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    # Check if email or employee number exists
    existing_user = await db.users.find_one({
        "$or": [
            {"email": user.email},
            {"employee_number": user.employee_number}
        ]
    })
    if existing_user:
        raise HTTPException(status_code=400, detail="Email or employee number already exists")
    
    user_dict = {
        "email": user.email,
        "employee_number": user.employee_number,
        "password": hash_password(user.password),
        "role": user.role,
        "name": user.name,
        "phone": user.phone,
        "created_at": get_makkah_time()
    }
    
    result = await db.users.insert_one(user_dict)
    return {"id": str(result.inserted_id), "message": "User created successfully"}

@api_router.get("/users", response_model=List[UserResponse])
async def get_users(current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.VIEWER))):
    users = await db.users.find().to_list(1000)
    return [
        UserResponse(
            id=str(user["_id"]),
            email=user.get("email", "N/A"),
            employee_number=user.get("employee_number", "N/A"),
            role=user["role"],
            name=user["name"],
            phone=user.get("phone"),
            created_at=user["created_at"]
        )
        for user in users
    ]

@api_router.put("/users/{user_id}")
async def update_user(user_id: str, user_update: UserUpdate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    update_data = {k: v for k, v in user_update.dict().items() if v is not None}
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No data to update")
    
    # Hash password if provided
    if "password" in update_data:
        update_data["password"] = hash_password(update_data["password"])
    
    result = await db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="User not found")
    
    return {"message": "User updated successfully"}

@api_router.delete("/users/{user_id}")
async def delete_user(user_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    result = await db.users.delete_one({"_id": ObjectId(user_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "User deleted successfully"}

# Ambulances
@api_router.post("/ambulances")
async def create_ambulance(ambulance: AmbulanceCreate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    ambulance_dict = ambulance.dict()
    ambulance_dict["assigned_driver_id"] = None
    ambulance_dict["created_at"] = get_makkah_time()
    
    result = await db.ambulances.insert_one(ambulance_dict)
    return {"id": str(result.inserted_id), "message": "Ambulance created successfully"}

@api_router.get("/ambulances", response_model=List[AmbulanceResponse])
async def get_ambulances(status: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    query = {}
    if status:
        query["status"] = status
    
    ambulances = await db.ambulances.find(query).to_list(1000)
    
    # Batch fetch all drivers to avoid N+1 query problem
    driver_ids = [ObjectId(amb["assigned_driver_id"]) for amb in ambulances if amb.get("assigned_driver_id")]
    drivers = await db.users.find({"_id": {"$in": driver_ids}}, {"_id": 1, "name": 1}).to_list(1000) if driver_ids else []
    driver_map = {str(d["_id"]): d["name"] for d in drivers}
    
    result = []
    for amb in ambulances:
        driver_name = driver_map.get(amb.get("assigned_driver_id"))
        
        result.append(AmbulanceResponse(
            id=str(amb["_id"]),
            vehicle_number=amb["vehicle_number"],
            model=amb["model"],
            year=amb["year"],
            status=amb["status"],
            assigned_driver_id=amb.get("assigned_driver_id"),
            assigned_driver_name=driver_name
        ))
    
    return result

@api_router.put("/ambulances/{ambulance_id}")
async def update_ambulance(ambulance_id: str, ambulance: AmbulanceCreate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    result = await db.ambulances.update_one(
        {"_id": ObjectId(ambulance_id)},
        {"$set": ambulance.dict()}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    
    return {"message": "Ambulance updated successfully"}

@api_router.delete("/ambulances/{ambulance_id}")
async def delete_ambulance(ambulance_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    result = await db.ambulances.delete_one({"_id": ObjectId(ambulance_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    return {"message": "Ambulance deleted successfully"}

@api_router.put("/ambulances/{ambulance_id}/assign-driver")
async def assign_driver(ambulance_id: str, driver_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    driver = await db.users.find_one({"_id": ObjectId(driver_id), "role": UserRole.DRIVER})
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    
    result = await db.ambulances.update_one(
        {"_id": ObjectId(ambulance_id)},
        {"$set": {"assigned_driver_id": driver_id}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    
    return {"message": "Driver assigned successfully"}

# Schedules (Admin only)
@api_router.post("/schedules")
async def create_schedule(schedule: ScheduleCreate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    driver = await db.users.find_one({"_id": ObjectId(schedule.driver_id), "role": UserRole.DRIVER})
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    
    ambulance = await db.ambulances.find_one({"_id": ObjectId(schedule.ambulance_id)})
    if not ambulance:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    
    schedule_dict = schedule.dict()
    schedule_dict["driver_name"] = driver["name"]
    schedule_dict["ambulance_number"] = ambulance["vehicle_number"]
    schedule_dict["created_at"] = get_makkah_time()
    
    result = await db.schedules.insert_one(schedule_dict)
    return {"id": str(result.inserted_id), "message": "Schedule created successfully"}

@api_router.get("/schedules", response_model=List[ScheduleResponse])
async def get_schedules(driver_id: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    query = {}
    
    # Drivers can only see their own schedules
    if current_user["role"] == UserRole.DRIVER:
        query["driver_id"] = str(current_user["_id"])
    elif driver_id:
        query["driver_id"] = driver_id
    
    schedules = await db.schedules.find(query).sort("shift_date", -1).to_list(1000)
    
    return [ScheduleResponse(
        id=str(s["_id"]),
        driver_id=s["driver_id"],
        driver_name=s["driver_name"],
        ambulance_id=s["ambulance_id"],
        ambulance_number=s["ambulance_number"],
        shift_date=s["shift_date"],
        shift_start=s["shift_start"],
        shift_end=s["shift_end"],
        notes=s.get("notes")
    ) for s in schedules]

@api_router.delete("/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    result = await db.schedules.delete_one({"_id": ObjectId(schedule_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"message": "Schedule deleted successfully"}

# Daily Checks
@api_router.post("/daily-checks")
async def create_daily_check(
    check: DailyCheckCreate,
    current_user: dict = Depends(require_role(UserRole.DRIVER, UserRole.NURSING, UserRole.MAINTENANCE))
):
    today = get_makkah_time().strftime("%Y-%m-%d")
    
    # التحقق من عدم وجود تشييك سابق لنفس الإسعاف في نفس اليوم من نفس النوع
    existing_check = await db.daily_checks.find_one({
        "ambulance_id": check.ambulance_id,
        "date": today,
        "check_type": check.check_type
    })
    
    if existing_check:
        raise HTTPException(
            status_code=400, 
            detail=f"تم إجراء التشييك اليومي {'للسائق' if check.check_type == 'driver' else 'للتمريض'} لهذا الإسعاف اليوم"
        )
    
    check_dict = check.dict()
    check_dict["checker_id"] = str(current_user["_id"])
    check_dict["checker_name"] = current_user["name"]
    check_dict["checker_role"] = current_user["role"]
    check_dict["date"] = today
    check_dict["time"] = get_makkah_time().strftime("%H:%M")
    check_dict["status"] = "completed"
    check_dict["created_at"] = get_makkah_time()
    
    result = await db.daily_checks.insert_one(check_dict)
    return {"id": str(result.inserted_id), "message": "تم إجراء التشييك اليومي بنجاح"}

@api_router.get("/daily-checks/today")
async def get_today_checks(
    current_user: dict = Depends(require_role(UserRole.DRIVER, UserRole.NURSING, UserRole.MAINTENANCE, UserRole.ADMIN, UserRole.VIEWER))
):
    today = get_makkah_time().strftime("%Y-%m-%d")
    query = {"date": today}
    
    # Drivers and nursing see checks based on their type
    if current_user["role"] == UserRole.DRIVER:
        query["check_type"] = "driver"
    elif current_user["role"] == UserRole.NURSING:
        query["check_type"] = "nursing"
    
    checks = await db.daily_checks.find(query).to_list(100)
    
    # Batch fetch ambulances to get vehicle numbers
    ambulance_ids = [ObjectId(check["ambulance_id"]) for check in checks]
    ambulances = await db.ambulances.find({"_id": {"$in": ambulance_ids}}, {"_id": 1, "vehicle_number": 1}).to_list(100) if ambulance_ids else []
    ambulance_map = {str(a["_id"]): a["vehicle_number"] for a in ambulances}
    
    return [DailyCheckResponse(
        id=str(check["_id"]),
        ambulance_id=check["ambulance_id"],
        ambulance_number=ambulance_map.get(check["ambulance_id"], "غير معروف"),
        checker_id=check["checker_id"],
        checker_name=check["checker_name"],
        checker_role=check["checker_role"],
        check_type=check.get("check_type", "driver"),
        date=check["date"],
        time=check["time"],
        fuel_level=check.get("fuel_level"),
        exterior_condition=check.get("exterior_condition"),
        tire_condition=check.get("tire_condition"),
        cabin_condition=check.get("cabin_condition"),
        cleanliness=check.get("cleanliness"),
        cabin_cleanliness=check.get("cabin_cleanliness"),
        medical_equipment=check.get("medical_equipment"),
        oxygen_level=check.get("oxygen_level"),
        notes=check.get("notes"),
        status=check["status"]
    ) for check in checks]

# Trips
@api_router.post("/trips/start")
async def start_trip(trip: TripStart, current_user: dict = Depends(require_role(UserRole.DRIVER))):
    active_trip = await db.trips.find_one({
        "driver_id": str(current_user["_id"]),
        "status": "in_progress"
    })
    
    if active_trip:
        raise HTTPException(status_code=400, detail="You already have an active trip")
    
    # Get case details if case_id is provided
    case_details = None
    if trip.case_id:
        case = await db.cases.find_one({"_id": ObjectId(trip.case_id)})
        if case:
            # Update case status to in_progress
            await db.cases.update_one(
                {"_id": ObjectId(trip.case_id)},
                {"$set": {"status": "in_progress"}}
            )
            
            case_details = {
                "case_id": trip.case_id,
                "referral_number": case.get("referral_number"),
                "patient_name": case.get("patient_name"),
                "patient_age": case.get("patient_age"),
                "patient_gender": case.get("patient_gender"),
                "medical_condition": case.get("medical_condition"),
                "pickup_location": case.get("pickup_location"),
                "destination": case.get("destination")
            }
    
    # Get ambulance details
    ambulance = await db.ambulances.find_one({"_id": ObjectId(trip.ambulance_id)})
    ambulance_details = None
    if ambulance:
        ambulance_details = {
            "vehicle_number": ambulance.get("vehicle_number"),
            "model": ambulance.get("model"),
            "year": ambulance.get("year")
        }
    
    makkah_now = get_makkah_time()
    
    trip_dict = {
        "ambulance_id": trip.ambulance_id,
        "ambulance_details": ambulance_details,
        "driver_id": str(current_user["_id"]),
        "driver_name": current_user["name"],
        "case_details": case_details,
        "departure_time": makkah_now,
        "arrival_time": None,
        "destination": trip.destination or (case_details.get("destination") if case_details else None),
        "notes": trip.notes,
        "date": makkah_now.strftime("%Y-%m-%d"),
        "status": "in_progress"
    }
    
    result = await db.trips.insert_one(trip_dict)
    return {"id": str(result.inserted_id), "message": "Trip started successfully"}

@api_router.put("/trips/{trip_id}/end")
async def end_trip(trip_id: str, trip_end: TripEnd, current_user: dict = Depends(require_role(UserRole.DRIVER))):
    trip = await db.trips.find_one({
        "_id": ObjectId(trip_id),
        "driver_id": str(current_user["_id"]),
        "status": "in_progress"
    })
    
    if not trip:
        raise HTTPException(status_code=404, detail="Active trip not found")
    
    update_data = {
        "arrival_time": get_makkah_time(),
        "status": "completed"
    }
    
    if trip_end.notes:
        update_data["notes"] = trip_end.notes
    
    await db.trips.update_one(
        {"_id": ObjectId(trip_id)},
        {"$set": update_data}
    )
    
    # Update case status to completed if case_id exists
    if trip.get("case_details") and trip["case_details"].get("case_id"):
        await db.cases.update_one(
            {"_id": ObjectId(trip["case_details"]["case_id"])},
            {"$set": {"status": "completed"}}
        )
    
    return {"message": "Trip completed successfully"}

@api_router.get("/trips/my-trips")
async def get_my_trips(current_user: dict = Depends(require_role(UserRole.DRIVER))):
    trips = await db.trips.find(
        {"driver_id": str(current_user["_id"])}
    ).sort("departure_time", -1).to_list(100)
    
    return [TripResponse(
        id=str(trip["_id"]),
        ambulance_id=trip["ambulance_id"],
        driver_id=trip["driver_id"],
        driver_name=trip["driver_name"],
        departure_time=trip.get("departure_time"),
        arrival_time=trip.get("arrival_time"),
        destination=trip.get("destination"),
        notes=trip.get("notes"),
        date=trip["date"],
        status=trip["status"]
    ) for trip in trips]

@api_router.get("/trips/all")
async def get_all_trips(current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.VIEWER))):
    trips = await db.trips.find().sort("departure_time", -1).to_list(100)
    
    return [TripResponse(
        id=str(trip["_id"]),
        ambulance_id=trip["ambulance_id"],
        driver_id=trip["driver_id"],
        driver_name=trip["driver_name"],
        departure_time=trip.get("departure_time"),
        arrival_time=trip.get("arrival_time"),
        destination=trip.get("destination"),
        notes=trip.get("notes"),
        date=trip["date"],
        status=trip["status"]
    ) for trip in trips]

# Cases
@api_router.post("/cases")
async def create_case(case: CaseCreate, current_user: dict = Depends(require_role(UserRole.CASE_ENTRY, UserRole.NURSING, UserRole.ADMIN))):
    case_dict = case.dict()
    case_dict["status"] = "pending"
    case_dict["approved_by_hospital"] = False
    case_dict["created_by"] = str(current_user["_id"])
    case_dict["created_by_name"] = current_user["name"]
    case_dict["created_at"] = get_makkah_time()
    case_dict["assigned_ambulance_id"] = None
    case_dict["assigned_driver_id"] = None
    
    result = await db.cases.insert_one(case_dict)
    return {"id": str(result.inserted_id), "message": "Case created successfully"}

@api_router.get("/cases", response_model=List[CaseResponse])
async def get_cases(current_user: dict = Depends(get_current_user)):
    cases = await db.cases.find().sort("created_at", -1).to_list(100)
    
    # Batch fetch all drivers to avoid N+1 query problem
    driver_ids = [ObjectId(case["assigned_driver_id"]) for case in cases if case.get("assigned_driver_id")]
    drivers = await db.users.find({"_id": {"$in": driver_ids}}, {"_id": 1, "name": 1}).to_list(100) if driver_ids else []
    driver_map = {str(d["_id"]): d["name"] for d in drivers}
    
    result = []
    for case in cases:
        driver_name = driver_map.get(case.get("assigned_driver_id"))
        
        result.append(CaseResponse(
            id=str(case["_id"]),
            referral_number=case.get("referral_number", "N/A"),
            patient_name=case["patient_name"],
            age=case["age"],
            gender=case["gender"],
            case_description=case["case_description"],
            referral_type=case.get("referral_type", "normal"),
            department=case.get("department", ""),
            transfer_from=case["transfer_from"],
            transfer_to=case["transfer_to"],
            priority=case["priority"],
            status=case["status"],
            approved_by_hospital=case.get("approved_by_hospital", False),
            created_by=case["created_by"],
            created_by_name=case["created_by_name"],
            created_at=case["created_at"],
            assigned_ambulance_id=case.get("assigned_ambulance_id"),
            assigned_driver_id=case.get("assigned_driver_id"),
            assigned_driver_name=driver_name
        ))
    
    return result

@api_router.put("/cases/{case_id}")
async def update_case(case_id: str, case_data: CaseCreate, current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.CASE_ENTRY, UserRole.NURSING))):
    # Get the existing case to check ownership
    existing_case = await db.cases.find_one({"_id": ObjectId(case_id)})
    if not existing_case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    # Allow admin or the creator to edit
    if current_user["role"] != UserRole.ADMIN and existing_case["created_by"] != str(current_user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to edit this case")
    
    update_data = case_data.dict()
    
    result = await db.cases.update_one(
        {"_id": ObjectId(case_id)},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Case not found")
    
    return {"message": "Case updated successfully"}

@api_router.delete("/cases/{case_id}")
async def delete_case(case_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.CASE_ENTRY, UserRole.NURSING))):
    # Get the existing case to check ownership
    existing_case = await db.cases.find_one({"_id": ObjectId(case_id)})
    if not existing_case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    # Allow admin or the creator to delete
    if current_user["role"] != UserRole.ADMIN and existing_case["created_by"] != str(current_user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to delete this case")
    
    result = await db.cases.delete_one({"_id": ObjectId(case_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Case not found")
    
    return {"message": "Case deleted successfully"}

@api_router.put("/cases/{case_id}/approve")
async def approve_case(case_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.CASE_ENTRY, UserRole.NURSING))):
    result = await db.cases.update_one(
        {"_id": ObjectId(case_id)},
        {"$set": {"status": "approved", "approved_by_hospital": True}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Case not found")
    
    return {"message": "Case approved successfully"}

@api_router.put("/cases/{case_id}/reject")
async def reject_case(case_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.CASE_ENTRY, UserRole.NURSING))):
    result = await db.cases.update_one(
        {"_id": ObjectId(case_id)},
        {"$set": {"status": "rejected", "approved_by_hospital": False}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Case not found")
    
    return {"message": "Case rejected successfully"}

# Maintenance
@api_router.post("/maintenance")
async def create_maintenance(maintenance: MaintenanceCreate, current_user: dict = Depends(require_role(UserRole.MAINTENANCE, UserRole.DRIVER, UserRole.ADMIN))):
    maintenance_dict = maintenance.dict()
    maintenance_dict["status"] = "pending"
    maintenance_dict["reported_by"] = str(current_user["_id"])
    maintenance_dict["reported_by_name"] = current_user["name"]
    maintenance_dict["reported_date"] = get_makkah_time()
    maintenance_dict["completed_date"] = None
    maintenance_dict["notes"] = None
    
    # تلقائياً: تحويل الإسعاف إلى خارج الخدمة
    await db.ambulances.update_one(
        {"_id": ObjectId(maintenance.ambulance_id)},
        {"$set": {"status": "maintenance"}}
    )
    
    result = await db.maintenance.insert_one(maintenance_dict)
    return {"id": str(result.inserted_id), "message": "Maintenance report created successfully"}

@api_router.get("/maintenance", response_model=List[MaintenanceResponse])
async def get_maintenance(current_user: dict = Depends(get_current_user)):
    reports = await db.maintenance.find().sort("reported_date", -1).to_list(100)
    
    # Batch fetch all ambulances to avoid N+1 query problem
    ambulance_ids = [ObjectId(r["ambulance_id"]) for r in reports]
    ambulances = await db.ambulances.find({"_id": {"$in": ambulance_ids}}, {"_id": 1, "vehicle_number": 1}).to_list(100) if ambulance_ids else []
    ambulance_map = {str(a["_id"]): a["vehicle_number"] for a in ambulances}
    
    result = []
    for report in reports:
        ambulance_number = ambulance_map.get(report["ambulance_id"], "Unknown")
        
        result.append(MaintenanceResponse(
            id=str(report["_id"]),
            ambulance_id=report["ambulance_id"],
            ambulance_number=ambulance_number,
            issue_description=report["issue_description"],
            maintenance_type=report["maintenance_type"],
            priority=report["priority"],
            status=report["status"],
            reported_by=report["reported_by"],
            reported_by_name=report["reported_by_name"],
            reported_date=report["reported_date"],
            completed_date=report.get("completed_date"),
            notes=report.get("notes"),
            images=report.get("images"),
            invoice_amount=report.get("invoice_amount")
        ))
    
    return result

@api_router.put("/maintenance/{maintenance_id}")
async def update_maintenance(maintenance_id: str, maintenance_update: MaintenanceUpdate, current_user: dict = Depends(require_role(UserRole.MAINTENANCE, UserRole.ADMIN))):
    update_data = {k: v for k, v in maintenance_update.dict().items() if v is not None}
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No data to update")
    
    result = await db.maintenance.update_one(
        {"_id": ObjectId(maintenance_id)},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Maintenance report not found")
    
    return {"message": "Maintenance report updated successfully"}

@api_router.put("/maintenance/{maintenance_id}/close")
async def close_maintenance(maintenance_id: str, notes: Optional[str] = None, current_user: dict = Depends(require_role(UserRole.MAINTENANCE, UserRole.ADMIN))):
    # Get maintenance report
    maintenance = await db.maintenance.find_one({"_id": ObjectId(maintenance_id)})
    if not maintenance:
        raise HTTPException(status_code=404, detail="Maintenance report not found")
    
    # Update maintenance status to completed
    update_data = {
        "status": "completed",
        "completed_date": get_makkah_time()
    }
    if notes:
        update_data["notes"] = notes
    
    await db.maintenance.update_one(
        {"_id": ObjectId(maintenance_id)},
        {"$set": update_data}
    )
    
    # إرجاع الإسعاف للخدمة (نشط)
    await db.ambulances.update_one(
        {"_id": ObjectId(maintenance["ambulance_id"])},
        {"$set": {"status": "active"}}
    )
    
    return {"message": "Maintenance closed and ambulance returned to service"}

# ==================== HOME CARE ENDPOINTS ====================

@api_router.post("/home-care")
async def create_home_care_case(
    case: HomeCareCreate,
    current_user: dict = Depends(require_role(UserRole.HOME_CARE, UserRole.ADMIN))
):
    case_dict = case.dict()
    case_dict["created_by"] = str(current_user["_id"])
    case_dict["created_by_name"] = current_user["name"]
    case_dict["created_at"] = get_makkah_time()
    
    result = await db.home_care.insert_one(case_dict)
    return {"id": str(result.inserted_id), "message": "Home care case created successfully"}

@api_router.get("/home-care", response_model=List[HomeCareResponse])
async def get_home_care_cases(
    current_user: dict = Depends(require_role(UserRole.HOME_CARE, UserRole.ADMIN, UserRole.MANAGER, UserRole.VIEWER))
):
    query = {}
    
    # Home care users see only their own cases
    if current_user["role"] == UserRole.HOME_CARE:
        query["created_by"] = str(current_user["_id"])
    
    cases = await db.home_care.find(query).sort("created_at", -1).to_list(1000)
    return [
        HomeCareResponse(
            id=str(case["_id"]),
            medical_record_number=case["medical_record_number"],
            patient_name=case["patient_name"],
            age=case["age"],
            department=case["department"],
            home_address=case["home_address"],
            created_by=case["created_by"],
            created_by_name=case["created_by_name"],
            created_at=case["created_at"].strftime("%Y-%m-%d %H:%M") if hasattr(case["created_at"], 'strftime') else str(case["created_at"])
        )
        for case in cases
    ]

@api_router.put("/home-care/{case_id}")
async def update_home_care_case(
    case_id: str,
    case: HomeCareCreate,
    current_user: dict = Depends(require_role(UserRole.HOME_CARE, UserRole.ADMIN))
):
    existing_case = await db.home_care.find_one({"_id": ObjectId(case_id)})
    
    if not existing_case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    # Only creator or admin can update
    if current_user["role"] != UserRole.ADMIN and str(existing_case["created_by"]) != str(current_user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to update this case")
    
    update_data = case.dict()
    await db.home_care.update_one(
        {"_id": ObjectId(case_id)},
        {"$set": update_data}
    )
    
    return {"message": "Case updated successfully"}

@api_router.delete("/home-care/{case_id}")
async def delete_home_care_case(
    case_id: str,
    current_user: dict = Depends(require_role(UserRole.HOME_CARE, UserRole.ADMIN))
):
    existing_case = await db.home_care.find_one({"_id": ObjectId(case_id)})
    
    if not existing_case:
        raise HTTPException(status_code=404, detail="Case not found")
    
    # Only creator or admin can delete
    if current_user["role"] != UserRole.ADMIN and str(existing_case["created_by"]) != str(current_user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to delete this case")
    
    await db.home_care.delete_one({"_id": ObjectId(case_id)})
    return {"message": "Case deleted successfully"}


# Dashboard
@api_router.get("/dashboard/stats")
async def get_dashboard_stats(current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.MANAGER, UserRole.VIEWER))):
    total_ambulances = await db.ambulances.count_documents({})
    active_ambulances = await db.ambulances.count_documents({"status": "active"})
    total_drivers = await db.users.count_documents({"role": UserRole.DRIVER})
    active_trips = await db.trips.count_documents({"status": "in_progress"})
    pending_cases = await db.cases.count_documents({"status": "pending"})
    pending_maintenance = await db.maintenance.count_documents({"status": "pending"})
    
    return DashboardStats(
        total_ambulances=total_ambulances,
        active_ambulances=active_ambulances,
        total_drivers=total_drivers,
        active_trips=active_trips,
        pending_cases=pending_cases,
        pending_maintenance=pending_maintenance
    )

# Reports endpoints
from fastapi.responses import StreamingResponse
from reports import create_daily_check_report, create_trips_report, create_maintenance_report

@api_router.get("/reports/daily-checks")
async def get_daily_checks_report(
    ambulance_id: str,
    date_from: str,
    date_to: str,
    current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.MANAGER))
):
    # Get ambulance info
    ambulance = await db.ambulances.find_one({"_id": ObjectId(ambulance_id)})
    if not ambulance:
        raise HTTPException(status_code=404, detail="Ambulance not found")
    
    # Get daily checks for this ambulance in date range
    checks = await db.daily_checks.find({
        "ambulance_id": ambulance_id,
        "date": {"$gte": date_from, "$lte": date_to}
    }).sort("date", -1).to_list(1000)
    
    # Create PDF
    pdf_buffer = create_daily_check_report(
        checks,
        {"vehicle_number": ambulance.get("vehicle_number")},
        date_from,
        date_to
    )
    
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=daily_checks_{ambulance.get('vehicle_number')}_{date_from}_to_{date_to}.pdf"
        }
    )

@api_router.get("/reports/trips")
async def get_trips_report(
    date_from: str,
    date_to: str,
    current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.MANAGER))
):
    # Get trips in date range
    trips = await db.trips.find({
        "departure_time": {"$gte": date_from, "$lte": date_to + "T23:59:59"}
    }).sort("departure_time", -1).to_list(1000)
    
    # Enrich with ambulance and driver info
    for trip in trips:
        ambulance = await db.ambulances.find_one({"_id": ObjectId(trip["ambulance_id"])})
        driver = await db.users.find_one({"_id": ObjectId(trip["driver_id"])})
        trip["ambulance_number"] = ambulance.get("vehicle_number") if ambulance else "N/A"
        trip["driver_name"] = driver.get("name") if driver else "N/A"
    
    # Create PDF
    pdf_buffer = create_trips_report(trips, date_from, date_to)
    
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=trips_{date_from}_to_{date_to}.pdf"
        }
    )

@api_router.get("/reports/maintenance")
async def get_maintenance_report(
    date_from: str,
    date_to: str,
    current_user: dict = Depends(require_role(UserRole.ADMIN, UserRole.MANAGER))
):
    # Get maintenance reports in date range
    maintenance = await db.maintenance.find({
        "reported_date": {"$gte": date_from, "$lte": date_to}
    }).sort("reported_date", -1).to_list(1000)
    
    # Enrich with ambulance info
    for report in maintenance:
        ambulance = await db.ambulances.find_one({"_id": ObjectId(report["ambulance_id"])})
        report["ambulance_number"] = ambulance.get("vehicle_number") if ambulance else "N/A"
    
    # Create PDF
    pdf_buffer = create_maintenance_report(maintenance, date_from, date_to)
    
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=maintenance_{date_from}_to_{date_to}.pdf"
        }
    )

# Include router
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()

# Initialize admin user if not exists
@app.on_event("startup")
async def initialize_admin():
    # Check with both old and new email
    admin = await db.users.find_one({
        "$or": [
            {"email": "yealzahrani@moh.gov.sa"},
            {"email": "Yealzahrani@moh.gov.sa"}
        ]
    })
    
    if admin:
        # Update existing admin with correct email
        await db.users.update_one(
            {"_id": admin["_id"]},
            {"$set": {
                "email": "Yealzahrani@moh.gov.sa",
                "password": hash_password("Yasser1407@")
            }}
        )
        logger.info("Admin user updated: email=Yealzahrani@moh.gov.sa")
    else:
        # Create new admin
        admin_user = {
            "email": "Yealzahrani@moh.gov.sa",
            "employee_number": "ADMIN001",
            "password": hash_password("Yasser1407@"),
            "role": UserRole.ADMIN,
            "name": "ياسر الزهراني - مشرف النقل الإسعافي",
            "phone": None,
            "created_at": get_makkah_time()
        }
        await db.users.insert_one(admin_user)
        logger.info("Admin user created: email=Yealzahrani@moh.gov.sa")
