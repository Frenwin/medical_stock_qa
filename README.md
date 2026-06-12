<div align="center">

# MediStock QA

### Sistem Cerdas Analisis Stok Obat & Alat Medis

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.45-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_2.5_Flash-4285F4?style=for-the-badge&logo=google&logoColor=white)
![OpenSearch](https://img.shields.io/badge/OpenSearch-2.13-005EB8?style=for-the-badge&logo=opensearch&logoColor=white)
![SingleStore](https://img.shields.io/badge/SingleStore-Docker-AA00FF?style=for-the-badge&logo=singlestore&logoColor=white)

**Group K · Telkom University · 2026**

</div>

---

## Tentang Proyek

MediStock QA adalah aplikasi web berbasis **RAG (Retrieval-Augmented Generation)** untuk membantu tenaga kesehatan dan pengelola logistik rumah sakit memantau kondisi stok obat dan alat medis secara real-time.

Pengguna dapat mengajukan pertanyaan dalam **bahasa natural** seperti:
> *"Insulin di RS mana yang paling kritis?"* atau *"Berapa nilai overstock kategori antibiotik?"*

dan sistem akan menjawab berdasarkan data aktual dari database inventori.

---

## Fitur Utama

| Halaman | Fitur |
|---|---|
| 🏠 **Dashboard** | Ringkasan statistik, pie chart status stok, top rumah sakit berisiko |
| 🤖 **Tanya AI** | Chat interface dengan Gemini 2.5 Flash menggunakan RAG dual-index |
| ⚠️ **Alert Stockout** | Scatter plot & tabel item STOCKOUT / LOW\_STOCK kritis |
| 📦 **Overstock** | Analisis dana mengendap & rekomendasi redistribusi |
| 📅 **Risiko Kedaluwarsa** | Histogram item mendekati expiry date |
| 🔄 **Rekomendasi Order** | Estimasi biaya & kuantitas pemesanan ulang otomatis |
| 🔍 **Cari Item** | Pencarian full-text per nama obat, supplier, atau kategori |

---

## Arsitektur

```
┌─────────────┐    build_index.py    ┌───────────────────────┐
│ SingleStore  │ ─────────────────► │  Local Embedding       │
│ (hospital_   │                    │  MiniLM-L12-v2 (384d)  │
│  inventory)  │                    └──────────┬────────────┘
└─────────────┘                               │
                                              ▼
                                    ┌─────────────────────┐
                                    │     OpenSearch       │
                                    │  ┌───────────────┐  │
                                    │  │medistock_items│  │
                                    │  ├───────────────┤  │
                                    │  │medistock_aggs │  │
                                    │  └───────────────┘  │
                                    └──────────┬──────────┘
                                               │ hybrid_search()
┌──────────┐   qa_engine.py   ┌───────────┐   │
│   User   │ ──────────────► │ Streamlit  │◄──┘
└──────────┘                 │   app.py   │
                             └─────┬─────┘
                                   │ + SQL stats
                                   ▼
                          ┌─────────────────┐
                          │ Gemini 2.5 Flash │
                          │   (jawaban LLM)  │
                          └─────────────────┘
```

### Strategi Dual-Index

| Index | 1 dokumen = | Cocok untuk pertanyaan |
|---|---|---|
| `medistock_items` | 1 baris item (teks naratif) | *"Stok insulin berapa?"* |
| `medistock_aggregates` | 1 grup RS × Kategori × Status | *"RS mana paling banyak stockout?"* |

> Embedding berjalan **100% lokal** — tidak ada rate limit, tidak butuh API key tambahan untuk indexing.

---

## Persyaratan

- Python 3.10+
- Docker & Docker Compose
- SingleStore sudah running di Docker
- [Google AI Studio API Key](https://aistudio.google.com/app/apikey) (gratis)

---

## Quickstart

### 1. Jalankan OpenSearch via Docker

Tambahkan isi `docker-compose-opensearch.yml` ke dalam `docker-compose.yml` kamu
(di dalam `services:`, sejajar dengan singlestore), lalu tambahkan volume-nya:

```yaml
volumes:
  opensearch_data:
```

Kemudian jalankan:

```bash
docker-compose up -d opensearch

# Opsional — UI visual di http://localhost:5601
docker-compose up -d opensearch-dashboards

# Verifikasi (~30 detik setelah start):
curl http://localhost:9200
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

> Model embedding (~120 MB) akan diunduh otomatis saat pertama kali dijalankan dan di-cache secara lokal.

### 3. Konfigurasi environment

```bash
cp .env.example .env
```

Buka `.env` dan isi `GEMINI_API_KEY`:

```env
GEMINI_API_KEY=your_api_key_here
```

Variabel lain sudah dikonfigurasi untuk setup Docker lokal standar.

### 4. Build index OpenSearch

```bash
python build_index.py
```

Estimasi waktu: **5–15 menit** (embedding lokal, tanpa rate limit API).

```bash
# Re-index dari nol:
python build_index.py --recreate

# Hanya index agregat (<1 menit):
python build_index.py --only aggregates

# Hanya index item:
python build_index.py --only items
```

### 5. Jalankan aplikasi

```bash
streamlit run app.py
```

Buka browser: **http://localhost:8501**

---

## Struktur Proyek

```
medical_stock_qa/
├── app.py                         # Streamlit UI — 7 halaman
├── build_index.py                 # Pipeline: SingleStore → Embedding → OpenSearch
├── check_connection.py            # Uji koneksi SingleStore & OpenSearch
├── Connect_Singlestore.py         # Utilitas koneksi standalone
├── Generate Dataset.py            # Script pembuatan dataset sintetis
├── docker-compose-opensearch.yml  # Snippet Docker untuk OpenSearch
├── requirements.txt
├── .env.example                   # Template konfigurasi (aman di-commit)
└── utils/
    ├── db.py                      # Query helper SingleStore (Streamlit cache)
    ├── opensearch_client.py       # Client, index mapping, hybrid search
    └── qa_engine.py               # RAG engine: embed → search → Gemini LLM
```

---

## Troubleshooting

<details>
<summary><b>OpenSearch tidak bisa start</b></summary>

```bash
# Error vm.max_map_count — jalankan di host Linux/WSL:
sudo sysctl -w vm.max_map_count=262144

# Lalu restart container:
docker-compose restart opensearch
```
</details>

<details>
<summary><b>Model embedding gagal diunduh</b></summary>

Pastikan ada koneksi internet saat pertama kali menjalankan `build_index.py`.
Setelah berhasil, model akan di-cache di:
```
~/.cache/huggingface/hub/
```
Jalankan ulang tanpa internet setelah unduhan pertama berhasil.
</details>

<details>
<summary><b>Jawaban AI kurang akurat / tidak relevan</b></summary>

Periksa apakah index sudah terisi:
```bash
curl http://localhost:9200/medistock_items/_count
curl http://localhost:9200/medistock_aggregates/_count
```
Jika count `0`, jalankan ulang `python build_index.py`.
</details>

<details>
<summary><b>Koneksi SingleStore gagal</b></summary>

```bash
# Pastikan container berjalan:
docker ps | grep singlestore

# Cek log container jika tidak muncul:
docker logs singlestore
```
Pastikan `SINGLESTORE_HOST`, `PORT`, `USER`, dan `PASSWORD` di `.env` sudah sesuai.
</details>

---

<div align="center">

Dibuat dengan ❤️ oleh **Group K** · Telkom University · 2026

</div>
