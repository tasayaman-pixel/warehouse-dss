import json
import random
import re

import google.generativeai as genai
import numpy as np
import pandas as pd
import plotly.express as px
import simpy
import streamlit as st

st.set_page_config(page_title="DockWise", page_icon="🚚", layout="wide")

st.markdown("""<style>
.hero{background:#17324D;color:#fff;padding:22px 28px;border-radius:6px;border-bottom:8px solid #F2B705;margin-bottom:20px}
.hero h1{color:#fff;margin:0;font-size:30px}.hero p{margin:6px 0 0;color:#D5E0EA}
[data-testid="stMetric"]{border:1px solid #8884;border-left:5px solid #F2B705;border-radius:6px;padding:12px}
.stButton>button,.stDownloadButton>button{font-weight:600;min-height:44px}
</style>""", unsafe_allow_html=True)


def hero(subtitle):
    st.markdown(f'<div class="hero"><h1>🚚 DockWise</h1><p>{subtitle}</p></div>', unsafe_allow_html=True)


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


# ---------- LOGIN (demo) ----------
if not st.session_state.get("login"):
    hero("Masuk untuk menganalisis bottleneck bongkar muat gudang 3PL")
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid, st.form("login_form"):
        user = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Masuk", type="primary", use_container_width=True):
            if user == secret("APP_USER", "manager") and password == secret("APP_PASSWORD", "gudang"):
                st.session_state["login"] = True
                st.rerun()
            st.error("Username atau password salah.")
    st.stop()

if st.sidebar.button("Keluar"):
    st.session_state.clear()
    st.rerun()

hero("Sistem pendukung keputusan investasi resource untuk loading dock gudang 3PL")


# ---------- SIMULASI ----------
def simulate(p, n_rep=30, seed=42):
    horizon, peak_start, peak_end = 24 * 60, 8 * 60, 11 * 60
    rows, queues = [], []
    for r in range(n_rep):
        # Angka acak sama untuk tiap skenario agar perbandingannya adil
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
                    "unload": rng.expovariate(1 / p["unloading_time"])})

        env = simpy.Environment()
        bays = simpy.Resource(env, p["num_bays"])
        teams = simpy.Resource(env, p["num_teams"])
        forks = simpy.Resource(env, p["num_forklifts"])
        queue = []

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
                queue.append(len(bays.queue) + len(teams.queue) + len(forks.queue))
                yield env.timeout(30)

        for x in trucks:
            env.process(truck(x))
        env.process(monitor())
        env.run(until=horizon)

        # Truk yang belum selesai di jam ke-24 tetap dihitung
        stay = [(x["end"] if x["end"] is not None else horizon) - x["arrival"] for x in trucks]
        wait = [max(0, s - x["unload"] - x["inspect"]) if x["end"] is not None else s
                for s, x in zip(stay, trucks)]
        rows.append((
            len(trucks),
            sum(x["end"] is not None for x in trucks),
            np.mean(wait) if wait else 0,
            max(wait, default=0),
            sum(max(0, s - p["free_time"]) for s in stay) / 60))
        queues.append(queue)

    arrived, served, avg_wait, max_wait, excess = np.mean(rows, axis=0)
    return {"arrived": arrived, "served": served, "avg_wait": avg_wait, "max_wait": max_wait,
            "demurrage": excess * p["demurrage_rate"], "queue": np.mean(queues, axis=0)}


# ---------- AI ----------
def ai_scenarios(p, base):
    key = secret("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY belum ada di Streamlit Secrets.")
    genai.configure(api_key=key)
    prompt = f"""Kamu analis operasional loading dock gudang 3PL.
Kondisi: {json.dumps(p)}
Rata-rata tunggu {base['avg_wait']:.1f} menit, denda Rp {base['demurrage']:,.0f} per hari.
Satuan waktu dalam menit, arrival_rate dalam truk/jam, peak_factor berlaku pukul 08.00-11.00.
Beri 3 skenario penambahan resource yang berbeda. Jawab JSON murni:
{{"scenarios":[{{"name":"...","num_bays":1,"num_teams":1,"num_forklifts":1,"rationale":"..."}}]}}"""
    text = genai.GenerativeModel("models/gemini-3.5-flash").generate_content(prompt).text
    data = json.loads(re.search(r"\{.*\}", text, re.DOTALL).group(0))["scenarios"]
    for sc in data:
        for k in ("num_bays", "num_teams", "num_forklifts"):
            sc[k] = max(p[k], int(sc[k]))
    return data


