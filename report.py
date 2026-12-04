"""report.py - presentation only (no model, no rules): terminal text, trace text and the static plan.html."""
import html
from rules_engine import AREAS, PRIORITY

ti = lambda c, k: c[k] if isinstance(c.get(k), int) else None


def tok(calls):
    """(in, out, total) copied from the model responses; calls whose API gave no usage are not guessed"""
    s = lambda k: sum(ti(c, k) or 0 for c in calls)
    return s("tin"), s("tout"), s("tot")


def tokstr(c):
    return "/".join("n/a" if ti(c, k) is None else str(c[k]) for k in ("tin", "tout", "tot"))


def text_trace(runs, only_last=False):
    out = []
    for r in (runs[-1:] if only_last else runs):
        a, b, t = tok(r["calls"])
        out.append(f"\n===== {r['label']} =====")
        for c in r["calls"]:
            out += [f"[call {c['n']}] model={c['model']} | area={c['area']} | tokens in/out/total = {tokstr(c)} | {c['secs']}s",
                    "  INPUT : " + str(c["input"]).replace("\n", "\n          "), "  OUTPUT: " + str(c["output"]).replace("\n", "\n          ")]
        if not r["calls"]: out.append("(no model call)")
        out.append("-- decisions / events --")
        out += ["  " + e for e in r["events"]]
        called = sorted({c["area"] for c in r["calls"]}) or ["none"]
        out.append(f"TOTAL TOKENS ({r['label']}): {t} (in {a}, out {b}) across {len(r['calls'])} model call(s); areas that called a model: {', '.join(called)}")
    if not only_last:
        calls = [c for r in runs for c in r["calls"]]
        a, b, t = tok(calls)
        out.append(f"\nTOTAL TOKENS (ALL RUNS): {t} (in {a}, out {b}) across {len(calls)} model call(s)")
    return "\n".join(out)


def text_plan(P):
    A = P["areas"]; o = ["", "================ PLAN ================"]
    s = A["shelter"]
    if s:
        o.append(f"SHELTER   {s['families']:g} families = {s['people']} people, overflow {s['overflow']}, bedding kits {s.get('bedding_kits', '-')}")
        o += [f"   {r['camp']}: {r['people']}/{r['capacity']} places, {r['families']} families, women+children section {r['women_children_section']}, general {r['other_section']}" for r in s["camps"]]
    f = A["food"]
    if f:
        o.append(f"FOOD      {f['formula']} = {f['need_kg']} kg @ Rs {f['price_per_kg']:g}; funded {f['purchased_kg']} kg, short {f['short_kg']} kg")
        o += [f"   buy {b['kg']} kg on {b['day']} (Rs {b['cost']:,.0f}) -> {b['per_camp']}" for b in f["batches"]]
    t = A["transport"]
    if t:
        o.append(f"TRANSPORT trips by vehicle {t['trips_by_vehicle']}; unscheduled {t['unscheduled']}; generator vehicle cannot reach {t['cold_chain_cannot_reach']}")
        o += [f"   {x['day']}: {x['vehicle']} {x['cargo']} {x['load_kg']}/{x['capacity_kg']} kg -> {x['stops']} (Rs {x['cost']:,.0f})" for x in t["trips"]]
    m = A["medical"]
    if m:
        o.append(f"MEDICAL   packs {m['packs']}/{m['people']}, doctor until {m['doctor_until']}, cold chain: {m['cold_chain_vehicle']}")
        o += [f"   {x['camp']}: doctor {x['doctor_on_site']}" for x in m["daily_doctor_rounds"]]
    b = A["budget"]
    if b: o += ["BUDGET"] + [f"   {p['pool']} (only {p['only_for']}): spent Rs {p['spent']:,.0f} of Rs {p['total']:,.0f}, left Rs {p['left']:,.0f}" for p in b["pools"]]
    sh = A["shifts"]
    if sh:
        o.append(f"SHIFTS    {sh['volunteers']} volunteers, {sh['slots_per_day']} slots/day, roster rows {len(sh['roster'])}")
        o += [f"   shift {c['shift']}: doctor {c['gap']}" for c in sh["doctor_coverage"]]
    o += ["", "CHECKS"] + [f"  [{'PASS' if c['ok'] else 'WARN' if c['ok'] is None else 'FAIL'}] {c['code']} {c['name']}: {c['detail']} (source msg {c['src']})" for c in P["checks"]]
    o += [""] + ["NOTE " + n for n in P["notes"]] + [PRIORITY]
    return "\n".join(o)


