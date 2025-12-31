from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime, timedelta
from passlib.context import CryptContext
import jwt
from bson import ObjectId

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT settings
SECRET_KEY = os.getenv("SECRET_KEY", "ambulance-secret-key-2025")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hours

# Security
security = HTTPBearer()

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# ==================== MODELS ====================

class UserRole:
    ADMIN = "admin"
    DRIVER = "driver"
    CASE_ENTRY = "case_entry"
    NURSING = "nursing"
    MAINTENANCE = "maintenance"
    VIEWER = "viewer"

class UserCreate(BaseModel):
    email: str
    employee_number: str
    password: str
    role: str
    name: str
    phone: Optional[str] = None

class UserLogin(BaseModel):
    login: str  # email or employee_number
    password: str

class UserResponse(BaseModel):
    id: str
    username: str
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

class DailyCheckCreate(BaseModel):
    ambulance_id: str
    fuel_level: str  # full, half, low
    oil_status: bool
    tire_condition: bool
    equipment_complete: bool
    cleanliness: bool
    notes: Optional[str] = None

class DailyCheckResponse(BaseModel):
    id: str
    ambulance_id: str
    driver_id: str
    driver_name: str
    date: str
    time: str
    fuel_level: str
    oil_status: bool
    tire_condition: bool
    equipment_complete: bool
    cleanliness: bool
    notes: Optional[str] = None
    status: str

class TripStart(BaseModel):
    ambulance_id: str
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
    patient_name: str
    age: int
    gender: str
    case_description: str
    transfer_from: str
    transfer_to: str
    priority: str = "normal"  # urgent, normal

class CaseUpdate(BaseModel):
    status: Optional[str] = None
    assigned_ambulance_id: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    notes: Optional[str] = None

class CaseResponse(BaseModel):
    id: str
    patient_name: str
    age: int
    gender: str
    case_description: str
    transfer_from: str
    transfer_to: str
    priority: str
    status: str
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

class MaintenanceUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    completed_date: Optional[datetime] = None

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

class DashboardStats(BaseModel):
    total_ambulances: int
    active_ambulances: int
    total_drivers: int
    active_trips: int
    pending_cases: int
    pending_maintenance: int

# ==================== HELPER FUNCTIONS ====================

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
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
    user = await db.users.find_one({"username": user_login.username})
    if not user or not verify_password(user_login.password, user["password"]):
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    
    access_token = create_access_token(data={"sub": str(user["_id"]), "role": user["role"]})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": str(user["_id"]),
            "username": user["username"],
            "role": user["role"],
            "name": user["name"]
        }
    }

@api_router.get("/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return {
        "id": str(current_user["_id"]),
        "username": current_user["username"],
        "role": current_user["role"],
        "name": current_user["name"],
        "phone": current_user.get("phone"),
        "created_at": current_user["created_at"]
    }

