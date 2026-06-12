"""
check_connection.py — Verifikasi koneksi ke SingleStore Docker
Jalankan: python check_connection.py
"""
import os, sys
from dotenv import load_dotenv

load_dotenv()

print("=" * 55)
print("  MediStock QA — Cek Koneksi Docker")
print("=" * 55)

# Cek library
print("\n[1/3] Cek library ...")
for lib in ["singlestoredb", "pandas", "streamlit", "google.generativeai", "plotly"]:
    try:
        __import__(lib.replace("-","_").replace(".",".")); print(f"  ✅  {lib}")
    except ImportError:
        print(f"  ❌  {lib}  ← pip install {lib}")

# Cek koneksi
print("\n[2/3] Koneksi ke SingleStore Docker ...")
import singlestoredb as s2, pandas as pd

cfg = {
    "host":     os.getenv("SINGLESTORE_HOST",     "localhost"),
    "port":     int(os.getenv("SINGLESTORE_PORT", "3306")),
    "user":     os.getenv("SINGLESTORE_USER",     "root"),
    "password": os.getenv("SINGLESTORE_PASSWORD", "admin123"),
}
try:
    conn = s2.connect(**cfg)
    print(f"  ✅  Konek ke {cfg['host']}:{cfg['port']}")
except Exception as e:
    print(f"  ❌  Gagal: {e}")
    print("\n  Pastikan: docker-compose up -d && tunggu 30 detik")
    sys.exit(1)

# Cek database & tabel target
print("\n[3/3] Verifikasi hospital_inventory.medical_inventory ...")
cur = conn.cursor()
try:
    cur.execute("USE `hospital_inventory`")
    print("  ✅  Database hospital_inventory ditemukan")
except Exception as e:
    print(f"  ❌  Database hospital_inventory tidak ada: {e}")
    cur.execute("SHOW DATABASES")
    dbs = [r[0] for r in cur.fetchall()]
    print(f"  Database yang ada: {dbs}")
    conn.close(); sys.exit(1)

try:
    cur.execute("SELECT COUNT(*) FROM `medical_inventory`")
    n = cur.fetchone()[0]
    print(f"  ✅  Tabel medical_inventory ditemukan — {n:,} baris")
except Exception as e:
    print(f"  ❌  Tabel medical_inventory tidak ada: {e}")
    cur.execute("SHOW TABLES")
    tables = [r[0] for r in cur.fetchall()]
    print(f"  Tabel yang ada: {tables}")
    conn.close(); sys.exit(1)

# Sample data
cur.execute("SELECT * FROM `medical_inventory` LIMIT 1")
cols = [d[0] for d in cur.description]
row  = cur.fetchone()
print(f"\n  Kolom ({len(cols)}): {', '.join(cols)}")
print("\n  Sample baris pertama:")
for c, v in zip(cols, row):
    print(f"    {c:<22} = {v}")

# Cek .env
print("\n" + "=" * 55)
print("  STATUS .env KAMU:")
print("=" * 55)
env_db  = os.getenv("SINGLESTORE_DATABASE", "")
env_tbl = os.getenv("SINGLESTORE_TABLE",    "")

if env_db == "hospital_inventory" and env_tbl == "medical_inventory":
    print("  ✅  .env sudah benar! Langsung jalankan:")
    print("      streamlit run app.py")
else:
    print("  ⚠️  Update .env kamu dengan nilai berikut:\n")
    print("  SINGLESTORE_HOST=localhost")
    print("  SINGLESTORE_PORT=3306")
    print("  SINGLESTORE_USER=root")
    print("  SINGLESTORE_PASSWORD=admin123")
    print("  SINGLESTORE_DATABASE=hospital_inventory")
    print("  SINGLESTORE_TABLE=medical_inventory")
    print(f"  GEMINI_API_KEY={os.getenv('GEMINI_API_KEY','your_key_here')}")

conn.close()
print("\n  Selesai.\n")