def _tbl(rows):
    rows = [r for r in rows if isinstance(r, dict)]
    if not rows: return ""
    ks = list(rows[0])
    return "<table><tr>" + "".join(f"<th>{html.escape(str(k))}</th>" for k in ks) + "</tr>" + "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(r.get(k, '')))}</td>" for k in ks) + "</tr>" for r in rows) + "</table>"


def _area(d):
    out = []
    kv = {k: v for k, v in d.items() if not isinstance(v, (list, dict))}
    if kv: out.append("<p>" + " &middot; ".join(f"<b>{html.escape(k)}</b> {html.escape(str(v))}" for k, v in kv.items()) + "</p>")
    for k, v in d.items():
        if isinstance(v, list) and v and isinstance(v[0], dict): out.append(f"<h4>{html.escape(k)}</h4>" + _tbl(v))
        elif isinstance(v, dict) and v: out.append(f"<p><b>{html.escape(k)}</b> {html.escape(str(v))}</p>")
    return "".join(out)


def page(S, P):
    runs = S["runs"]; calls = [c for r in runs for c in r["calls"]]; a, b, t = tok(calls)
    bad = [c for c in P["checks"] if c["ok"] is False]
    h = ["<!doctype html><meta charset=utf-8><title>Flood Relief Plan</title><style>body{font:14px system-ui;margin:24px;max-width:1100px}",
         "table{border-collapse:collapse;margin:6px 0}td,th{border:1px solid #ccc;padding:3px 8px;text-align:left}",
         ".pass{background:#dff5e3}.warn{background:#fff1cc}.fail{background:#fde1df}.b{padding:2px 8px;border-radius:10px;font-weight:700}",
         "pre{background:#f6f6f6;padding:8px;white-space:pre-wrap;overflow-x:auto}</style>",
         f"<h1>Flood Relief Operation Plan <span class='b {'fail' if bad else 'pass'}'>{'FAILED CHECKS' if bad else 'PLAN VALID'}</span></h1>",
         f"<p>{len(S['recs'])} messages used &middot; {len(S['rej'])} ignored/rejected &middot; total tokens {t} (in {a}, out {b}) in {len(calls)} model call(s)</p>", "<h2>Checks</h2><table>"]
    for c in P["checks"]:
        cl = "pass" if c["ok"] else "warn" if c["ok"] is None else "fail"
        h.append(f"<tr class={cl}><td>{'PASS' if c['ok'] else 'WARN' if c['ok'] is None else 'FAIL'}</td><td>{c['code']}</td><td>{html.escape(c['name'])}</td><td>{html.escape(c['detail'])}</td><td>msg {c['src']}</td></tr>")
    h.append(f"</table><p>{html.escape(PRIORITY)}</p>")
    for ar in AREAS:
        h.append(f"<h2>{ar.title()}</h2>" + (_area(P["areas"][ar]) or "<p>(no data)</p>"))
    h.append("<h2>Rejected / ignored messages</h2>" + (_tbl(S["rej"]) or "<p>none</p>"))
    h.append("<h2>Conflicts and stale facts</h2>" + ("<ul>" + "".join(f"<li>{html.escape(l['why'])}</li>" for l in P["log"]) + "</ul>" if P["log"] else "<p>none</p>"))
    h.append("<h2>Trace</h2><pre>" + html.escape(text_trace(runs)) + "</pre>")
    return "\n".join(h)
