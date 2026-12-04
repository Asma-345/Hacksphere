"""app.py - Streamlit dashboard.  Run:  streamlit run app.py
Reads the same state as `python main.py`; the sidebar feeds files/messages through the SAME run() pipeline (no separate logic)."""
import os, json, shutil
import pandas as pd
import streamlit as st
import main as M
from rules_engine import world, AREAS, PRIORITY

st.set_page_config(page_title="Flood Relief Planner", page_icon="🛟", layout="wide")
st.markdown("""<style>
.badge{display:inline-block;padding:2px 9px;border-radius:12px;font-size:12px;font-weight:700;margin-right:6px}
.pass{background:#dff5e3;color:#14692a}.warn{background:#fff1cc;color:#8a5a00}.fail{background:#fde1df;color:#a3201a}.info{background:#e3ecfb;color:#1a4f9c}
.card{border:1px solid #e3e3e3;border-radius:12px;padding:10px 14px;margin:6px 0;background:#fff}
.small{color:#666;font-size:12px}
</style>""", unsafe_allow_html=True)
M.LR.env()

# ---------------------------------------------------------------- sidebar: same pipeline as the CLI
with st.sidebar:
    st.header("🛟 Relief planner")
    st.caption(f"Model: **{os.environ.get('LLM_MODEL', 'not set')}**  \nModel reads · code decides")
    up = st.file_uploader("Message pack / new messages (.txt)", type=["txt"])
    txt = st.text_area("…or paste a new message", height=110, placeholder="e.g. Ration supplier: rate ab Rs 280 per kg ho gaya hai")
    if st.button("▶ Run (same pipeline as CLI)", type="primary"):
        raw = up.getvalue().decode("utf-8") if up else txt
        if raw.strip():
            with st.spinner("Reading with model, planning with code…"):
                M.run(raw)
            st.rerun()
        else:
            st.warning("Upload a file or paste a message first.")
    if st.button("♻ Reset session (before a fresh judged run)"):
        shutil.rmtree(M.D, ignore_errors=True); shutil.rmtree(M.OUT, ignore_errors=True); st.rerun()
    st.markdown("---")
    st.caption("Model calls happen in **reading** only. Shelter, food, transport, medical, budget and shifts are computed by code (0 calls).")

S = M.load()
if not S or not S["runs"]:
    st.title("Flood Relief Camp & Supply Distribution")
    st.info("No plan yet. Run `python main.py messages.txt` in a terminal, or upload the message file in the sidebar.")
    st.stop()

P = world(S["recs"]); A = P["areas"]; runs = S["runs"]
calls = [c for r in runs for c in r["calls"]]; tok = sum(c["tot"] for c in calls if isinstance(c.get("tot"), int))
badge = lambda c: "pass" if c["ok"] else "warn" if c["ok"] is None else "fail"
bad = [c for c in P["checks"] if c["ok"] is False]

st.title("🛟 Flood Relief Operation Plan")
st.markdown(f"<span class='badge {'fail' if bad else 'pass'}'>{'PLAN HAS FAILED CHECKS' if bad else 'PLAN VALID'}</span>"
            f"<span class='badge info'>{len(S['recs'])} messages used</span><span class='badge warn'>{len(S['rej'])} ignored/rejected</span>"
            f"<span class='badge info'>{runs[-1]['label']}</span>", unsafe_allow_html=True)

sh, fd, tr, bd = A["shelter"], A["food"], A["transport"], A["budget"]
spent = sum(p["spent"] for p in bd.get("pools", [])); funds = sum(p["total"] for p in bd.get("pools", []))
k = st.columns(6)
k[0].metric("Families", f"{sh.get('families', 0):g}"); k[1].metric("People", sh.get("people", 0))
k[2].metric("Ration kg", f"{fd.get('need_kg', 0):,}"); k[3].metric("Trips", sum(tr.get("trips_by_vehicle", {}).values()))
k[4].metric("Spent / funds", f"Rs {spent / 1000:,.0f}k / {funds / 1000:,.0f}k"); k[5].metric("Tokens (all runs)", f"{tok:,}", f"{len(calls)} calls")

