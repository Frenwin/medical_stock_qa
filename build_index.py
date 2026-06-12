"""
build_index.py
Pipeline indexing: SingleStore → Gemini Embedding → OpenSearch (dual index)

Strategi chunking optimal (dual-index):
  INDEX 1: medistock_items      — 1 doc per item (item-level detail)
  INDEX 2: medistock_aggregates — 1 doc per hospital×category×status

Jalankan: python build_index.py
Re-index:  python build_index.py --recreate
"""
import os
import sys
import time
import argparse
import math
import pandas as pd
from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()

from utils.db import run_query, DB, TABLE
from utils.opensearch_client import (
    get_client, create_indices, bulk_index,
    IDX_ITEM, IDX_AGG, get_index_stats,
)

genai.configure(api_key=os.getenv("GEMINI_API_KEY", ""))

EMBED_MODEL   = "models/gemini-embedding-001"
BATCH_SIZE_DB = 5_000
BATCH_EMBED   = 1
SLEEP_EMBED   = 0.7


# ── Chunking ──────────────────────────────────────────────────────────────────

def build_item_text_chunk(row: pd.Series) -> str:
    days_stock = round(
        row["stock_current"] / row["avg_daily_usage"], 1
    ) if row.get("avg_daily_usage", 0) > 0 else 999

    if row["stock_status"] == "STOCKOUT":
        urgensi = "KRITIS — stok habis, perlu pengadaan segera"
    elif row["stock_status"] == "LOW_STOCK":
        urgensi = f"WASPADA — sisa stok {days_stock} hari"
    elif row["stock_status"] == "OVERSTOCK":
        urgensi = "BERLEBIH — stok melebihi maksimum"
    else:
        urgensi = "normal"

    expiry_info = ""
    if pd.notna(row.get("expiry_date")):
        expiry_info = f" Kedaluwarsa: {row['expiry_date']}."

    return (
        f"{row['item_name']} adalah {row['category'].lower()} dengan status "
        f"{row['stock_status']} dan kritikalitas {row['criticality']}. "
        f"Kondisi stok: {urgensi}. "
        f"Stok saat ini {int(row['stock_current'])} unit di {row['hospital']} "
        f"({row['province']}), minimum {int(row['stock_minimum'])}, "
        f"maksimum {int(row['stock_maximum'])}. "
        f"Pemakaian harian rata-rata {row['avg_daily_usage']} unit, "
        f"lead time {int(row['lead_time_days'])} hari, "
        f"sisa stok sekitar {days_stock} hari. "
        f"Supplier: {row['supplier']}. "
        f"Harga satuan Rp {int(row['unit_price']):,}. "
        f"Perkiraan kebutuhan 30 hari: {row['forecast_30_days']} unit."
        f"{expiry_info}"
    )


def build_aggregate_text_chunk(row: pd.Series) -> str:
    nilai_m = round(row.get("total_stock_value", 0) / 1_000_000, 1)
    return (
        f"Di {row['hospital']} ({row['province']}), kategori {row['category']} "
        f"dengan status {row['stock_status']} terdapat {int(row['total_items'])} item. "
        f"Total nilai stok Rp {nilai_m} juta. "
        f"Rata-rata stok {round(row.get('avg_stock_current', 0), 1)} unit, "
        f"rata-rata pemakaian harian {round(row.get('avg_daily_usage', 0), 1)} unit. "
        f"Item Critical: {int(row.get('critical_count', 0))}, "
        f"High: {int(row.get('high_count', 0))}."
    )


# ── Embedding ─────────────────────────────────────────────────────────────────

from sentence_transformers import SentenceTransformer

# Load model multilingual yang sangat ringan
print("Memuat model embedding lokal...")
local_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")

def embed_texts(texts: list, task_type: str = "") -> list:
    """Embed teks 100% lokal, tanpa limit API, sangat cepat."""
    print(f"    Embedding {len(texts)} teks secara lokal...")
    # Model lokal bisa memproses array langsung tanpa khawatir limit
    embeddings = local_model.encode(texts, show_progress_bar=True)
    return embeddings.tolist()

# ── Index 1: Item-level ───────────────────────────────────────────────────────

def index_items(client, recreate=False):
    print("\n" + "=" * 55)
    print("  INDEX 1: Item-level (medistock_items)")
    print("=" * 55)

    total_df = run_query(f"SELECT COUNT(*) AS n FROM `{DB}`.`{TABLE}`")
    total_rows = int(total_df["n"].iloc[0])
    total_batches = math.ceil(total_rows / BATCH_SIZE_DB)
    print(f"  Total baris: {total_rows:,}  |  Batch: {total_batches}")

    indexed, errors = 0, 0

    for batch_num in range(total_batches):
        offset = batch_num * BATCH_SIZE_DB
        print(f"\n  [Batch {batch_num+1}/{total_batches}] Offset {offset:,} ...")

        df = run_query(f"""
            SELECT item_id, item_name, category, hospital, province,
                   stock_current, stock_minimum, stock_maximum,
                   avg_daily_usage, lead_time_days, supplier,
                   last_purchase_date, expiry_date,
                   unit_price, forecast_30_days, stock_status, criticality
            FROM `{DB}`.`{TABLE}`
            LIMIT {BATCH_SIZE_DB} OFFSET {offset}
        """)
        if df.empty:
            break

        df["text_chunk"] = df.apply(build_item_text_chunk, axis=1)
        df["days_of_stock"] = (
            df["stock_current"] / df["avg_daily_usage"].replace(0, float("nan"))
        ).round(1)

        texts = df["text_chunk"].tolist()
        print(f"    Embedding {len(texts)} teks ...")
        vectors = embed_texts(texts)

        docs = []
        for i, (_, row) in enumerate(df.iterrows()):
            doc = row.to_dict()
            doc["embedding"]  = vectors[i]
            doc["text_chunk"] = texts[i]
            for date_col in ["expiry_date", "last_purchase_date"]:
                if pd.notna(doc.get(date_col)):
                    doc[date_col] = str(doc[date_col])[:10]
                else:
                    doc[date_col] = None
            doc = {k: (None if (isinstance(v, float) and math.isnan(v)) else v)
                   for k, v in doc.items()}
            docs.append(doc)

        ok, err = bulk_index(client, IDX_ITEM, docs)
        indexed += ok
        errors  += err
        print(f"    Indexed: {ok}  Errors: {err}  |  Total: {indexed:,}")

    print(f"\n  Selesai: {indexed:,} berhasil, {errors} error")
    return indexed


