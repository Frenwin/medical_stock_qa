import pymysql

conn = pymysql.connect(
    host="localhost",
    port=3306,
    user="root",
    password="admin123",  # sesuaikan
    database="hospital_inventory"
)

cursor = conn.cursor()

cursor.execute(
    "SELECT COUNT(*) FROM medical_inventory"
)

print(cursor.fetchone())