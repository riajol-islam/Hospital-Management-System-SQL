import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

import bcrypt
import jwt
import pymysql
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

load_dotenv()

app = FastAPI(title="Hospital Management System (Production)")

# CORS Configuration
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Security Config
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-this-to-a-long-random-secret-key-in-render")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 12

security = HTTPBearer()


def hash_password(plain_password: str) -> str:
    password_bytes = plain_password.encode("utf-8")[:72]
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    try:
        password_bytes = plain_password.encode("utf-8")[:72]
        if not stored_hash.startswith(("$2a$", "$2b$", "$2y$")):
            return plain_password == stored_hash
        return bcrypt.checkpw(password_bytes, stored_hash.encode("utf-8"))
    except Exception:
        return False


# Database Connection
def get_db():
    ssl_enabled = os.getenv("DB_SSL", "true").lower() == "true"
    ssl_config = {"ssl": {}} if ssl_enabled else None
    return pymysql.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 4000)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "hospital_db"),
        cursorclass=pymysql.cursors.DictCursor,
        ssl=ssl_config,
        autocommit=False,
    )


# ----------------- Pydantic Schemas (Input Validation) -----------------
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, max_length=100)
    role: Literal["admin", "receptionist", "billing", "doctor"]


class PatientCreate(BaseModel):
    patient_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=0, le=130)
    gender: Literal["Male", "Female", "Other"]
    phone: str = Field(..., min_length=7, max_length=20)
    blood_group: Literal["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        if not re.match(r"^[0-9+\-\s()]{7,20}$", v.strip()):
            raise ValueError("Invalid phone number format")
        return v.strip()


class DoctorCreate(BaseModel):
    doctor_name: str = Field(..., min_length=2, max_length=100)
    specialization: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., min_length=7, max_length=20)
    consultation_fee: float = Field(..., gt=0, le=100000)
    available_days: str = Field(default="Sat-Thu", max_length=100)


class AppointmentCreate(BaseModel):
    patient_id: int = Field(..., gt=0)
    doctor_id: int = Field(..., gt=0)
    appointment_date: date


# ----------------- Auth Helpers -----------------
def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: Optional[str] = payload.get("sub")
        role: Optional[str] = payload.get("role")
        if not username or not role:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
        return {"username": username, "role": role}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired, login again")
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")


def require_roles(*allowed_roles: str):
    def role_checker(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied for role '{user['role']}'",
            )
        return user
    return role_checker


def log_action(cursor, username: str, action: str):
    cursor.execute("INSERT INTO audit_logs (username, action) VALUES (%s, %s)", (username, action))


# ----------------- Startup: Sync / Create Default Admin -----------------
@app.on_event("startup")
def seed_default_admin():
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            default_pass = os.getenv("INITIAL_ADMIN_PASSWORD", "Admin@1234")
            hashed = hash_password(default_pass)
            cursor.execute("SELECT user_id FROM users WHERE username = %s", ("admin",))
            if cursor.fetchone():
                cursor.execute(
                    "UPDATE users SET password_hash = %s, is_active = 1 WHERE username = %s",
                    (hashed, "admin"),
                )
            else:
                cursor.execute(
                    "INSERT INTO users (username, full_name, password_hash, role, is_active) VALUES (%s, %s, %s, %s, 1)",
                    ("admin", "System Administrator", hashed, "admin"),
                )
        conn.commit()
    except Exception as e:
        print(f"Startup admin seed warning: {e}")
    finally:
        if conn:
            conn.close()


# ----------------- Auth Endpoints -----------------
@app.post("/api/login")
def login(payload: LoginRequest):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT username, full_name, password_hash, role, is_active FROM users WHERE username = %s",
                (payload.username.strip(),),
            )
            user = cursor.fetchone()
            if not user or not user["is_active"] or not verify_password(payload.password, user["password_hash"]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid username or password",
                )

            token = create_access_token({"sub": user["username"], "role": user["role"]})
            log_action(cursor, user["username"], "Logged in")
        conn.commit()
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "username": user["username"],
                "full_name": user["full_name"],
                "role": user["role"],
            },
        }
    finally:
        conn.close()


@app.post("/api/users")
def create_staff_user(payload: UserCreate, current_user: dict = Depends(require_roles("admin"))):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            hashed = hash_password(payload.password)
            cursor.execute(
                "INSERT INTO users (username, full_name, password_hash, role) VALUES (%s, %s, %s, %s)",
                (payload.username, payload.full_name, hashed, payload.role),
            )
            log_action(cursor, current_user["username"], f"Created user {payload.username} ({payload.role})")
        conn.commit()
        return {"message": "Staff user created successfully"}
    except pymysql.IntegrityError:
        conn.rollback()
        raise HTTPException(status_code=400, detail="Username already exists")
    finally:
        conn.close()


