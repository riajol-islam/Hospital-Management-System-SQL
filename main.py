import hashlib
import hmac
import os
import secrets
from datetime import date
from typing import Literal, Optional

import pymysql
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Hospital Management System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

ACTIVE_TOKENS: dict[str, dict] = {}


def get_db():
    ssl_enabled = os.getenv("DB_SSL", "true").lower() == "true"
    ssl_config = {"ssl": {}} if ssl_enabled else None
    return pymysql.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "hospital_db"),
        cursorclass=pymysql.cursors.DictCursor,
        ssl=ssl_config,
        autocommit=False,
    )


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        salt, expected_hex = stored_hash.split("$", 1)
        dk = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 120_000
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def write_audit_log(cursor, username: str, action: str):
    cursor.execute(
        "INSERT INTO audit_logs (username, action) VALUES (%s, %s)",
        (username, action),
    )


def ensure_default_users():
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute("SHOW TABLES LIKE 'users'")
            if not cursor.fetchone():
                return

            defaults = [
                ("admin", "System Admin", hash_password("Admin@1234"), "admin"),
                ("reception", "Front Desk", hash_password("Recep@1234"), "receptionist"),
                ("billing", "Billing Desk", hash_password("Bill@1234"), "billing"),
                ("doctor", "Duty Doctor", hash_password("Doc@1234"), "doctor"),
            ]
            for username, full_name, pwd_hash, role in defaults:
                cursor.execute(
                    """
                    INSERT INTO users (username, full_name, password_hash, role, is_active)
                    VALUES (%s, %s, %s, %s, 1)
                    ON DUPLICATE KEY UPDATE
                        full_name = VALUES(full_name),
                        password_hash = VALUES(password_hash),
                        role = VALUES(role),
                        is_active = 1
                    """,
                    (username, full_name, pwd_hash, role),
                )
        conn.commit()
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"Startup seed warning: {exc}")
    finally:
        if conn:
            conn.close()


@app.on_event("startup")
def on_startup():
    ensure_default_users()


class LoginRequest(BaseModel):
    username: str
    password: str


class PatientCreate(BaseModel):
    patient_name: str = Field(..., min_length=1, max_length=100)
    age: int = Field(..., ge=0, le=150)
    gender: Literal["Male", "Female", "Other"]
    phone: str = Field(..., min_length=5, max_length=20)
    blood_group: Literal["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]


class DoctorCreate(BaseModel):
    doctor_name: str = Field(..., min_length=1, max_length=100)
    specialization: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=5, max_length=20)
    consultation_fee: float = Field(..., gt=0)
    available_days: str = Field(default="Sat-Thu", max_length=100)


class AppointmentCreate(BaseModel):
    patient_id: int
    doctor_id: int
    appointment_date: date


class BillingPayRequest(BaseModel):
    payment_status: Literal["Unpaid", "Paid"]


def get_current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    token = authorization.split(" ", 1)[1].strip()
    user = ACTIVE_TOKENS.get(token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token",
        )
    return user


def require_roles(*allowed_roles: str):
    def role_checker(current_user: dict = Depends(get_current_user)):
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission for this action",
            )
        return current_user

    return role_checker