# ── Index 2: Aggregate-level ──────────────────────────────────────────────────

def index_aggregates(client, recreate=False):
    print("\n" + "=" * 55)
    print("  INDEX 2: Aggregate-level (medistock_aggregates)")
    print("=" * 55)

    df = run_query(f"""
        SELECT
            hospital, province, category, stock_status,
            COUNT(*)                               AS total_items,
            SUM(stock_current * unit_price)        AS total_stock_value,
            AVG(stock_current)                     AS avg_stock_current,
            AVG(avg_daily_usage)                   AS avg_daily_usage,
            SUM(CASE WHEN criticality='Critical'   THEN 1 ELSE 0 END) AS critical_count,
            SUM(CASE WHEN criticality='High'       THEN 1 ELSE 0 END) AS high_count,
            SUM(CASE WHEN stock_status='STOCKOUT'  THEN 1 ELSE 0 END) AS stockout_items,
            SUM(CASE WHEN stock_status='LOW_STOCK' THEN 1 ELSE 0 END) AS low_stock_items
        FROM `{DB}`.`{TABLE}`
        GROUP BY hospital, province, category, stock_status
        ORDER BY hospital, category, stock_status
    """)

    print(f"  Total grup agregat: {len(df):,}")
    df["text_chunk"] = df.apply(build_aggregate_text_chunk, axis=1)

    texts = df["text_chunk"].tolist()
    print(f"  Embedding {len(texts)} agregat ...")
    vectors = embed_texts(texts)

    docs = []
    for i, (_, row) in enumerate(df.iterrows()):
        doc = row.to_dict()
        doc["embedding"]  = vectors[i]
        doc["text_chunk"] = texts[i]
        doc["_id"] = (
            f"{row['hospital']}|{row['category']}|{row['stock_status']}"
            .replace(" ", "_").lower()
        )
        doc = {k: (None if (isinstance(v, float) and math.isnan(v)) else v)
               for k, v in doc.items()}
        docs.append(doc)

    ok, err = bulk_index(client, IDX_AGG, docs)
    print(f"  Selesai: {ok} berhasil, {err} error")
    return ok


# ── Main ──────────────────────────────────────────────────────────────────────

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--recreate", action="store_true")
    parser.add_argument("--only", choices=["items", "aggregates"])
    args = parser.parse_args()

    print("=" * 55)
    print("  MediStock — Build OpenSearch Index")
    print("  Sumber  : hospital_inventory.medical_inventory")
    print("  Embed   : Local Sentence Transformer (MiniLM-384)")
    print("  Chunking: Dual-index (item + agregat)")
    print("=" * 55)

    # [1/2] Cek OpenSearch
    print("\n[1/2] Cek koneksi OpenSearch ...")
    client = get_client()
    try:
        info = client.info()
        print(f"  Terhubung ke OpenSearch {info['version']['number']}")
    except Exception as e:
        print(f"  GAGAL: {e}")
        print("  Pastikan OpenSearch sudah running: docker-compose up -d opensearch")
        sys.exit(1)

    # [2/2] Buat index & Indexing
    print("\n[2/2] Membuat/memverifikasi index ...")
    # Memastikan dimensi mapping sesuai dengan model lokal (384)
    import utils.opensearch_client as os_client
    os_client.EMBED_DIM = 384
    for mapping in [os_client.ITEM_MAPPING, os_client.AGGREGATE_MAPPING]:
        mapping["mappings"]["properties"]["embedding"]["dimension"] = 384
        
    create_indices(client, recreate=args.recreate)

    print("\nMemulai indexing ...")
    t_start = time.time()

    if args.only == "items":
        index_items(client, args.recreate)
    elif args.only == "aggregates":
        index_aggregates(client, args.recreate)
    else:
        index_items(client, args.recreate)
        index_aggregates(client, args.recreate)

    elapsed = round(time.time() - t_start, 1)

    print("\n" + "=" * 55)
    print("  RINGKASAN AKHIR")
    print("=" * 55)
    stats = get_index_stats(client)
    for idx, count in stats.items():
        print(f"  {idx:<35} : {count:,} dokumen")
    print(f"  Waktu total: {elapsed} detik")
    print("=" * 55)
    print("  Selesai! Jalankan: streamlit run app.py")
    print("=" * 55)

if __name__ == "__main__":
    main()