tabs = st.tabs(["1. Parameter", "2. Simulasi", "3. Skenario AI", "4. Keputusan"])

# ---------- TAB 1 ----------
with tabs[0]:
    st.subheader("Masukkan kondisi operasional gudang")
    a, b, c = st.columns(3)
    with a:
        st.markdown("**Kedatangan truk**")
        arrival = st.number_input("Rata-rata kedatangan (truk/jam)", 1.0, 50.0, 8.0)
        peak = st.number_input("Pengali jam sibuk, 08.00–11.00", 1.0, 3.0, 1.5, 0.1,
                               help="1,5 berarti kedatangan naik 50%. Isi 1 jika tidak ada jam sibuk.")
        free = st.number_input("Waktu bebas denda (menit)", 0, 480, 60, help="Sesuai kontrak.")
        rate = st.number_input("Tarif demurrage (Rp/jam/truk)", 0, value=150000, step=10000)
    with b:
        st.markdown("**Proses dan resource**")
        inspect = st.number_input("Cek dokumen dan inspeksi (menit)", 0.0, 120.0, 10.0)
        unload = st.number_input("Waktu bongkar (menit)", 5.0, 180.0, 25.0)
        bays = st.number_input("Loading bay", 1, 30, 2)
        teams = st.number_input("Tim bongkar", 1, 30, 2)
        forks = st.number_input("Forklift", 1, 30, 3)
    with c:
        st.markdown("**Biaya tambahan per unit per hari**")
        cost_bay = st.number_input("Loading bay (Rp)", 0, value=250000, step=50000)
        cost_team = st.number_input("Tim bongkar (Rp)", 0, value=400000, step=50000)
        cost_fork = st.number_input("Forklift (Rp)", 0, value=150000, step=50000)
        st.caption("Nilai awal hanya contoh. Ganti dengan harga sewa atau upah sebenarnya.")

    with st.expander("Jurnal pendukung parameter"):
        st.markdown("""
- Jumlah dock dan tenaga bongkar muat: [studi loading dock PT ABC, EPI IJE](https://cot.unhas.ac.id/journals/index.php/epiije/article/download/1857/1218/)
- Jumlah dock dan waktu muat: [Ardiansyah dkk., 2024](https://publikasi.mercubuana.ac.id/index.php/oe/article/view/28470)
- Inspeksi di dock dan area operasi: [Winter Simulation Conference 2005](https://www.informs-sim.org/wsc05papers/199.pdf)
- Kepadatan jam sibuk: [pemodelan kemacetan truk kargo udara](https://pure.uva.nl/ws/files/271920500/Modeling_Truck_Congestion_in_Landside_Air_Cargo_Processes.pdf)
""")

p = {"arrival_rate": arrival, "peak_factor": peak, "free_time": free, "demurrage_rate": rate,
     "inspection_time": inspect, "unloading_time": unload, "num_bays": bays,
     "num_teams": teams, "num_forklifts": forks}
costs = {"num_bays": cost_bay, "num_teams": cost_team, "num_forklifts": cost_fork}

# Skenario lama dibuang kalau parameter berubah
if st.session_state.get("params") != p:
    st.session_state["params"] = p
    st.session_state.pop("scenarios", None)

base = simulate(p)

