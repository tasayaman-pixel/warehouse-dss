import json
import random
import re

import google.generativeai as genai
import numpy as np
import pandas as pd
import plotly.express as px
import simpy
import streamlit as st

st.set_page_config(page_title="DockWise — Smart 3PL Dock Optimizer", page_icon="🚚", layout="wide")

# ---------- MODERN SAAS STYLING ----------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', sans-serif;
}

.stApp {
    background: linear-gradient(180deg, #F8FAFC 0%, #EFF6FF 100%);
}

/* Sembunyikan sidebar bawaan */
[data-testid="stSidebar"], [data-testid="collapsedControl"] {
    display: none !important;
}

/* Hero Banner */
.hero {
    background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 60%, #0EA5E9 100%);
    color: #FFFFFF;
    padding: 24px 30px;
    border-radius: 16px;
    box-shadow: 0 10px 25px -5px rgba(37, 99, 235, 0.25);
    margin-bottom: 20px;
    position: relative;
    overflow: hidden;
}
.hero::after {
    content: "";
    position: absolute;
    right: -40px;
    top: -40px;
    width: 180px;
    height: 180px;
    background: rgba(255, 255, 255, 0.08);
    border-radius: 50%;
}
.hero h1 {
    color: #FFFFFF;
    margin: 0;
    font-size: 30px;
    font-weight: 800;
    letter-spacing: -0.5px;
}
.hero p {
    margin: 6px 0 0;
    color: #E0F2FE;
    font-size: 14.5px;
}

/* Card Styling */
.card {
    background: #FFFFFF;
    border-radius: 14px;
    padding: 18px 20px;
    border: 1px solid #E2E8F0;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
    margin-bottom: 14px;
}
.card-title {
    font-size: 16px;
    font-weight: 700;
    color: #0F172A;
    margin-bottom: 4px;
}
.card-sub {
    font-size: 13px;
    color: #64748B;
    margin-bottom: 10px;
}

/* Metric Cards */
[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-top: 4px solid #2563EB;
    border-radius: 14px;
    padding: 16px 18px;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.04);
}
[data-testid="stMetricLabel"] {
    color: #64748B !important;
    font-weight: 600 !important;
    font-size: 13px !important;
}
[data-testid="stMetricValue"] {
    color: #0F172A !important;
    font-weight: 800 !important;
    font-size: 24px !important;
}

