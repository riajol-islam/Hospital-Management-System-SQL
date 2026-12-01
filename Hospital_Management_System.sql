 CREATE DATABASE IF NOT EXISTS hospital_db;
USE hospital_db;

-- 1. Doctors Table
CREATE TABLE IF NOT EXISTS doctors (
    doctor_id INT AUTO_INCREMENT PRIMARY KEY,
    doctor_name VARCHAR(100) NOT NULL,
    specialization VARCHAR(100) NOT NULL,
    phone VARCHAR(20),
    consultation_fee DECIMAL(10, 2) DEFAULT 500.00,
    available_days VARCHAR(100) DEFAULT 'Sat-Thu'
);

-- 2. Patients Table
CREATE TABLE IF NOT EXISTS patients (
    patient_id INT AUTO_INCREMENT PRIMARY KEY,
    patient_name VARCHAR(100) NOT NULL,
    age INT NOT NULL,
    gender VARCHAR(10) NOT NULL,
    phone VARCHAR(20),
    blood_group VARCHAR(5)
);

-- 3. Appointments Table
CREATE TABLE IF NOT EXISTS appointments (
    appointment_id INT AUTO_INCREMENT PRIMARY KEY,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    appointment_date DATE NOT NULL,
    status VARCHAR(20) DEFAULT 'Scheduled',
    FOREIGN KEY (patient_id) REFERENCES patients(patient_id) ON DELETE CASCADE,
    FOREIGN KEY (doctor_id) REFERENCES doctors(doctor_id) ON DELETE CASCADE
);

-- 4. Billings Table
CREATE TABLE IF NOT EXISTS billings (
    billing_id INT AUTO_INCREMENT PRIMARY KEY,
    appointment_id INT NOT NULL,
    total_amount DECIMAL(10, 2) NOT NULL,
    payment_status VARCHAR(20) DEFAULT 'Unpaid',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (appointment_id) REFERENCES appointments(appointment_id) ON DELETE CASCADE
);

-- Sample Seed Data
INSERT INTO doctors (doctor_name, specialization, phone, consultation_fee, available_days) VALUES
('Dr. Ayesha Rahman', 'Cardiology', '01711-000111', 1200.00, 'Sun, Tue, Thu'),
('Dr. Tanvir Ahmed', 'Neurology', '01711-000222', 1500.00, 'Sat, Mon, Wed'),
('Dr. Farhana Islam', 'General Surgery', '01711-000333', 1000.00, 'Sat-Wed'),
('Dr. Mahbubur Rahman', 'Orthopedics', '01711-000444', 900.00, 'Sun, Mon, Thu');

INSERT INTO patients (patient_name, age, gender, phone, blood_group) VALUES
('Rahim Uddin', 45, 'Male', '01812-111222', 'B+'),
('Nusrat Jahan', 32, 'Female', '01812-333444', 'O+'),
('Kamrul Hasan', 58, 'Male', '01812-555666', 'A+'),
('Sadia Akter', 27, 'Female', '01812-777888', 'AB+');

INSERT INTO appointments (patient_id, doctor_id, appointment_date, status) VALUES
(1, 1, '2026-12-02', 'Completed'),
(2, 2, '2026-12-03', 'Scheduled'),
(3, 3, '2026-12-04', 'Scheduled');

INSERT INTO billings (appointment_id, total_amount, payment_status) VALUES
(1, 1200.00, 'Paid'),
(2, 1500.00, 'Unpaid'),
(3, 1000.00, 'Unpaid');
