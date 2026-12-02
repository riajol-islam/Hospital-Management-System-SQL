# 🏥 Hospital Management System

[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Bootstrap 5](https://img.shields.io/badge/Frontend-Bootstrap%205-7952B3?style=flat-square&logo=bootstrap&logoColor=white)](https://getbootstrap.com/)
[![TiDB Cloud](https://img.shields.io/badge/Database-TiDB%20Cloud%20%28MySQL%29-E11D48?style=flat-square&logo=mysql&logoColor=white)](https://tidbcloud.com/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)

A full-stack **Hospital Management System** built with **FastAPI**, **Bootstrap 5**, and **TiDB Cloud (MySQL-compatible)**, designed with JWT authentication, `bcrypt` password hashing, Role-Based Access Control (RBAC), Pydantic input validation, and activity auditing via `audit_logs`.

## 🌐 Live Demo
- **Deployed App:** [https://hospital-management-system-sql-1.onrender.com](https://hospital-management-system-sql-1.onrender.com)

---

## ✨ Key Features

- **JWT Authentication & Password Hashing:** Secure login flow with JSON Web Tokens and `bcrypt`-hashed credentials.
- **Role-Based Access Control (RBAC):** Granular access control across `admin`, `receptionist`, `billing`, and `doctor` roles.
- **Input Validation & Audit Trail:** Request schema validation with Pydantic alongside system activity tracking in the `audit_logs` table.
- **Interactive Frontend:** Clean UI in `static/index.html` using Bootstrap 5, login overlay, and an `authFetch` wrapper that automatically attaches Bearer tokens.
- **Automated Backup Workflow Included:** Includes `.github/workflows/db-backup.yml` configured for scheduled `mysqldump` backups (optional/configurable depending on deployment environment).

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend API** | FastAPI + Uvicorn | RESTful endpoints, auth middleware, RBAC & Pydantic validation |
| **Frontend UI** | HTML5, CSS3, Bootstrap 5, Vanilla JS | Responsive dashboard, login overlay, and `authFetch` helper |
| **Database** | TiDB Cloud (MySQL) | Relational storage for core hospital tables, `users`, and `audit_logs` |
| **Automation** | GitHub Actions | Scheduled database backup workflow (`db-backup.yml`) |

---

## 📁 Project Structure

```text
Hospital-Management-System-SQL/
├── .github/
│   └── workflows/
│       └── db-backup.yml          # Automated database backup workflow
├── static/
│   └── index.html                 # Frontend UI with login modal & authFetch
├── Hospital_Management_System.sql # Base SQL schema & tables
├── main.py                        # FastAPI app, JWT/RBAC logic & routes
├── requirements.txt               # Python dependencies
└── README.md                      # Project documentation