/* Buttons */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    min-height: 42px;
    transition: all 0.2s ease;
}
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primary"] {
    background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
    color: #FFFFFF !important;
    border: none;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.25);
}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
    background: #FFFFFF;
    padding: 6px;
    border-radius: 12px;
    border: 1px solid #E2E8F0;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
    margin-bottom: 14px;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 8px;
    font-weight: 600;
    color: #475569;
    padding: 10px 18px;
}
.stTabs [aria-selected="true"] {
    background: #EFF6FF !important;
    color: #1D4ED8 !important;
}
</style>
""", unsafe_allow_html=True)


def hero(subtitle, show_logout=False):
    if not show_logout:
        st.markdown(f'<div class="hero"><h1>🚚 DockWise</h1><p>{subtitle}</p></div>', unsafe_allow_html=True)
        return
    col_h, col_btn = st.columns([6.5, 1.2], vertical_alignment="center")
    with col_h:
        st.markdown(f'<div class="hero"><h1>🚚 DockWise</h1><p>{subtitle}</p></div>', unsafe_allow_html=True)
    with col_btn:
        if st.button("Keluar", use_container_width=True):
            st.session_state.clear()
            st.rerun()


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


# ---------- LOGIN (demo) ----------
if not st.session_state.get("login"):
    hero("Masuk untuk mengoptimalkan antrean & biaya bongkar muat gudang 3PL Anda")
    _, mid, _ = st.columns([1, 1.15, 1])
    with mid:
        st.markdown(
            '<div class="card"><div class="card-title">Selamat Datang Kembali 👋</div>'
            '<div class="card-sub">Silakan masuk menggunakan akun manajer Anda.</div></div>',
            unsafe_allow_html=True
        )
        with st.form("login_form"):
            user = st.text_input("Username", placeholder="Masukkan username")
            password = st.text_input("Password", type="password", placeholder="Masukkan password")
            if st.form_submit_button("Masuk ke Dashboard", type="primary", use_container_width=True):
                if user == secret("APP_USER", "manager") and password == secret("APP_PASSWORD", "gudang"):
                    st.session_state["login"] = True
                    st.rerun()
                st.error("Username atau password salah. Coba lagi.")
    st.stop()

hero("Sistem pendukung keputusan investasi resource loading dock berbasis simulasi & AI", show_logout=True)


# ---------- SIMULASI ----------
def simulate(p, n_rep=30, seed=42):
    horizon = 24 * 60
    peak_start = int(p.get("peak_start_hour", 7)) * 60
    peak_end = int(p.get("peak_end_hour", 10)) * 60
    if peak_end < peak_start:
        peak_start, peak_end = peak_end, peak_start
    park_cap = int(p.get("parking_cap", 5))

    rows, queues, overflows = [], [], []
    for r in range(n_rep):
        rng = random.Random(seed + r)
        max_rate = p["arrival_rate"] * p["peak_factor"] / 60
        trucks, t = [], 0.0
        while True:
            t += rng.expovariate(max_rate)
            if t >= horizon:
                break
            is_peak = peak_start <= t < peak_end
            u = rng.random()
            if is_peak or u < 1 / p["peak_factor"]:
                trucks.append({
                    "arrival": t, "start": None, "end": None,
                    "inspect": rng.expovariate(1 / p["inspection_time"]) if p["inspection_time"] else 0,
                    "unload": rng.expovariate(1 / p["unloading_time"])
                })

        env = simpy.Environment()
        bays = simpy.Resource(env, p["num_bays"])
        teams = simpy.Resource(env, p["num_teams"])
        forks = simpy.Resource(env, p["num_forklifts"])
        queue, overflow = [], []

        def truck(x):
            yield env.timeout(x["arrival"])
            with bays.request() as bay:
                yield bay
                yield env.timeout(x["inspect"])
                with teams.request() as team:
                    yield team
                    with forks.request() as fork:
                        yield fork
                        x["start"] = env.now
                        yield env.timeout(x["unload"])
                        x["end"] = env.now

        def monitor():
            while True:
                q_len = len(bays.queue) + len(teams.queue) + len(forks.queue)
                queue.append(q_len)
                overflow.append(max(0, q_len - park_cap))
                yield env.timeout(30)

        for x in trucks:
            env.process(truck(x))
        env.process(monitor())
        env.run(until=horizon)

        stay = [(x["end"] if x["end"] is not None else horizon) - x["arrival"] for x in trucks]
        wait = [
            max(0, s - x["unload"] - x["inspect"]) if x["end"] is not None else s
            for s, x in zip(stay, trucks)
        ]
        rows.append((
            len(trucks),
            sum(x["end"] is not None for x in trucks),
            np.mean(wait) if wait else 0,
            max(wait, default=0),
            sum(max(0, s - p["free_time"]) for s in stay) / 60
        ))
        queues.append(queue)
        overflows.append(overflow)

    arrived, served, avg_wait, max_wait, excess = np.mean(rows, axis=0)
    mean_overflow = np.mean(overflows, axis=0)
    return {
        "arrived": arrived,
        "served": served,
        "avg_wait": avg_wait,
        "max_wait": max_wait,
        "demurrage": excess * p["demurrage_rate"],
        "queue": np.mean(queues, axis=0),
        "max_overflow": float(np.max(mean_overflow)),
        "overflow_pct": float(np.mean(mean_overflow > 0) * 100),
    }


# ---------- AI ----------
def ai_scenarios(p, base):
    key = secret("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY belum dikonfigurasi di Streamlit Secrets.")
    genai.configure(api_key=key)
    prompt = f"""Kamu analis operasional loading dock gudang 3PL.
