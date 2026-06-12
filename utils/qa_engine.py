import os
import json
import time
import textwrap
import google.generativeai as genai
import pandas as pd
from dotenv import load_dotenv

# Tambahkan import model lokal
from sentence_transformers import SentenceTransformer

from utils.db import get_summary_stats, get_critical_alerts, run_query, DB, TABLE
from utils.opensearch_client import (
    get_client, hybrid_search, get_index_stats,
    IDX_ITEM, IDX_AGG,
)

load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY", ""))

LLM_MODEL   = "gemini-2.5-flash"

# Muat model lokal yang sama persis dengan build_index.py (384 dimensi)
print("Memuat model embedding lokal untuk QA Engine...")
local_embedder = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")

SYSTEM_PROMPT = """
Kamu adalah MediStock AI, asisten cerdas analisis stok obat dan alat medis
untuk rumah sakit di Indonesia.

Tugasmu:
- Cegah stockout (kehabisan stok) item kritis
- Identifikasi overstock yang boros/berisiko kedaluwarsa
- Rekomendasikan waktu dan jumlah pemesanan ulang
- Analisis pola per rumah sakit, kategori, dan supplier

Panduan menjawab:
1. Bahasa Indonesia, profesional namun mudah dipahami
2. Gunakan HANYA data dari konteks — jangan mengarang angka
3. Item Critical/High: gunakan kata SEGERA untuk menekankan urgensi
4. Sertakan angka konkret (stok, sisa hari, biaya estimasi)
5. Lebih dari 3 poin gunakan bullet atau tabel markdown
6. Tutup dengan: Ada hal lain yang ingin ditelusuri?

DILARANG: rekomendasi dosis obat, informasi di luar konteks.
"""

def embed_query(text: str) -> list:
    """Embed pertanyaan user menggunakan model lokal tanpa API Key."""
    # Model encode akan mengembalikan numpy array, ubah menjadi standard Python list
    vector = local_embedder.encode(text)
    return vector.tolist()

def _detect_filters(question: str) -> dict:
    q = question.lower()
    filters = {}
    if any(w in q for w in ["stockout", "habis", "kosong", "kehabisan"]):
        filters["stock_status"] = "STOCKOUT"
    elif any(w in q for w in ["low stock", "hampir habis", "kurang", "sisa"]):
        filters["stock_status"] = ["STOCKOUT", "LOW_STOCK"]
    elif any(w in q for w in ["overstock", "berlebih", "surplus", "menumpuk"]):
        filters["stock_status"] = "OVERSTOCK"
    if any(w in q for w in ["kritis", "critical", "darurat"]):
        filters["criticality"] = ["Critical", "High"]
    return filters

def _retrieve_context(question: str) -> str:
    parts = []

    # Layer 1: Statistik global dari SingleStore
    try:
        stats = get_summary_stats()
        parts.append("=== STATISTIK GLOBAL ===")
        parts.append(json.dumps(
            {k: float(v) if isinstance(v, (int, float)) else v
             for k, v in stats.items()},
            ensure_ascii=False, indent=2
        ))
    except Exception as e:
        parts.append(f"[Statistik error: {e}]")

    # Layer 2 & 3: OpenSearch hybrid search
    try:
        client       = get_client()
        query_vector = embed_query(question)
        filters      = _detect_filters(question)

        # Cari di index agregat
        agg_results = hybrid_search(
            client, IDX_AGG,
            query_vector=query_vector,
            query_text=question,
            filters=filters,
            top_k=5,
            knn_weight=0.65,
        )
        if agg_results:
            parts.append("\n=== KONTEKS AGREGAT (OpenSearch) ===")
            for doc in agg_results:
                parts.append(doc.get("text_chunk", ""))

        # Cari di index item
        item_results = hybrid_search(
            client, IDX_ITEM,
            query_vector=query_vector,
            query_text=question,
            filters=filters,
            top_k=10,
            knn_weight=0.70,
        )
        if item_results:
            parts.append("\n=== KONTEKS ITEM RELEVAN (OpenSearch) ===")
            for doc in item_results:
                parts.append(doc.get("text_chunk", ""))

    except Exception as e:
        # Fallback ke SQL jika OpenSearch tidak tersedia
        parts.append(f"\n[OpenSearch fallback ke SQL: {e}]")
        try:
            alerts = get_critical_alerts(15)
            if not alerts.empty:
                parts.append("\n=== FALLBACK — ITEM KRITIS (SQL) ===")
                parts.append(alerts.to_markdown(index=False))
        except Exception as e2:
            parts.append(f"[SQL fallback error: {e2}]")

    return "\n".join(parts)

def ask_question(question: str, chat_history: list) -> str:
    context = _retrieve_context(question)
    prompt  = textwrap.dedent(f"""
        [KONTEKS DARI DATABASE]
        {context}

        [PERTANYAAN]
        {question}
    """).strip()

    model = genai.GenerativeModel(
        model_name=LLM_MODEL,
        system_instruction=SYSTEM_PROMPT,
        generation_config=genai.GenerationConfig(
            temperature=0.3,
            max_output_tokens=2048,
        ),
    )
    chat = model.start_chat(history=chat_history)
    try:
        return chat.send_message(prompt).text
    except Exception as e:
        return f"Error Gemini: {e}"

def opensearch_available() -> bool:
    try:
        client = get_client()
        stats  = get_index_stats(client)
        return all(isinstance(v, int) and v > 0 for v in stats.values())
    except Exception:
        return False