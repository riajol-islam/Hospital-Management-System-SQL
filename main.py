import os
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import pymysql
from pymysql.cursors import DictCursor

app = FastAPI(title="Hospital Management System API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_connection():
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = int(os.getenv("DB_PORT", "3306"))
    db_user = os.getenv("DB_USER", "root")
    db_password = os.getenv("DB_PASSWORD", "")
    db_name = os.getenv("DB_NAME", "hospital_db")
    use_ssl = os.getenv("DB_SSL", "true").lower() in ("1", "true", "yes")

    conn_kwargs = {
        "host": db_host,
        "port": db_port,
        "user": db_user,
        "password": db_password,
        "database": db_name,
        "cursorclass": DictCursor,
        "autocommit": True,
    }
    if use_ssl:
        conn_kwargs["ssl"] = {"ssl": {}}

    return pymysql.connect(**conn_kwargs)


# Pydantic Models
class DoctorCreate(BaseModel):
    doctor_name: str
    specialization: str
    phone: Optional[str] = None
    consultation_fee: float = 500.00
    available_days: str = "Sat-Thu"


class PatientCreate(BaseModel):
    patient_name: str
    age: int
    gender: str
    phone: Optional[str] = None
    blood_group: Optional[str] = None


class AppointmentCreate(BaseModel):
    patient_id: int
    doctor_id: int
    appointment_date: str  # YYYY-MM-DD
    status: str = "Scheduled"
    total_amount: Optional[float] = None


class BillingStatusUpdate(BaseModel):
    payment_status: str  # Paid / Unpaid


@app.get("/api/health")
def health_check():
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                row = cur.fetchone()
        return {"status": "healthy", "database": "connected", "check": row["ok"]}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"DB connection failed: {exc}")


@app.get("/api/dashboard")
def get_dashboard():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM doctors")
            doctors_count = cur.fetchone()["total"]

            cur.execute("SELECT COUNT(*) AS total FROM patients")
            patients_count = cur.fetchone()["total"]

            cur.execute("SELECT COUNT(*) AS total FROM appointments")
            appointments_count = cur.fetchone()["total"]

            cur.execute(
                "SELECT COALESCE(SUM(total_amount), 0) AS revenue "
                "FROM billings WHERE payment_status = 'Paid'"
            )
            paid_revenue = float(cur.fetchone()["revenue"])

            cur.execute(
                "SELECT COALESCE(SUM(total_amount), 0) AS due_amount "
                "FROM billings WHERE payment_status = 'Unpaid'"
            )
            unpaid_amount = float(cur.fetchone()["due_amount"])

    return {
        "doctors": doctors_count,
        "patients": patients_count,
        "appointments": appointments_count,
        "paid_revenue": paid_revenue,
        "unpaid_amount": unpaid_amount,
    }


@app.get("/api/doctors")
def list_doctors():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM doctors ORDER BY doctor_id DESC")
            return cur.fetchall()


@app.post("/api/doctors", status_code=201)
def create_doctor(payload: DoctorCreate):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO doctors (doctor_name, specialization, phone, consultation_fee, available_days)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    payload.doctor_name,
                    payload.specialization,
                    payload.phone,
                    payload.consultation_fee,
                    payload.available_days,
                ),
            )
            new_id = cur.lastrowid
            cur.execute("SELECT * FROM doctors WHERE doctor_id = %s", (new_id,))
            return cur.fetchone()


@app.get("/api/patients")
def list_patients():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM patients ORDER BY patient_id DESC")
            return cur.fetchall()


@app.post("/api/patients", status_code=201)
def create_patient(payload: PatientCreate):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO patients (patient_name, age, gender, phone, blood_group)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    payload.patient_name,
                    payload.age,
                    payload.gender,
                    payload.phone,
                    payload.blood_group,
                ),
            )
            new_id = cur.lastrowid
            cur.execute("SELECT * FROM patients WHERE patient_id = %s", (new_id,))
            return cur.fetchone()


@app.get("/api/appointments")
def list_appointments():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    a.appointment_id,
                    a.appointment_date,
                    a.status,
                    p.patient_id,
                    p.patient_name,
                    d.doctor_id,
                    d.doctor_name,
                    d.specialization,
                    b.billing_id,
                    b.total_amount,
                    b.payment_status
                FROM appointments a
                JOIN patients p ON a.patient_id = p.patient_id
                JOIN doctors d ON a.doctor_id = d.doctor_id
                LEFT JOIN billings b ON a.appointment_id = b.appointment_id
                ORDER BY a.appointment_id DESC
                """
            )
            return cur.fetchall()


@app.post("/api/appointments", status_code=201)
def create_appointment(payload: AppointmentCreate):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT consultation_fee FROM doctors WHERE doctor_id = %s",
                (payload.doctor_id,),
            )
            doc = cur.fetchone()
            if not doc:
                raise HTTPException(status_code=404, detail="Doctor not found")

            cur.execute(
                "SELECT patient_id FROM patients WHERE patient_id = %s",
                (payload.patient_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Patient not found")

            cur.execute(
                """
                INSERT INTO appointments (patient_id, doctor_id, appointment_date, status)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    payload.patient_id,
                    payload.doctor_id,
                    payload.appointment_date,
                    payload.status,
                ),
            )
            appt_id = cur.lastrowid

            fee = (
                payload.total_amount
                if payload.total_amount is not None
                else float(doc["consultation_fee"])
            )
            cur.execute(
                """
                INSERT INTO billings (appointment_id, total_amount, payment_status)
                VALUES (%s, %s, 'Unpaid')
                """,
                (appt_id, fee),
            )

            return {"appointment_id": appt_id, "message": "Appointment and billing created"}


@app.patch("/api/billings/{billing_id}")
def update_billing_status(billing_id: int, payload: BillingStatusUpdate):
    if payload.payment_status not in ("Paid", "Unpaid"):
        raise HTTPException(status_code=400, detail="Invalid payment status")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE billings SET payment_status = %s WHERE billing_id = %s",
                (payload.payment_status, billing_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Billing record not found")
            cur.execute("SELECT * FROM billings WHERE billing_id = %s", (billing_id,))
            return cur.fetchone()


static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
def serve_frontend():
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "Hospital Management System API is running. Visit /docs"}