# Users Management (Admin only)
@api_router.post("/users/create")
async def create_user(user: UserCreate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    # Check if username exists
    existing_user = await db.users.find_one({"username": user.username})
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already exists")
    
    user_dict = {
        "username": user.username,
        "password": hash_password(user.password),
        "role": user.role,
        "name": user.name,
        "phone": user.phone,
        "created_at": datetime.utcnow()
    }
    
    result = await db.users.insert_one(user_dict)
    return {"id": str(result.inserted_id), "message": "User created successfully"}

@api_router.get("/users", response_model=List[UserResponse])
async def get_users(current_user: dict = Depends(require_role(UserRole.ADMIN))):
    users = await db.users.find().to_list(1000)
    return [
        UserResponse(
            id=str(user["_id"]),
            username=user["username"],
            role=user["role"],
            name=user["name"],
            phone=user.get("phone"),
            created_at=user["created_at"]
        )
        for user in users
    ]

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
    ambulance_dict["created_at"] = datetime.utcnow()
    
    result = await db.ambulances.insert_one(ambulance_dict)
    return {"id": str(result.inserted_id), "message": "Ambulance created successfully"}

@api_router.get("/ambulances", response_model=List[AmbulanceResponse])
async def get_ambulances(current_user: dict = Depends(get_current_user)):
    ambulances = await db.ambulances.find().to_list(1000)
    result = []
    
    for amb in ambulances:
        driver_name = None
        if amb.get("assigned_driver_id"):
            driver = await db.users.find_one({"_id": ObjectId(amb["assigned_driver_id"])})
            if driver:
                driver_name = driver["name"]
        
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

@api_router.put("/ambulances/{ambulance_id}/assign-driver")
async def assign_driver(ambulance_id: str, driver_id: str, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    # Verify driver exists and is a driver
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

# Daily Checks (Drivers)
@api_router.post("/daily-checks")
async def create_daily_check(check: DailyCheckCreate, current_user: dict = Depends(require_role(UserRole.DRIVER))):
    # Check if already done today
    today = datetime.utcnow().strftime("%Y-%m-%d")
    existing = await db.daily_checks.find_one({
        "driver_id": str(current_user["_id"]),
        "ambulance_id": check.ambulance_id,
        "date": today
    })
    
    if existing:
        raise HTTPException(status_code=400, detail="Daily check already completed for this ambulance today")
    
    check_dict = check.dict()
    check_dict["driver_id"] = str(current_user["_id"])
    check_dict["driver_name"] = current_user["name"]
    check_dict["date"] = today
    check_dict["time"] = datetime.utcnow().strftime("%H:%M")
    check_dict["status"] = "completed"
    check_dict["created_at"] = datetime.utcnow()
    
    result = await db.daily_checks.insert_one(check_dict)
    return {"id": str(result.inserted_id), "message": "Daily check completed successfully"}

@api_router.get("/daily-checks/today")
async def get_today_checks(current_user: dict = Depends(require_role(UserRole.DRIVER))):
    today = datetime.utcnow().strftime("%Y-%m-%d")
    checks = await db.daily_checks.find({
        "driver_id": str(current_user["_id"]),
        "date": today
    }).to_list(100)
    
    return [DailyCheckResponse(
        id=str(check["_id"]),
        ambulance_id=check["ambulance_id"],
        driver_id=check["driver_id"],
        driver_name=check["driver_name"],
        date=check["date"],
        time=check["time"],
        fuel_level=check["fuel_level"],
        oil_status=check["oil_status"],
        tire_condition=check["tire_condition"],
        equipment_complete=check["equipment_complete"],
        cleanliness=check["cleanliness"],
        notes=check.get("notes"),
        status=check["status"]
    ) for check in checks]

@api_router.get("/daily-checks/history")
async def get_check_history(current_user: dict = Depends(require_role(UserRole.DRIVER, UserRole.ADMIN))):
    query = {}
    if current_user["role"] == UserRole.DRIVER:
        query["driver_id"] = str(current_user["_id"])
    
    checks = await db.daily_checks.find(query).sort("created_at", -1).to_list(100)
    
    return [DailyCheckResponse(
        id=str(check["_id"]),
        ambulance_id=check["ambulance_id"],
        driver_id=check["driver_id"],
        driver_name=check["driver_name"],
        date=check["date"],
        time=check["time"],
        fuel_level=check["fuel_level"],
        oil_status=check["oil_status"],
        tire_condition=check["tire_condition"],
        equipment_complete=check["equipment_complete"],
        cleanliness=check["cleanliness"],
        notes=check.get("notes"),
        status=check["status"]
    ) for check in checks]

# Trips
@api_router.post("/trips/start")
async def start_trip(trip: TripStart, current_user: dict = Depends(require_role(UserRole.DRIVER))):
    # Check if driver has active trip
    active_trip = await db.trips.find_one({
        "driver_id": str(current_user["_id"]),
        "status": "in_progress"
    })
    
    if active_trip:
        raise HTTPException(status_code=400, detail="You already have an active trip")
    
    trip_dict = {
        "ambulance_id": trip.ambulance_id,
        "driver_id": str(current_user["_id"]),
        "driver_name": current_user["name"],
        "departure_time": datetime.utcnow(),
        "arrival_time": None,
        "destination": trip.destination,
        "notes": trip.notes,
        "date": datetime.utcnow().strftime("%Y-%m-%d"),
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
        "arrival_time": datetime.utcnow(),
        "status": "completed"
    }
    
    if trip_end.notes:
        update_data["notes"] = trip_end.notes
    
    await db.trips.update_one(
        {"_id": ObjectId(trip_id)},
        {"$set": update_data}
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
async def get_all_trips(current_user: dict = Depends(require_role(UserRole.ADMIN))):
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
async def create_case(case: CaseCreate, current_user: dict = Depends(require_role(UserRole.CASE_ENTRY, UserRole.ADMIN))):
    case_dict = case.dict()
    case_dict["status"] = "pending"
    case_dict["created_by"] = str(current_user["_id"])
    case_dict["created_by_name"] = current_user["name"]
    case_dict["created_at"] = datetime.utcnow()
    case_dict["assigned_ambulance_id"] = None
    case_dict["assigned_driver_id"] = None
    
    result = await db.cases.insert_one(case_dict)
    return {"id": str(result.inserted_id), "message": "Case created successfully"}

@api_router.get("/cases", response_model=List[CaseResponse])
async def get_cases(current_user: dict = Depends(get_current_user)):
    cases = await db.cases.find().sort("created_at", -1).to_list(100)
    
    result = []
    for case in cases:
        driver_name = None
        if case.get("assigned_driver_id"):
            driver = await db.users.find_one({"_id": ObjectId(case["assigned_driver_id"])})
            if driver:
                driver_name = driver["name"]
        
        result.append(CaseResponse(
            id=str(case["_id"]),
            patient_name=case["patient_name"],
            age=case["age"],
            gender=case["gender"],
            case_description=case["case_description"],
            transfer_from=case["transfer_from"],
            transfer_to=case["transfer_to"],
            priority=case["priority"],
            status=case["status"],
            created_by=case["created_by"],
            created_by_name=case["created_by_name"],
            created_at=case["created_at"],
            assigned_ambulance_id=case.get("assigned_ambulance_id"),
            assigned_driver_id=case.get("assigned_driver_id"),
            assigned_driver_name=driver_name
        ))
    
    return result

@api_router.put("/cases/{case_id}")
async def update_case(case_id: str, case_update: CaseUpdate, current_user: dict = Depends(require_role(UserRole.ADMIN))):
    update_data = {k: v for k, v in case_update.dict().items() if v is not None}
    
    if not update_data:
        raise HTTPException(status_code=400, detail="No data to update")
    
    result = await db.cases.update_one(
        {"_id": ObjectId(case_id)},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Case not found")
    
    return {"message": "Case updated successfully"}

# Maintenance
@api_router.post("/maintenance")
async def create_maintenance(maintenance: MaintenanceCreate, current_user: dict = Depends(require_role(UserRole.MAINTENANCE, UserRole.ADMIN))):
    maintenance_dict = maintenance.dict()
    maintenance_dict["status"] = "pending"
    maintenance_dict["reported_by"] = str(current_user["_id"])
    maintenance_dict["reported_by_name"] = current_user["name"]
    maintenance_dict["reported_date"] = datetime.utcnow()
    maintenance_dict["completed_date"] = None
    maintenance_dict["notes"] = None
    
    result = await db.maintenance.insert_one(maintenance_dict)
    return {"id": str(result.inserted_id), "message": "Maintenance report created successfully"}

@api_router.get("/maintenance", response_model=List[MaintenanceResponse])
async def get_maintenance(current_user: dict = Depends(get_current_user)):
    reports = await db.maintenance.find().sort("reported_date", -1).to_list(100)
    
    result = []
    for report in reports:
        ambulance = await db.ambulances.find_one({"_id": ObjectId(report["ambulance_id"])})
        ambulance_number = ambulance["vehicle_number"] if ambulance else "Unknown"
        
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
            images=report.get("images")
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

# Dashboard
@api_router.get("/dashboard/stats")
async def get_dashboard_stats(current_user: dict = Depends(require_role(UserRole.ADMIN))):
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
    admin = await db.users.find_one({"username": "admin"})
    if not admin:
        admin_user = {
            "username": "admin",
            "password": hash_password("admin123"),
            "role": UserRole.ADMIN,
            "name": "مدير النظام",
            "phone": None,
            "created_at": datetime.utcnow()
        }
        await db.users.insert_one(admin_user)
        logger.info("Admin user created: username=admin, password=admin123")
