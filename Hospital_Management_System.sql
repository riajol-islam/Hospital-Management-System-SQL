  
 SELECT p.patient_name, d.doctor_name, d.specialization, b.total_amount, b.payment_status
FROM patients p
JOIN appointments a ON p.patient_id = a.patient_id
JOIN doctors d ON a.doctor_id = d.doctor_id
JOIN billings b ON a.appointment_id = b.appointment_id;