@app.get("/")
def serve_home():
    index_path = os.path.join("static", "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path)
    return {"message": "Hospital Management System API is running"}


@app.get("/health")
def health():
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 AS db_ok")
            row = cursor.fetchone()
        return {"status": "ok", "db": row}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()


@app.post("/api/login")
def login(payload: LoginRequest):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT user_id, username, full_name, password_hash, role, is_active
                FROM users
                WHERE username = %s
                """,
                (payload.username.strip(),),
            )
            user = cursor.fetchone()

        if not user or not user.get("is_active"):
            raise HTTPException(status_code=401, detail="Invalid username or password")

        if not verify_password(payload.password, user.get("password_hash", "")):
            raise HTTPException(status_code=401, detail="Invalid username or password")

        token = secrets.token_urlsafe(32)
        session_data = {
            "user_id": user["user_id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"],
        }
        ACTIVE_TOKENS[token] = session_data

        return {
            "access_token": token,
            "token_type": "bearer",
            "user": session_data,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()


@app.get("/api/me")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@app.get("/api/patients")
def list_patients(current_user: dict = Depends(get_current_user)):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM patients ORDER BY patient_id DESC")
            return cursor.fetchall()
    finally:
        if conn:
            conn.close()


@app.post("/api/patients", status_code=201)
def create_patient(
    payload: PatientCreate,
    current_user: dict = Depends(require_roles("admin", "receptionist")),
):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO patients (patient_name, age, gender, phone, blood_group)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    payload.patient_name.strip(),
                    payload.age,
                    payload.gender,
                    payload.phone.strip(),
                    payload.blood_group,
                ),
            )
            patient_id = cursor.lastrowid
            write_audit_log(
                cursor, current_user["username"], f"Created patient #{patient_id}"
            )
        conn.commit()
        return {"patient_id": patient_id, "message": "Patient created"}
    except Exception as exc:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()


@app.get("/api/doctors")
def list_doctors(current_user: dict = Depends(get_current_user)):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM doctors ORDER BY doctor_id DESC")
            return cursor.fetchall()
    finally:
        if conn:
            conn.close()


@app.post("/api/doctors", status_code=201)
def create_doctor(
    payload: DoctorCreate,
    current_user: dict = Depends(require_roles("admin")),
):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO doctors (doctor_name, specialization, phone, consultation_fee, available_days)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    payload.doctor_name.strip(),
                    payload.specialization.strip(),
                    payload.phone.strip(),
                    payload.consultation_fee,
                    payload.available_days.strip(),
                ),
            )
            doctor_id = cursor.lastrowid
            write_audit_log(
                cursor, current_user["username"], f"Added doctor #{doctor_id}"
            )
        conn.commit()
        return {"doctor_id": doctor_id, "message": "Doctor added"}
    except Exception as exc:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()


@app.get("/api/appointments")
def list_appointments(current_user: dict = Depends(get_current_user)):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.appointment_id, a.appointment_date, a.status,
                       p.patient_id, p.patient_name,
                       d.doctor_id, d.doctor_name, d.specialization
                FROM appointments a
                JOIN patients p ON a.patient_id = p.patient_id
                JOIN doctors d ON a.doctor_id = d.doctor_id
                ORDER BY a.appointment_id DESC
                """
            )
            return cursor.fetchall()
    finally:
        if conn:
            conn.close()


@app.post("/api/appointments", status_code=201)
def create_appointment_and_bill(
    payload: AppointmentCreate,
    current_user: dict = Depends(require_roles("admin", "receptionist")),
):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT patient_id FROM patients WHERE patient_id = %s",
                (payload.patient_id,),
            )
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Patient not found")

            cursor.execute(
                "SELECT doctor_id, consultation_fee FROM doctors WHERE doctor_id = %s",
                (payload.doctor_id,),
            )
            doctor = cursor.fetchone()
            if not doctor:
                raise HTTPException(status_code=404, detail="Doctor not found")

            cursor.execute(
                """
                INSERT INTO appointments (patient_id, doctor_id, appointment_date, status)
                VALUES (%s, %s, %s, 'Scheduled')
                """,
                (payload.patient_id, payload.doctor_id, payload.appointment_date),
            )
            appointment_id = cursor.lastrowid

            cursor.execute(
                """
                INSERT INTO billings (appointment_id, total_amount, payment_status)
                VALUES (%s, %s, 'Unpaid')
                """,
                (appointment_id, doctor["consultation_fee"]),
            )
            billing_id = cursor.lastrowid

            write_audit_log(
                cursor,
                current_user["username"],
                f"Created appointment #{appointment_id} & bill #{billing_id}",
            )
        conn.commit()
        return {
            "appointment_id": appointment_id,
            "billing_id": billing_id,
            "total_amount": float(doctor["consultation_fee"]),
            "message": "Appointment and initial billing created",
        }
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except Exception as exc:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()


@app.get("/api/billings")
def list_billings(current_user: dict = Depends(get_current_user)):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT b.billing_id, b.appointment_id, b.total_amount, b.payment_status,
                       p.patient_name, d.doctor_name
                FROM billings b
                JOIN appointments a ON b.appointment_id = a.appointment_id
                JOIN patients p ON a.patient_id = p.patient_id
                JOIN doctors d ON a.doctor_id = d.doctor_id
                ORDER BY b.billing_id DESC
                """
            )
            return cursor.fetchall()
    finally:
        if conn:
            conn.close()


@app.patch("/api/billings/{billing_id}")
def update_billing_status(
    billing_id: int,
    payload: BillingPayRequest,
    current_user: dict = Depends(require_roles("admin", "billing")),
):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT billing_id FROM billings WHERE billing_id = %s",
                (billing_id,),
            )
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Billing record not found")

            cursor.execute(
                "UPDATE billings SET payment_status = %s WHERE billing_id = %s",
                (payload.payment_status, billing_id),
            )
            write_audit_log(
                cursor,
                current_user["username"],
                f"Updated bill #{billing_id} status to {payload.payment_status}",
            )
        conn.commit()
        return {"billing_id": billing_id, "payment_status": payload.payment_status}
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except Exception as exc:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if conn:
            conn.close()
