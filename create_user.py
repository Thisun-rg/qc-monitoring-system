import os
import bcrypt
import mysql.connector

conn = mysql.connector.connect(
    host=os.getenv("QC_DB_HOST", "localhost"),
    port=int(os.getenv("QC_DB_PORT", "3306")),
    user="qc_admin",
    password="AdminStrongPass#1",
    database=os.getenv("QC_DB_NAME", "qc_monitor_db"),
)

cur = conn.cursor()

def upsert_user(username, password, role):
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    cur.execute(
        """
        INSERT INTO users (username, password_hash, role)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE password_hash=VALUES(password_hash), role=VALUES(role)
        """,
        (username, pw_hash, role),
    )
    conn.commit()

upsert_user("admin1", "admin123", "QC_ADMIN")
upsert_user("lab1", "lab123", "LAB_USER")
upsert_user("engineer1", "eng123", "ENGINEER")

print("✅ Users created/updated successfully.")
conn.close()
