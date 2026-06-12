import streamlit as st
import pandas as pd
import plotly.express as px

# ── Konfigurasi halaman ───────────────────────────────────────────────────────
st.set_page_config(
    page_title="MediStock QA",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Import utils ──────────────────────────────────────────────────────────────
from utils.db import (
    get_summary_stats, get_critical_alerts, get_overstock_items,
    get_expiry_risk, get_stock_by_category, get_stock_by_hospital,
    get_reorder_suggestions, search_items
)
from utils.qa_engine import ask_question

# ── Custom CSS Minimalis ──────────────────────────────────────────────────────
st.markdown("""
<style>
/* Menyembunyikan elemen bawaan Streamlit yang tidak perlu */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
header {visibility: hidden;}

/* Mempercantik pemisah */
hr { margin-top: 1rem; margin-bottom: 1rem; }
</style>
""", unsafe_allow_html=True)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("💊 MediStock")
    st.caption("Analisis Stok Obat & Alat Medis")
    st.divider()

    page = st.radio(
        "Navigasi",
        ["🏠 Dashboard", "🤖 Tanya AI", "⚠️ Alert Stockout",
         "📦 Overstock", "📅 Risiko Kedaluwarsa", "🔄 Rekomendasi Order",
         "🔍 Cari Item"],
        label_visibility="collapsed"
    )
    st.divider()

    # Quick stats di sidebar
    try:
        stats = get_summary_stats()
        if stats:
            so = int(stats.get("stockout_count", 0))
            ls = int(stats.get("low_stock_count", 0))
            ov = int(stats.get("overstock_count", 0))
            
            st.subheader("Ringkasan Status")
            if so > 0: st.error(f"🔴 {so} item STOCKOUT")
            if ls > 0: st.warning(f"🟡 {ls} item LOW STOCK")
            if ov > 0: st.info(f"🔵 {ov} item OVERSTOCK")
    except Exception:
        st.warning("Koneksi database terputus")

    st.divider()
    st.caption("© 2026 · Group K · Telkom University")


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 1 — DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
if page == "🏠 Dashboard":
    st.header("🏥 Dashboard Inventori Utama")
    st.write("Pemantauan real-time inventori rumah sakit untuk mencegah stockout & overstock")

    try:
        stats = get_summary_stats()
        
        # ── Native Metric Cards ──
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total Item", f"{int(stats.get('total_items',0)):,}")
        c2.metric("🔴 Stockout", int(stats.get('stockout_count', 0)))
        c3.metric("🟡 Low Stock", int(stats.get('low_stock_count', 0)))
        c4.metric("🔵 Overstock", int(stats.get('overstock_count', 0)))
        
        total_val = float(stats.get('total_value', 0)) / 1e9
        c5.metric("💰 Nilai Inventori", f"Rp {total_val:.1f} M")
        
        st.divider()

        # ── Chart Row ──
        col1, col2 = st.columns([1, 1])

        with col1:
            st.subheader("Proporsi Status Stok")
            pie_data = pd.DataFrame({
                "Status": ["Stockout", "Low Stock", "Overstock", "Normal"],
                "Jumlah": [
                    int(stats.get("stockout_count", 0)),
                    int(stats.get("low_stock_count", 0)),
                    int(stats.get("overstock_count", 0)),
                    int(stats.get("normal_count", 0))
                ]
            })
            fig_pie = px.pie(pie_data, names="Status", values="Jumlah", hole=0.4,
                             color="Status",
                             color_discrete_map={"Stockout": "#EF4444", "Low Stock": "#F59E0B", 
                                                 "Overstock": "#3B82F6", "Normal": "#10B981"})
            st.plotly_chart(fig_pie, use_container_width=True, theme="streamlit")

        with col2:
            st.subheader("Top Rumah Sakit Berisiko")
            hosp_df = get_stock_by_hospital()
            if not hosp_df.empty:
                fig_bar = px.bar(hosp_df.head(10), x="at_risk", y="hospital", orientation="h",
                                 labels={"at_risk": "Jumlah Item Berisiko", "hospital": ""})
                fig_bar.update_layout(yaxis={'categoryorder':'total ascending'})
                st.plotly_chart(fig_bar, use_container_width=True, theme="streamlit")

        st.divider()
        
        # ── Native Alerts ──
        st.subheader("⚠️ Item Kritis Membutuhkan Perhatian")
        alerts = get_critical_alerts(5)
        if not alerts.empty:
            for _, row in alerts.iterrows():
                if row["stock_status"] == "STOCKOUT":
                    st.error(f"**{row['hospital']}** | {row['item_name']} ({row['category']}) — **STOK HABIS!** Segera lakukan pengadaan.")
                else:
                    st.warning(f"**{row['hospital']}** | {row['item_name']} ({row['category']}) — Sisa stok **{row.get('days_of_stock', 0)} hari**.")
        else:
            st.success("Kondisi stok aman. Tidak ada item kritis.")

    except Exception as e:
        st.error(f"Gagal memuat dashboard: {e}")


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 2 — TANYA AI
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🤖 Tanya AI":
    st.header("🤖 Tanya MediStock AI")
    st.write("Dapatkan insight cerdas dari database inventori Anda melalui bahasa natural.")

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
        st.session_state.display_history = []

    # Area chat history (menggunakan native chat_message)
    chat_container = st.container(height=450, border=False)
    with chat_container:
        if not st.session_state.display_history:
            st.info("👋 Halo! Coba tanyakan: *'Item apa yang paling kritis saat ini?'* atau *'Rumah sakit mana yang nilai overstocknya paling tinggi?'*")
            
        for msg in st.session_state.display_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    # Input area
    user_input = st.chat_input("Tanyakan sesuatu tentang stok medis...")
    
    if user_input:
        st.session_state.display_history.append({"role": "user", "content": user_input})
        with chat_container:
            with st.chat_message("user"):
                st.markdown(user_input)
            
            with st.chat_message("assistant"):
                with st.spinner("Menganalisis data..."):
                    answer = ask_question(user_input, st.session_state.chat_history)
                st.markdown(answer)
        
        st.session_state.chat_history.append({"role": "user", "parts": [user_input]})
        st.session_state.chat_history.append({"role": "model", "parts": [answer]})
        st.session_state.display_history.append({"role": "assistant", "content": answer})
        st.rerun()

    if st.session_state.display_history:
        if st.button("🗑️ Bersihkan Obrolan", type="secondary"):
            st.session_state.chat_history = []
            st.session_state.display_history = []
            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 3 — ALERT STOCKOUT
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "⚠️ Alert Stockout":
    st.header("⚠️ Pantauan Stockout & Low Stock")
    
    limit = st.slider("Jumlah data", 10, 100, 50)
    alerts = get_critical_alerts(limit)
    
    if alerts.empty:
        st.success("Tidak ada masalah stockout saat ini.")
    else:
        # Scatter Plot
        fig = px.scatter(alerts, x="avg_daily_usage", y="days_of_stock", 
                         color="stock_status", size="stock_current",
                         hover_name="item_name", hover_data=["hospital"],
                         labels={"avg_daily_usage": "Pemakaian Harian", "days_of_stock": "Sisa Hari"},
                         color_discrete_map={"STOCKOUT": "#EF4444", "LOW_STOCK": "#F59E0B"})
        st.plotly_chart(fig, use_container_width=True, theme="streamlit")
        
        # Data Table
        st.subheader("Data Detail")
        st.dataframe(alerts, use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 4 — OVERSTOCK
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📦 Overstock":
    st.header("📦 Analisis Overstock")
    
    overstk = get_overstock_items(50)
    if overstk.empty:
        st.success("Tidak ada item overstock saat ini.")
    else:
        total_excess = overstk["excess_value"].sum()
        st.info(f"💡 **Potensi Dana Mengendap:** Rp {total_excess/1e6:.1f} Juta dari {len(overstk)} item.")
        
        fig = px.bar(overstk.head(20), x="excess_value", y="item_name", orientation='h',
                     labels={"excess_value": "Nilai Kelebihan (Rp)", "item_name": "Nama Item"})
        fig.update_layout(yaxis={'categoryorder':'total ascending'})
        st.plotly_chart(fig, use_container_width=True, theme="streamlit")
        
        st.dataframe(overstk, use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 5 — RISIKO KEDALUWARSA
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📅 Risiko Kedaluwarsa":
    st.header("📅 Risiko Kedaluwarsa (Expiry Risk)")
    
    days = st.number_input("Tampilkan item kedaluwarsa dalam N hari:", min_value=7, max_value=365, value=90)
    exp_df = get_expiry_risk(days)
    
    if exp_df.empty:
        st.success(f"Aman! Tidak ada item kedaluwarsa dalam {days} hari ke depan.")
    else:
        fig = px.histogram(exp_df, x="days_to_expiry", nbins=20,
                           labels={"days_to_expiry": "Sisa Hari", "count": "Jumlah Item"},
                           color_discrete_sequence=["#EF4444"])
        st.plotly_chart(fig, use_container_width=True, theme="streamlit")
        st.dataframe(exp_df, use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 6 — REKOMENDASI ORDER
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🔄 Rekomendasi Order":
    st.header("🔄 Rekomendasi Pemesanan Ulang")
    
    reorder_df = get_reorder_suggestions()
    if reorder_df.empty:
        st.success("Stok masih memadai, tidak ada rekomendasi pemesanan saat ini.")
    else:
        total_cost = reorder_df["estimated_cost"].sum()
        st.info(f"📊 **Estimasi Biaya Pengadaan:** Rp {total_cost/1e6:.1f} Juta untuk {len(reorder_df)} item.")
        
        st.dataframe(reorder_df, use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════════
# HALAMAN 7 — CARI ITEM
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🔍 Cari Item":
    st.header("🔍 Pencarian Item Spesifik")
    
    keyword = st.text_input("Masukkan nama obat, kategori, atau nama supplier:")
    
    if keyword:
        results = search_items(keyword, limit=100)
        if results.empty:
            st.warning("Pencarian tidak menemukan hasil.")
        else:
            st.success(f"Menemukan {len(results)} item.")
            st.dataframe(results, use_container_width=True, hide_index=True)
    else:
        # Menampilkan shortcut kategori yang benar
        st.write("Atau filter berdasarkan kategori populer:")
        try:
            cat_df = get_stock_by_category()
            if not cat_df.empty:
                categories = cat_df["category"].head(5).tolist()
                cols = st.columns(len(categories))
                for i, cat in enumerate(categories):
                    if cols[i].button(cat, use_container_width=True):
                        st.info(f"Silakan ketik '{cat}' di kolom pencarian di atas.")
        except Exception:
            pass