T = st.tabs(["📋 Overview", "🏕 Shelter", "🍚 Food", "🚚 Transport", "💊 Medical", "💰 Budget", "🧑‍🤝‍🧑 Shifts", "✉️ Messages", "🔍 Trace"])

with T[0]:
    st.subheader("Rule checks")
    cols = st.columns(2)
    for i, c in enumerate(P["checks"]):
        cols[i % 2].markdown(f"<div class='card'><span class='badge {badge(c)}'>{'PASS' if c['ok'] else 'WARN' if c['ok'] is None else 'FAIL'}</span>"
                             f"<span class='badge info'>{c['code']}</span><b>{c['name']}</b><br><span class='small'>{c['detail']} · source msg {c['src']}</span></div>", unsafe_allow_html=True)
    st.info(PRIORITY)
    for n in P["notes"]: st.warning(n)
    st.subheader(f"Last run: {runs[-1]['label']}")
    for e in runs[-1]["events"]: st.markdown(f"- {e}")

with T[1]:
    if sh:
        df = pd.DataFrame(sh["camps"])
        for _, r in df.iterrows():
            st.markdown(f"**{r['camp']}** · {r['people']} of {r['capacity']} places · {r['families']} families")
            st.progress(min(1.0, r["people"] / r["capacity"]))
        st.caption("Each camp keeps a separate women-and-children section; the rest is the general section.")
        st.dataframe(df, hide_index=True)
        if "women_children_section" in df and len(df): st.bar_chart(df.set_index("camp")[["women_children_section", "other_section"]])
        c = st.columns(3); c[0].metric("Overflow (people)", sh["overflow"]); c[1].metric("Bedding kits", sh.get("bedding_kits", "-")); c[2].metric("Kits short", sh.get("bedding_kits_short", "-"))

with T[2]:
    if fd:
        c = st.columns(4); c[0].metric("Need (kg)", f"{fd['need_kg']:,}"); c[1].metric("Rate (Rs/kg)", f"{fd['price_per_kg']:g}"); c[2].metric("Funded (kg)", f"{fd['purchased_kg']:,}"); c[3].metric("Short (kg)", fd["short_kg"])
        st.caption("Formula: " + fd["formula"] + " · purchases follow the donor's release dates")
        rows = [dict(day=b["day"], kg=b["kg"], cost=b["cost"], **b["per_camp"]) for b in fd["batches"]]
        if rows: st.dataframe(pd.DataFrame(rows), hide_index=True)
        pc = {}
        for b in fd["batches"]:
            for cmp_, v in b["per_camp"].items(): pc[cmp_] = pc.get(cmp_, 0) + v
        if pc: st.bar_chart(pd.Series(pc, name="kg per camp"))

with T[3]:
    if tr:
        c = st.columns(max(1, len(tr["trips_by_vehicle"])))
        for i, (v, n) in enumerate(tr["trips_by_vehicle"].items()): c[i].metric(v, f"{n} trips")
        for u in tr["cold_chain_cannot_reach"]: st.warning(f"Generator vehicle cannot reach **{u}** (road rule) - vaccines/insulin there need referral.")
        for u in tr["unscheduled"]: st.error(f"Unscheduled load: {u}")
        df = pd.DataFrame(tr["trips"])
        if len(df):
            df["load %"] = (100 * df["load_kg"] / df["capacity_kg"]).round(0)
            st.dataframe(df, hide_index=True)
            st.bar_chart(df.assign(trip=[f"{i + 1}. {r.day} {r.vehicle}" for i, r in enumerate(df.itertuples())]).set_index("trip")["load %"])

with T[4]:
    md = A["medical"]
    if md:
        c = st.columns(3); c[0].metric("Medicine packs", f"{md['packs']}/{md['people']}"); c[1].metric("Doctor until", md["doctor_until"]); c[2].metric("Cold-chain vehicle", md["cold_chain_vehicle"] or "NONE")
        st.caption(md["note"])
        if md["daily_doctor_rounds"]: st.dataframe(pd.DataFrame(md["daily_doctor_rounds"]), hide_index=True)