# ----------------- Protected Hospital Endpoints -----------------
@app.get("/api/dashboard")
def get_dashboard(current_user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS count FROM doctors")
            doctors_count = cursor.fetchone()["count"]

            cursor.execute("SELECT COUNT(*) AS count FROM patients")
            patients_count = cursor.fetchone()["count"]

            cursor.execute("SELECT COUNT(*) AS count FROM appointments")
            appointments_count = cursor.fetchone()["count"]

            cursor.execute("SELECT COALESCE(SUM(total_amount), 0) AS revenue FROM billings WHERE payment_status = 'Paid'")
            paid_revenue = float(cursor.fetchone()["revenue"])

            cursor.execute("SELECT * FROM doctors ORDER BY doctor_id DESC")
            doctors = cursor.fetchall()

            cursor.execute("SELECT * FROM patients ORDER BY patient_id DESC")
            patients = cursor.fetchall()

            cursor.execute("""
                SELECT a.appointment_id, p.patient_name, d.doctor_name, d.specialization,
                       a.appointment_date, a.status, b.billing_id, b.total_amount, b.payment_status
                FROM appointments a
                JOIN patients p ON a.patient_id = p.patient_id
                JOIN doctors d ON a.doctor_id = d.doctor_id
                LEFT JOIN billings b ON a.appointment_id = b.appointment_id
                ORDER BY a.appointment_id DESC
            """)
            overview = cursor.fetchall()

        return {
            "stats": {
                "doctors": doctors_count,
                "patients": patients_count,
                "appointments": appointments_count,
                "paid_revenue": paid_revenue,
            },
            "doctors": doctors,
            "patients": patients,
            "overview": overview,
        }
    finally:
        conn.close()


@app.post("/api/patients")
def add_patient(
    payload: PatientCreate,
    current_user: dict = Depends(require_roles("admin", "receptionist")),
):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO patients (patient_name, age, gender, phone, blood_group) VALUES (%s, %s, %s, %s, %s)",
                (payload.patient_name, payload.age, payload.gender, payload.phone, payload.blood_group),
            )
            log_action(cursor, current_user["username"], f"Registered patient {payload.patient_name}")
        conn.commit()
        return {"message": "Patient registered"}
    finally:
        conn.close()


@app.post("/api/doctors")
def add_doctor(
    payload: DoctorCreate,
    current_user: dict = Depends(require_roles("admin")),
):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO doctors (doctor_name, specialization, phone, consultation_fee, available_days) VALUES (%s, %s, %s, %s, %s)",
                (payload.doctor_name, payload.specialization, payload.phone, payload.consultation_fee, payload.available_days),
            )
            log_action(cursor, current_user["username"], f"Added doctor {payload.doctor_name}")
        conn.commit()
        return {"message": "Doctor added"}
    finally:
        conn.close()


@app.post("/api/appointments")
def create_appointment(
    payload: AppointmentCreate,
    current_user: dict = Depends(require_roles("admin", "receptionist")),
):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT consultation_fee FROM doctors WHERE doctor_id = %s", (payload.doctor_id,))
            doctor = cursor.fetchone()
            if not doctor:
                raise HTTPException(status_code=404, detail="Doctor not found")

            cursor.execute("SELECT patient_id FROM patients WHERE patient_id = %s", (payload.patient_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Patient not found")

            cursor.execute(
                "INSERT INTO appointments (patient_id, doctor_id, appointment_date, status) VALUES (%s, %s, %s, 'Scheduled')",
                (payload.patient_id, payload.doctor_id, payload.appointment_date),
            )
            appointment_id = cursor.lastrowid

            cursor.execute(
                "INSERT INTO billings (appointment_id, total_amount, payment_status) VALUES (%s, %s, 'Unpaid')",
                (appointment_id, doctor["consultation_fee"]),
            )
            log_action(cursor, current_user["username"], f"Created appointment #{appointment_id}")
        conn.commit()
        return {"message": "Appointment and bill created"}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.put("/api/billings/{billing_id}/pay")
def mark_bill_paid(
    billing_id: int,
    current_user: dict = Depends(require_roles("admin", "billing")),
):
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute("UPDATE billings SET payment_status = 'Paid' WHERE billing_id = %s", (billing_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Billing record not found")
            log_action(cursor, current_user["username"], f"Marked billing #{billing_id} as Paid")
        conn.commit()
        return {"message": "Payment marked as Paid"}
    finally:
        conn.close()


# Serve Frontend
if os.path.exists("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def serve_index():
    return FileResponse("static/index.html")