Kondisi: {json.dumps(p)}
Rata-rata tunggu {base['avg_wait']:.1f} menit, denda Rp {base['demurrage']:,.0f} per hari,
maksimal truk meluber di luar kapasitas parkir ({p['parking_cap']} truk): {base['max_overflow']:.1f} truk.
Satuan waktu dalam menit, arrival_rate dalam truk/jam, jam sibuk pukul {p['peak_start_hour']:02d}.00-{p['peak_end_hour']:02d}.00.
Beri 3 skenario penambahan resource yang berbeda. Jawab JSON murni:
{{"scenarios":[{{"name":"...","num_bays":1,"num_teams":1,"num_forklifts":1,"rationale":"..."}}]}}"""
    text = genai.GenerativeModel("models/gemini-3.5-flash").generate_content(prompt).text
    data = json.loads(re.search(r"\{.*\}", text, re.DOTALL).group(0))["scenarios"]
    for sc in data:
        for k in ("num_bays", "num_teams", "num_forklifts"):
            sc[k] = max(p[k], int(sc[k]))
    return data


# Default parameter awal (selaras dengan konteks jurnal Ramadhanti et al., 2026)
if "params" not in st.session_state:
    st.session_state["params"] = {
        "arrival_rate": 8.0,
        "peak_start_hour": 7,
        "peak_end_hour": 10,
        "peak_factor": 1.5,
        "parking_cap": 5,
        "free_time": 60,
        "demurrage_rate": 150000,
        "inspection_time": 10.0,
        "unloading_time": 25.0,
        "num_bays": 2,
        "num_teams": 2,
        "num_forklifts": 3,
    }
    st.session_state["costs"] = {
        "num_bays": 250000, "num_teams": 400000, "num_forklifts": 150000
    }
    st.session_state["base"] = simulate(st.session_state["params"])
    st.session_state["param_saved"] = False

tabs = st.tabs(["⚙️ 1. Parameter", "📊 2. Hasil Simulasi", "✨ 3. Skenario AI", "🏆 4. Keputusan"])

# ---------- TAB 1 ----------
with tabs[0]:
    st.subheader("Atur Kondisi Operasional Loading Dock")
    st.caption("Sesuaikan parameter di bawah lalu klik **Simpan & Jalankan Simulasi** untuk memperbarui hasil.")

    p_curr = st.session_state["params"]
    c_curr = st.session_state["costs"]
    default_peak_pct = int(round((p_curr["peak_factor"] - 1.0) * 100))

    with st.form("param_form"):
        a, b, c = st.columns(3)
        with a:
            st.markdown(
                '<div class="card"><div class="card-title">🚛 Kedatangan & Area Parkir</div>'
                '<div class="card-sub">Pola jam sibuk, batas antrean & denda</div></div>',
                unsafe_allow_html=True
            )
            arrival = st.number_input("Rata-rata kedatangan (truk/jam)", 1.0, 50.0, float(p_curr["arrival_rate"]))
            peak_range = st.slider(
                "Rentang jam sibuk (WIB)",
                min_value=0, max_value=23,
                value=(int(p_curr["peak_start_hour"]), int(p_curr["peak_end_hour"])),
                help="Geser sesuai jam paling ramai truk datang (rujukan jurnal: 07:00–10:00 WIB)."
            )
            peak_pct = st.slider(
                "Kenaikan truk saat jam sibuk (%)",
                min_value=0, max_value=200, value=default_peak_pct, step=10,
                help="Contoh: 50% berarti jumlah truk saat jam sibuk 1,5x lebih ramai dari jam normal."
            )
            parking_cap = st.number_input(
                "Kapasitas area parkir antrean (truk)", 1, 50, int(p_curr["parking_cap"]),
                help="Batas maksimal truk menunggu di dalam gudang sebelum meluber ke luar (rujukan jurnal: 5 truk)."
            )
            free = st.number_input("Waktu bebas denda (menit)", 0, 480, int(p_curr["free_time"]))
            rate = st.number_input("Tarif demurrage (Rp/jam/truk)", 0, value=int(p_curr["demurrage_rate"]), step=10000)

        with b:
            st.markdown(
                '<div class="card"><div class="card-title">⏱️ Proses & Kapasitas Dock</div>'
                '<div class="card-sub">Durasi layanan & jumlah resource aktif</div></div>',
                unsafe_allow_html=True
            )
            inspect = st.number_input("Cek dokumen & inspeksi (menit)", 0.0, 120.0, float(p_curr["inspection_time"]))
            unload = st.number_input("Waktu bongkar muat (menit)", 5.0, 180.0, float(p_curr["unloading_time"]))
            bays = st.number_input("Jumlah loading bay", 1, 30, int(p_curr["num_bays"]))
            teams = st.number_input("Jumlah tim bongkar", 1, 30, int(p_curr["num_teams"]))
            forks = st.number_input("Jumlah forklift", 1, 30, int(p_curr["num_forklifts"]))

        with c:
            st.markdown(
                '<div class="card"><div class="card-title">💰 Biaya Tambahan per Unit / Hari</div>'
                '<div class="card-sub">Dipakai saat membandingkan skenario AI</div></div>',
                unsafe_allow_html=True
            )
            st.info("Biaya sewa/upah ekstra per hari jika skenario menambah **1 unit** bay, tim, atau forklift.")
            cost_bay = st.number_input("Biaya sewa 1 loading bay (Rp/hari)", 0, value=int(c_curr["num_bays"]), step=50000)
            cost_team = st.number_input("Upah 1 tim bongkar (Rp/hari)", 0, value=int(c_curr["num_teams"]), step=50000)
            cost_fork = st.number_input("Biaya sewa 1 forklift (Rp/hari)", 0, value=int(c_curr["num_forklifts"]), step=50000)

        submitted = st.form_submit_button("Simpan & Jalankan Simulasi", type="primary", use_container_width=True)

    if submitted:
        new_p = {
            "arrival_rate": arrival,
            "peak_start_hour": peak_range[0],
            "peak_end_hour": peak_range[1],
            "peak_factor": 1.0 + (peak_pct / 100.0),
            "parking_cap": parking_cap,
            "free_time": free,
            "demurrage_rate": rate,
            "inspection_time": inspect,
            "unloading_time": unload,
            "num_bays": bays,
            "num_teams": teams,
            "num_forklifts": forks,
        }
        new_costs = {"num_bays": cost_bay, "num_teams": cost_team, "num_forklifts": cost_fork}

        with st.spinner("Menjalankan 30 kali simulasi untuk 24 jam operasional..."):
            st.session_state["params"] = new_p
            st.session_state["costs"] = new_costs
            st.session_state["base"] = simulate(new_p)
            st.session_state["param_saved"] = True
            st.session_state.pop("scenarios", None)

    if st.session_state.get("param_saved"):
        st.success("✅ Parameter berhasil dibaca dan simulasi selesai dijalankan! Silakan buka tab **2. Hasil Simulasi**.")

    with st.expander("📚 Landasan Jurnal Parameter (Ramadhanti et al., 2026)"):
        st.markdown("""
