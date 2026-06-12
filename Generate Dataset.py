import pandas as pd
import numpy as np
from faker import Faker
from datetime import datetime, timedelta
import random

fake = Faker('id_ID')

N = 1000

medicine_names = [
    "Paracetamol",
    "Amoxicillin",
    "Ibuprofen",
    "Insulin",
    "Omeprazole",
    "Metformin",
    "Aspirin",
    "Vitamin C",
    "Salbutamol",
    "Cefixime"
]

medical_devices = [
    "Syringe",
    "Infusion Set",
    "ECG Monitor",
    "Ventilator",
    "Pulse Oximeter",
    "Wheelchair",
    "Thermometer",
    "Nebulizer"
]

all_items = medicine_names + medical_devices

suppliers = [
    "Kimia Farma",
    "Kalbe Farma",
    "Dexa Medica",
    "Indofarma",
    "Pharos"
]

provinces = [
    "Jawa Barat",
    "DKI Jakarta",
    "Jawa Tengah",
    "Jawa Timur",
    "Banten"
]

hospitals = [
    "RS Sehat Sentosa",
    "RS Harapan Bangsa",
    "RS Medika Utama",
    "RS Karya Husada"
]

records = []

for i in range(N):

    item = random.choice(all_items)

    stock_current = random.randint(0,5000)
    avg_usage = round(np.random.uniform(1,100),2)

    stock_min = random.randint(50,300)
    stock_max = random.randint(1000,5000)

    forecast = round(avg_usage*30*np.random.uniform(0.8,1.3),2)

    if stock_current < stock_min:
        status = "STOCKOUT_RISK"
    elif stock_current > stock_max:
        status = "OVERSTOCK"
    else:
        status = "NORMAL"

    records.append({
        "item_id": f"ITEM{i:06}",
        "item_name": item,
        "category": "Medicine" if item in medicine_names else "Medical Device",
        "hospital": random.choice(hospitals),
        "province": random.choice(provinces),
        "stock_current": stock_current,
        "stock_minimum": stock_min,
        "stock_maximum": stock_max,
        "avg_daily_usage": avg_usage,
        "lead_time_days": random.randint(1,30),
        "supplier": random.choice(suppliers),
        "last_purchase_date":
            fake.date_between(start_date='-2y', end_date='today'),
        "expiry_date":
            fake.date_between(start_date='today', end_date='+3y'),
        "unit_price":
            round(np.random.uniform(1000,500000),2),
        "forecast_30_days": forecast,
        "stock_status": status,
        "criticality":
            random.choice(["Low","Medium","High"])
    })

df = pd.DataFrame(records)

df.to_csv(
    "medical_inventory_1000.csv",
    index=False
)

print(df.head())