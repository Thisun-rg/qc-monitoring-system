# db.py
import os
import mysql.connector
from mysql.connector import Error

def get_conn():
    return mysql.connector.connect(
        host=os.getenv("QC_DB_HOST", "localhost"),
        port=int(os.getenv("QC_DB_PORT", "3306")),
        user=os.getenv("QC_DB_USER", "qc_engineer"),
        password=os.getenv("QC_DB_PASSWORD", ""),
        database=os.getenv("QC_DB_NAME", "qc_monitor_db"),
    )

def fetchall(query, params=None):
    conn = get_conn()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(query, params or ())
        rows = cur.fetchall()
        return rows
    finally:
        conn.close()

def execute(query, params=None):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(query, params or ())
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()