- **Jam Sibuk & Kedatangan Acak (RPN 567):** Penumpukan truk pada jam sibuk (contoh 07:00–10:00 WIB) merupakan pemicu utama antrean.
- **Jumlah Loading Bay (RPN 336):** Keterbatasan jumlah *dock* memicu penumpukan saat truk datang bersamaan.
- **Kapasitas Area Parkir Antrean (RPN 216):** Area parkir yang terbatas (contoh 5 truk) menyebabkan truk meluber keluar area gudang (*spillback*).
- **Pengembangan DSS:** Parameter *biaya/demurrage*, jumlah *tim bongkar*, *forklift*, dan pendekatan *stokastik 30 replikasi* ditambahkan sebagai ekstensi model untuk menjawab saran penelitian lanjutan jurnal.
""")

p = st.session_state["params"]
costs = st.session_state["costs"]
base = st.session_state["base"]

# ---------- TAB 2 ----------
with tabs[1]:
    st.subheader("Ringkasan Performa Gudang Saat Ini")
    st.caption(
        f"Rata-rata 30 replikasi (24 jam) • Jam sibuk pukul **{p['peak_start_hour']:02d}:00–{p['peak_end_hour']:02d}:00** "
        f"(kenaikan **{(p['peak_factor'] - 1) * 100:.0f}%**) • Kapasitas parkir antrean: **{p['parking_cap']} truk**."
    )

    m = st.columns(5)
    m[0].metric("Truk Selesai / Datang", f"{base['served']:.0f} / {base['arrived']:.0f}")
    m[1].metric("Rata-rata Tunggu", f"{base['avg_wait']:.0f} menit")
    m[2].metric("Tunggu Terlama", f"{base['max_wait']:.0f} menit")
    m[3].metric("Puncak Meluber", f"{base['max_overflow']:.1f} truk")
    m[4].metric("Estimasi Demurrage", f"Rp {base['demurrage']:,.0f}")

    hours = np.arange(len(base["queue"])) / 2
    fig = px.area(
        x=hours, y=base["queue"],
        labels={"x": "Jam Operasional (0–24)", "y": "Rata-rata Truk Mengantre"},
        title="Pergerakan Antrean Truk Sepanjang Hari"
    )
    fig.update_traces(line_color="#2563EB", fillcolor="rgba(37, 99, 235, 0.14)", line_width=3)
    fig.add_vrect(
        x0=p["peak_start_hour"], x1=p["peak_end_hour"],
        fillcolor="#F59E0B", opacity=0.18, line_width=0,
        annotation_text="Jam Sibuk", annotation_position="top left"
    )
    fig.add_hline(
        y=p["parking_cap"],
        line_dash="dash", line_color="#EF4444", line_width=2,
        annotation_text=f"Batas Parkir ({p['parking_cap']} truk)",
        annotation_position="top right"
    )
    fig.update_layout(
        plot_bgcolor="white", paper_bgcolor="white",
        margin=dict(t=50, b=30, l=20, r=20),
        hovermode="x unified"
    )
    st.plotly_chart(fig, use_container_width=True)

    # Penjelasan grafik tepat di bawah grafik
    top = int(np.argmax(base["queue"]))
    load = {
        "Loading Bay": p["arrival_rate"] * (p["inspection_time"] + p["unloading_time"]) / 60 / p["num_bays"],
        "Tim Bongkar": p["arrival_rate"] * p["unloading_time"] / 60 / p["num_teams"],
        "Forklift": p["arrival_rate"] * p["unloading_time"] / 60 / p["num_forklifts"],
    }
    worst = max(load, key=load.get)
    overflow_note = (
        f"Antrean sempat meluber melewati batas parkir ({p['parking_cap']} truk) sekitar **{base['overflow_pct']:.0f}%** "
        f"dari waktu pengamatan, dengan puncak luberan **{base['max_overflow']:.1f} truk** di luar area."
        if base["max_overflow"] > 0
        else f"Antrean tetap tertampung di dalam kapasitas parkir ({p['parking_cap']} truk) sepanjang hari."
    )
    status = (
        "Kapasitas sudah kewalahan (≥100%), sehingga antrean cenderung terus menumpuk."
        if load[worst] >= 1
        else "Kapasitas rata-rata masih cukup (<100%), namun lonjakan antrean tetap terjadi saat jam sibuk."
    )

    st.info(
        f"**💡 Penjelasan & Temuan Utama Grafik:**\n"
        f"- **Titik antrean tertinggi:** terjadi pada jam ke-**{hours[top]:g}** dengan rata-rata **{base['queue'][top]:.1f} truk** menunggu.\n"
        f"- **Risiko parkir (*spillback*):** {overflow_note}\n"
        f"- **Bottleneck utama:** **{worst}** (utilisasi sekitar **{load[worst]:.0%}**). {status}"
    )

    u_cols = st.columns(3)
    for col, (name, val) in zip(u_cols, load.items()):
        with col:
            st.progress(min(float(val), 1.0), text=f"Utilisasi {name}: {val:.0%}")

# ---------- TAB 3 ----------
with tabs[2]:
    st.subheader("Rekomendasi Skenario Perbaikan oleh AI")
    st.caption("AI menyusun 3 kombinasi penambahan resource berdasarkan bottleneck dan risiko luberan parkir di simulasi.")

    if st.button("✨ Buat 3 Skenario Rekomendasi", type="primary"):
        try:
            with st.spinner("AI sedang menganalisis data gudang Anda..."):
                st.session_state["scenarios"] = ai_scenarios(p, base)
        except Exception as e:
            st.error(f"Skenario gagal dibuat: {e}")

    scenarios = st.session_state.get("scenarios", [])
    if scenarios:
        cols = st.columns(len(scenarios))
        for col, sc in zip(cols, scenarios):
            with col:
                st.markdown(f"""
                <div class="card">
                    <div class="card-title">🚀 {sc['name']}</div>
                    <div class="card-sub" style="margin-bottom:10px;">{sc['rationale']}</div>
                    <span style="background:#EFF6FF;color:#1D4ED8;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;margin-right:6px;">Bay: {sc['num_bays']}</span>
                    <span style="background:#ECFDF5;color:#047857;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;margin-right:6px;">Tim: {sc['num_teams']}</span>
                    <span style="background:#FFFBEB;color:#B45309;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;">Forklift: {sc['num_forklifts']}</span>
                </div>
                """, unsafe_allow_html=True)

# ---------- TAB 4 ----------
with tabs[3]:
    st.subheader("Perbandingan Biaya & Keputusan Terbaik")
    if "scenarios" not in st.session_state:
        st.info("Belum ada skenario pembanding. Silakan buka tab **3. Skenario AI** dan buat skenario terlebih dahulu.")
    else:
        rows = []
        for sc in [{"name": "Kondisi saat ini", **p}] + st.session_state["scenarios"]:
            q = {**p, **{k: sc[k] for k in costs}}
            res = simulate(q)
            invest = sum((q[k] - p[k]) * v for k, v in costs.items())
            rows.append({
                "Skenario": sc["name"],
                "Bay": q["num_bays"],
                "Tim": q["num_teams"],
                "Forklift": q["num_forklifts"],
                "Tunggu (menit)": round(res["avg_wait"], 1),
                "Luber (truk)": round(res["max_overflow"], 1),
                "Demurrage": round(res["demurrage"]),
                "Biaya tambahan": invest,
                "Total": round(res["demurrage"] + invest),
            })
        df = pd.DataFrame(rows)
        best = df.loc[df["Total"].idxmin()]
        st.success(
            f"🏆 **Opsi Paling Hemat:** **{best['Skenario']}** — total **Rp {best['Total']:,.0f}/hari** "
            f"(rata-rata tunggu **{best['Tunggu (menit)']} menit**, puncak luberan **{best['Luber (truk)']} truk**)."
        )

        chart = px.bar(
            df, x="Skenario", y=["Demurrage", "Biaya tambahan"],
            labels={"value": "Rupiah per hari", "variable": "Komponen Biaya"},
            title="Perbandingan Total Biaya Harian per Skenario",
            color_discrete_sequence=["#EF4444", "#2563EB"]
        )
        chart.update_layout(plot_bgcolor="white", paper_bgcolor="white", barmode="stack")
        st.plotly_chart(chart, use_container_width=True)

        for col, row in zip(st.columns(len(df)), rows):
            donut = px.pie(
                names=["Demurrage", "Biaya tambahan"], hole=0.58, title=row["Skenario"],
                values=[row["Demurrage"], row["Biaya tambahan"]],
                color_discrete_sequence=["#EF4444", "#2563EB"]
            )
            donut.update_traces(sort=False, textinfo="percent")
            donut.update_layout(showlegend=False, height=250, margin=dict(t=40, b=10, l=10, r=10))
            col.plotly_chart(donut, use_container_width=True)

        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Unduh Laporan (CSV)",
            df.to_csv(index=False, sep=";").encode("utf-8-sig"),
            "laporan_dockwise.csv", "text/csv"
        )