# ---------- TAB 2 ----------
with tabs[1]:
    st.subheader("Kondisi saat ini (rata-rata 30 simulasi, 24 jam)")
    m = st.columns(4)
    m[0].metric("Truk selesai / datang", f"{base['served']:.0f} / {base['arrived']:.0f}")
    m[1].metric("Rata-rata tunggu", f"{base['avg_wait']:.0f} menit")
    m[2].metric("Tunggu terlama", f"{base['max_wait']:.0f} menit")
    m[3].metric("Demurrage per hari", f"Rp {base['demurrage']:,.0f}")

    hours = np.arange(len(base["queue"])) / 2
    fig = px.line(x=hours, y=base["queue"], labels={"x": "Jam", "y": "Truk mengantre"},
                  title="Panjang antrean sepanjang hari")
    fig.update_traces(line_color="#D99A00", line_width=3)
    fig.add_vrect(x0=8, x1=11, fillcolor="gray", opacity=0.15, line_width=0, annotation_text="Jam sibuk")
    st.plotly_chart(fig, use_container_width=True)

    top = int(np.argmax(base["queue"]))
    load = {
        "loading bay": arrival * (inspect + unload) / 60 / bays,
        "tim bongkar": arrival * unload / 60 / teams,
        "forklift": arrival * unload / 60 / forks}
    worst = max(load, key=load.get)
    status = ("Kapasitasnya kurang, sehingga antrean cenderung terus bertambah." if load[worst] >= 1
              else "Kapasitas rata-rata masih cukup, tetapi antrean tetap bisa muncul saat ramai.")
    st.info(f"**Cara membaca:** sumbu datar adalah jam simulasi, sumbu tegak jumlah truk yang menunggu. "
            f"Antrean tertinggi sekitar **{base['queue'][top]:.1f} truk** pada jam ke-**{hours[top]:g}**.\n\n"
            f"Di luar jam sibuk, resource paling terbebani adalah **{worst}** "
            f"(beban {load[worst]:.0%}). {status}")

# ---------- TAB 3 ----------
with tabs[2]:
    st.subheader("Usulan perbaikan dari AI")
    if st.button("Buat 3 skenario", type="primary"):
        try:
            with st.spinner("AI sedang menyusun skenario..."):
                st.session_state["scenarios"] = ai_scenarios(p, base)
        except Exception as e:
            st.error(f"Skenario gagal dibuat: {e}")
    for sc in st.session_state.get("scenarios", []):
        with st.container(border=True):
            st.markdown(f"**{sc['name']}**")
            st.write(sc["rationale"])
            st.caption(f"Bay {sc['num_bays']}, tim bongkar {sc['num_teams']}, forklift {sc['num_forklifts']}")

# ---------- TAB 4 ----------
with tabs[3]:
    st.subheader("Perbandingan biaya harian")
    if "scenarios" not in st.session_state:
        st.info("Buat skenario di tab 3 terlebih dahulu.")
    else:
        rows = []
        for sc in [{"name": "Kondisi saat ini", **p}] + st.session_state["scenarios"]:
            q = {**p, **{k: sc[k] for k in costs}}
            res = simulate(q)
            invest = sum((q[k] - p[k]) * v for k, v in costs.items())
            rows.append({"Skenario": sc["name"], "Bay": q["num_bays"], "Tim": q["num_teams"],
                         "Forklift": q["num_forklifts"], "Tunggu (menit)": round(res["avg_wait"], 1),
                         "Demurrage": round(res["demurrage"]), "Biaya tambahan": invest,
                         "Total": round(res["demurrage"] + invest)})
        df = pd.DataFrame(rows)
        best = df.loc[df["Total"].idxmin()]
        st.success(f"Biaya terendah: **{best['Skenario']}**, Rp {best['Total']:,.0f} per hari.")
        chart = px.bar(df, x="Skenario", y=["Demurrage", "Biaya tambahan"],
                       labels={"value": "Rupiah per hari", "variable": "Komponen"},
                       color_discrete_sequence=["#C8452D", "#17809A"])
        st.plotly_chart(chart, use_container_width=True)
        st.caption("Tiap batang adalah total biaya satu skenario. Merah: denda. Biru: biaya resource tambahan. "
                   "Batang terendah paling hemat.")
        for col, row in zip(st.columns(len(df)), rows):
            donut = px.pie(names=["Demurrage", "Biaya tambahan"], hole=0.55, title=row["Skenario"],
                           values=[row["Demurrage"], row["Biaya tambahan"]],
                           color_discrete_sequence=["#C8452D", "#17809A"])
            donut.update_traces(sort=False)
            donut.update_layout(showlegend=False, height=260)
            col.plotly_chart(donut, use_container_width=True)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("Unduh laporan (CSV)", df.to_csv(index=False, sep=";").encode("utf-8-sig"),
                           "laporan_dockwise.csv", "text/csv")