with T[5]:
    if bd:
        for p in bd["pools"]:
            st.markdown(f"**{p['pool']}** · only for *{p['only_for']}*")
            st.progress(min(1.0, p["spent"] / p["total"]) if p["total"] else 0.0)
            st.caption(f"Rs {p['spent']:,.0f} spent of Rs {p['total']:,.0f} · Rs {p['left']:,.0f} left")
        st.bar_chart(pd.DataFrame(bd["pools"]).set_index("pool")[["spent", "left"]])
        st.dataframe(pd.DataFrame(bd["lines"]), hide_index=True)

with T[6]:
    s = A["shifts"]
    if s:
        c = st.columns(2); c[0].metric("Volunteers", s["volunteers"]); c[1].metric("Slots per day", s["slots_per_day"])
        st.dataframe(pd.DataFrame(s["doctor_coverage"]), hide_index=True)
        ro = pd.DataFrame(s["roster"]); day = st.selectbox("Day", ro["day"].unique())
        st.dataframe(ro[ro.day == day].drop(columns="day"), hide_index=True)
        wl = {}
        for r in s["roster"]:
            for i in [x for x in str(r["ids"]).split(",") if x]: wl[int(i)] = wl.get(int(i), 0) + 1
        st.caption("Shifts worked per volunteer over the operation (rotation keeps it fair)")
        st.bar_chart(pd.Series(wl).sort_index())

with T[7]:
    st.subheader("Rejected, ignored, superseded")
    for x in S["rej"]:
        st.markdown(f"<div class='card'><span class='badge {'fail' if x['kind'] == 'rejected' else 'warn'}'>{x['kind'].upper()}</span><span class='badge info'>{x.get('code', '')}</span>"
                    f"<b>msg {x['i']}</b> ({x['s']})<br><span class='small'>{x['why']}</span></div>", unsafe_allow_html=True)
    for l in P["log"]:
        st.markdown(f"<div class='card'><span class='badge warn'>{'CONFLICT' if l['why'].startswith('CONFLICT') else 'STALE' if l['why'].startswith('STALE') else 'R-VALID'}</span> <span class='small'>{l['why']}</span></div>", unsafe_allow_html=True)
    st.subheader("Facts the plan is built on (decision → source message)")
    st.dataframe(pd.DataFrame(P["facts"]), hide_index=True)

with T[8]:
    st.caption("Areas that make model calls: **reading only**. Token counts are copied from each model response.")
    for r in runs:
        a = sum(c["tin"] for c in r["calls"] if isinstance(c["tin"], int)); b = sum(c["tout"] for c in r["calls"] if isinstance(c["tout"], int)); t = sum(c["tot"] for c in r["calls"] if isinstance(c["tot"], int))
        st.markdown(f"#### {r['label']}")
        m = st.columns(4); m[0].metric("Calls", len(r["calls"])); m[1].metric("Input tokens", a); m[2].metric("Output tokens", b); m[3].metric("Total tokens", t)
        for c in r["calls"]:
            with st.expander(f"Call {c['n']} · {c['model']} · area={c['area']} · {c['tin']}/{c['tout']}/{c['tot']} tokens · {c['secs']}s"):
                st.text("INPUT"); st.code(c["input"], language=None); st.text("OUTPUT"); st.code(c["output"], language="json")
    st.success(f"TOTAL TOKENS (all runs): {tok:,} across {len(calls)} model calls")
    d = st.columns(3)
    for col, (name, f) in zip(d, [("trace.txt", "trace.txt"), ("final_plan.json", "final_plan.json"), ("execution_trace.json", "execution_trace.json")]):
        p = os.path.join(M.OUT, f)
        if os.path.exists(p): col.download_button("⬇ " + name, open(p, "rb").read(), file_name=name)
