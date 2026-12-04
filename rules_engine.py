"""rules_engine.py - ALL arithmetic, rules, planning and validation. Pure code, zero model calls, zero typed-in pack facts.
facts (from llm_reader) -> conflict resolution -> six-area plan -> validation checks (each with a rule code and source message)."""
import re, math, calendar
from datetime import date, timedelta

AREAS = ["shelter", "food", "transport", "medical", "budget", "shifts"]
NUMK = {"camp_cap", "wc_share", "families", "ppl_per_family", "kg_per_family_day", "fund", "price_ration_kg",
        "price_bedding_family", "price_medicine_person", "volunteers", "max_hours_day", "shift_hours",
        "min_per_shift", "op_days", "trips_per_day"}
KNOWN = NUMK | {"op_start", "op_end", "vehicle", "access", "doctor_until", "open", "close", "conflict_rule", "no_transfer", "proposal", "transfer", "other"}
SYN = {"food": ("food", "ration", "meal"), "medical": ("medic", "health", "vaccine", "insulin"), "shelter": ("shelter", "bedding", "camp", "tent"),
       "transport": ("transport", "vehicle", "fleet", "fuel", "truck")}
CODES = {"family count resolved": "R-COUNT", "camp capacity kept": "R-CAMP-CAP", "women-and-children section separate": "R-WC-SECTION",
         "ration kg fully funded": "R-FOOD-FUND", "weight limits kept": "R-WEIGHT", "closed roads avoided": "R-ROAD", "medicines carried with generator": "R-COLD",
         "cold chain reaches every camp": "R-COLD", "medicine packs funded": "R-MED-FUND", "volunteer rules kept": "R-VOLUNTEER",
         "all areas covered incl. doctor hours in shifts": "R-COVER", "doctor covers every shift": "R-COVER", "restricted funds respected": "R-FUND"}
PRIORITY = ("PRIORITY RULE when supply falls short: (1) cold-chain medicines, (2) food: every family gets the same "
            "ration and any shortfall falls on the LAST days, (3) transport needed to deliver food/medicine, "
            "(4) bedding kits, women-and-children families first. Money NEVER crosses fund pools: a shortfall is "
            "reported, never covered from another pool.")


def fareas(fo):
    s = " ".join(map(str, fo)).lower()
    return sorted(a for a, ws in SYN.items() if any(w in s for w in ws))


def num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool): return v
    try: return float(re.sub(r"[^\d.\-]", "", str(v)))
    except Exception: return None


def dk(d):
    try:
        m = re.match(r"\s*(\d{1,2})\s*([A-Za-z]{3})", str(d))
        return (list(calendar.month_abbr).index(m.group(2).title()), int(m.group(1)))
    except Exception: return (0, 0)


def dstr(t): return f"{t[1]} {calendar.month_abbr[t[0]]}" if t[0] else "?"


def drange(a, b):
    if not a[0] or not b[0]: return []
    x, y = date(2001, *a), date(2001, *b)
    return [dstr(((x + timedelta(i)).month, (x + timedelta(i)).day)) for i in range((y - x).days + 1)]


def tm(s):
    m = re.match(r"(\d{1,2})(?::(\d\d))?\s*([ap]m)?", str(s).lower().strip())
    h, mi, ap = int(m[1]), int(m[2] or 0), m[3]
    if ap == "pm" and h < 12: h += 12
    if ap == "am" and h == 12: h = 0
    return h * 60 + mi


hm = lambda x: f"{int(x) // 60:02d}:{int(x) % 60:02d}"
STOP = {"camp", "the", "and"}
toks = lambda s: {w for w in re.findall(r"[a-z0-9]+", str(s).lower()) if len(w) > 2 and w not in STOP}
same = lambda a, b: bool(toks(a) & toks(b))
money = lambda x: f"Rs {x:,.0f}"


def lrm(total, weights):
    """largest-remainder proportional split of an integer"""
    s = sum(weights.values()) or 1
    raw = {k: total * w / s for k, w in weights.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:int(round(total - sum(out.values())))]: out[k] += 1
    return out



# ------------------------------------------------------------------ facts -> world (code decides conflicts)
def build(recs):
    log, facts, rules, canon = [], [], {}, []
    for r in recs:
        if not r.get("rel", 1): continue
        md = dk(r.get("d")) if dk(r.get("d"))[0] else (99, 99)  # undated = newest (arrival order)
        for f in r.get("f") or []:
            if not isinstance(f, dict) or not f.get("k"):
                log.append(dict(src=r["i"], why=f"R-VALID malformed fact dropped from msg {r['i']}")); continue
            f = dict(f, src=r["i"], md=md, sender=r.get("s"))
            if f["k"] not in KNOWN:
                log.append(dict(src=r["i"], why=f"R-VALID unknown field '{f['k']}' (msg {r['i']}) kept as an unmodelled note")); f = dict(f, k="other", v=f"{f['k']}: {f.get('v')}")
            if f["k"] in NUMK:
                f["v"] = num(f.get("v"))
                if f["v"] is None:
                    log.append(dict(src=r["i"], why=f"R-VALID non-numeric value for '{f['k']}' dropped (msg {r['i']})")); continue
                if f["k"] == "wc_share" and f["v"] > 1: f["v"] /= 100
            for x in ("cap", "cost", "n"):
                if x in f: f[x] = num(f[x])
            if f["k"] == "camp_cap":      # same camp, different wording -> one camp
                c = next((x for x in canon if same(x, f.get("sc"))), None)
                if c is None: canon.append(str(f.get("sc")))
                else: f["sc"] = c
            facts.append(f)
    for f in facts:
        if f["k"] == "conflict_rule": rules[str(f.get("sc", "")).lower()] = (str(f.get("v", "")).lower(), f["src"])
    groups = {}
    for f in facts:
        if f["k"] in ("conflict_rule", "proposal", "transfer", "other", "no_transfer"): continue
        rk = next((x for x in rules if x[:4] == f["k"][:4]), None)
        g = (f["k"],) if rk else (f["k"], str(f.get("sc", "")).lower(), str(f.get("t", "")) if f["k"] in ("fund", "access") else "")
        groups.setdefault(g, []).append((f, rk))
    ch = [f for f in facts if f["k"] in ("other", "no_transfer")]
    for g, items in groups.items():
        fs = [f for f, _ in items]; rk = items[0][1]; rule, rsrc = rules.get(rk, ("latest", None))
        numeric = all(isinstance(f.get("v"), (int, float)) for f in fs)
        pick = (max(fs, key=lambda f: f["v"]) if rule.startswith("high") and numeric else
                min(fs, key=lambda f: f["v"]) if rule.startswith("low") and numeric else
                max(fs, key=lambda f: (f["md"], f["src"])))
        ch.append(pick)
        for f in fs:
            if f is pick: continue
            why = (f"CONFLICT {f['k']}: msg {f['src']}={f.get('v')} vs msg {pick['src']}={pick.get('v')} -> rule '{rule}' from msg {rsrc} keeps {pick.get('v')}"
                   if rk and rule != "latest" else
                   f"STALE {f['k']} ({f.get('sc', '')}): msg {f['src']}={f.get('v')} superseded by newer msg {pick['src']}={pick.get('v')}")
            log.append(dict(src=f["src"], why=why))
    return ch, log, facts



# ------------------------------------------------------------------ the planner (pure code)
def plan(ch, raw):
    g = lambda k: [f for f in ch if f["k"] == k]
    one = lambda k: (g(k) or [{}])[0].get("v")
    sr = lambda k: (g(k) or [{}])[0].get("src")
    P = dict(areas={a: {} for a in AREAS}, checks=[], notes=[], ctx={})
    chk = lambda n, ok, d, s=None: P["checks"].append(dict(name=n, ok=ok, detail=d, src=s, code=CODES.get(n, "R-CHECK")))
    fam, ppf, wc = one("families"), one("ppl_per_family"), one("wc_share")
    kg, price, mpr, bpr = one("kg_per_family_day"), one("price_ration_kg"), one("price_medicine_person"), one("price_bedding_family")
    caps = {f["sc"]: f["v"] for f in g("camp_cap")}
    days = drange(dk(one("op_start")), dk(one("op_end"))); nd = int(one("op_days") or len(days) or 0)
    if not days and nd: days = [f"Day {i + 1}" for i in range(nd)]
    di = lambda d: days.index(d) if d in days else 0
    people = int(math.ceil(fam * ppf)) if fam and ppf else 0
    if fam: chk("family count resolved", True, f"counts seen {sorted({f['v'] for f in raw if f['k'] == 'families'})} -> plan on {fam:g} families = {people} people", sr("families"))
    else: chk("family count resolved", False, "no family count found")

    # funds -> pools
    pools = {}
    for f in g("fund"):
        fo = f.get("for") or []; fo = [fo] if isinstance(fo, str) else fo
        p = pools.setdefault(f["sc"], dict(name=f["sc"], areas=fareas(fo), rel=[], total=0, spent=0, src=f["src"]))
        p["rel"].append((dk(f.get("t")), f["v"])); p["total"] += f["v"]
    pool_for = lambda a: next((p for p in pools.values() if a in p["areas"]), None) or next((p for p in pools.values() if not p["areas"]), None)
    lines = []

    # ---- shelter
    alloc = fa = {}
    if people and caps:
        tot = sum(caps.values()); alloc = lrm(min(people, tot), caps); over = max(0, people - tot)
        fa = lrm(int(fam), alloc) if over == 0 or True else {}
        rows = []
        for c in caps:
            w = math.ceil(alloc[c] * wc - 1e-9) if wc is not None else None
            rows.append(dict(camp=c, capacity=caps[c], people=alloc[c], families=fa[c], women_children_section=w, other_section=alloc[c] - w if w is not None else None))
        P["areas"]["shelter"] = dict(people=people, families=fam, overflow=over, camps=rows)
        chk("camp capacity kept", over == 0 and all(r["people"] <= r["capacity"] for r in rows), f"{people} people vs {tot} places" + (f", {over} OVER capacity" if over else ""), sr("camp_cap"))
        chk("women-and-children section separate", wc is not None, f"each camp keeps a separate women+children section ({wc:.0%} of people)" if wc is not None else "no women/children share found", sr("wc_share"))

    # ---- food
    batches = []; need = 0; bought = 0
    if fam and kg and nd:
        need = int(math.ceil(fam * kg * nd)); fp = pool_for("food")
        if fp and price:
            avail = 0
            for rd, amt in sorted(fp["rel"]):
                avail += amt; buy = min(need - bought, int(avail // price))
                if buy > 0:
                    day = dstr(rd) if days and rd > dk(days[0]) else (days[0] if days else "?")
                    batches.append(dict(day=day, kg=buy, cost=buy * price)); bought += buy; avail -= buy * price
        for b in batches: lines.append(("food", f"ration {b['kg']} kg @ {price:g}", b["cost"]))
        P["areas"]["food"] = dict(need_kg=need, price_per_kg=price, purchased_kg=bought, short_kg=need - bought,
                                  batches=[dict(b, per_camp=lrm(b["kg"], fa) if fa else {}) for b in batches],
                                  formula=f"{fam:g} families x {kg:g} kg x {nd} days")
        chk("ration kg fully funded", bought >= need, f"need {need} kg, funded {bought} kg" + (f"; shortfall falls on the last days ({(need - bought) / (fam * kg):.1f} days)" if bought < need else ""), sr("price_ration_kg"))

    # ---- transport
    V = [dict(name=f["sc"], ty=str(f.get("ty") or f["sc"]).lower(), n=int(f.get("n") or 1), tpd=int(next((t["v"] for t in g("trips_per_day") if not t.get("sc") or toks(t["sc"]) & toks(str(f.get("ty") or f["sc"]))), 1)), cap=f["cap"], cost=f["cost"], gen=bool(f.get("gen")), src=f["src"])
         for f in g("vehicle") if f.get("cap") and f.get("cost") is not None]
    vby = {v["name"]: v for v in V}; acc = g("access")

    def allowed(c, v):
        for f in acc:
            if same(f["sc"], c):
                vs = [str(x).lower() for x in (f["v"] if isinstance(f["v"], list) else [f["v"]]) if x]
                return any(x in v["ty"] or v["ty"] in x or x in v["name"].lower() for x in vs)
        return True

    trips, use, unsched, unreach = [], {}, [], []
    free = lambda v, d: use.get((v["name"], d), 0) < v["n"] * v["tpd"]
    cold = [v for v in V if v["gen"]]
    if V and days and caps:
        if cold:
            c0 = cold[0]; reach = [c for c in caps if allowed(c, c0)]; unreach = [c for c in caps if c not in reach]
            for i, d in enumerate(days):
                use[(c0["name"], i)] = use.get((c0["name"], i), 0) + 1
                trips.append(dict(veh=c0["name"], day=d, cap=c0["cap"], cost=c0["cost"], cargo="cold-chain medicines", load={}, stops=reach))
        dem = [(di(b["day"]), c, k) for b in batches for c, k in lrm(b["kg"], fa).items() if k > 0]
        for d0, c, k in sorted(dem, key=lambda x: (sum(allowed(x[1], v) for v in V), -x[2])):
            d = d0
            while k > 0 and d < len(days):
                for t in trips:
                    room = t["cap"] - sum(t["load"].values())
                    if k > 0 and t["day"] == days[d] and t["cargo"] == "rations" and allowed(c, vby[t["veh"]]) and room > 0:
                        take = min(k, room); t["load"][c] = t["load"].get(c, 0) + take; k -= take
                if k <= 0: break
                opts = [v for v in V if allowed(c, v) and free(v, d)]
                if not opts: d += 1; continue
                v = min(opts, key=lambda v: v["cost"] / min(k, v["cap"]))
                use[(v["name"], d)] = use.get((v["name"], d), 0) + 1
                take = min(k, v["cap"]); trips.append(dict(veh=v["name"], day=days[d], cap=v["cap"], cost=v["cost"], cargo="rations", load={c: take}, stops=[])); k -= take
            if k > 0: unsched.append((c, k))
        for t in trips:
            if t["cargo"] == "rations": t["stops"] = list(t["load"])
            lines.append(("transport", f"{t['veh']} trip {t['day']} ({t['cargo']})", t["cost"]))
        summ = {}
        for t in trips: summ[t["veh"]] = summ.get(t["veh"], 0) + 1
        P["areas"]["transport"] = dict(trips=[dict(day=t["day"], vehicle=t["veh"], cargo=t["cargo"], load_kg=sum(t["load"].values()), capacity_kg=t["cap"], stops=", ".join(t["stops"]), cost=t["cost"]) for t in trips],
                                       trips_by_vehicle=summ, unscheduled=unsched, cold_chain_cannot_reach=unreach)
        chk("weight limits kept", all(sum(t["load"].values()) <= t["cap"] for t in trips) and not unsched, "every trip load <= vehicle capacity" + (f"; UNSCHEDULED {unsched}" if unsched else ""), V[0]["src"])
        chk("closed roads avoided", all(allowed(c, vby[t["veh"]]) for t in trips for c in t["load"]), "no trip visits a camp its vehicle cannot reach", acc[0]["src"] if acc else None)
        chk("medicines carried with generator", bool(cold), "daily cold-chain run uses " + (cold[0]["name"] if cold else "NO generator vehicle in fleet"), cold[0]["src"] if cold else None)
        if unreach: chk("cold chain reaches every camp", None, f"WARNING: {', '.join(unreach)} unreachable by the generator vehicle; vaccines/insulin there need referral to a reachable camp", acc[0]["src"] if acc else None)

    # ---- medical
    if people:
        packs = people; mp = pool_for("medical")
        if mpr and mp: packs = min(people, int(mp["total"] // mpr))
        if mpr: lines.append(("medical", f"medicine packs x{packs}", packs * mpr))
        du = one("doctor_until"); o = one("open")
        rounds = []
        if du and o and caps:
            a, b = tm(o), tm(du); step = (b - a) / len(caps)
            rounds = [dict(camp=c, doctor_on_site=f"{hm(a + i * step)}-{hm(a + (i + 1) * step)}") for i, c in enumerate(caps)]
        P["areas"]["medical"] = dict(packs=packs, people=people, doctor_until=du, daily_doctor_rounds=rounds, cold_chain_vehicle=cold[0]["name"] if cold else None,
                                     note="vaccines/insulin only in the generator + cold-box vehicle" if cold else "NO generator vehicle")
        chk("medicine packs funded", packs >= people, f"{packs}/{people} packs", sr("price_medicine_person"))

    # ---- shifts (volunteers + doctor hours)
    Vn, mh, sh, o, c_, mps = one("volunteers"), one("max_hours_day"), one("shift_hours"), one("open"), one("close"), one("min_per_shift")
    if Vn and sh and o is not None and c_ is not None and mps and caps and days:
        Vn = int(Vn); mps = int(mps); o1, c2 = tm(o), tm(c_); ns = int((c2 - o1) // (sh * 60)); k = max(1, int((mh or sh) // sh)); need_s = len(caps) * ns * mps
        chk("volunteer rules kept", Vn * k >= need_s, f"need {need_s} slots/day ({len(caps)} camps x {ns} shifts x {mps}); {Vn} volunteers x {k} shift/day (max {mh}h, shift {sh}h)", sr("volunteers"))
        rows = []
        for i_, d in enumerate(days):
            load = {i: 0 for i in range(1, Vn + 1)}; busy = set()
            for s in range(ns):
                for c in caps:
                    ids = []
                    for _ in range(mps):
                        cand = [i for i in load if load[i] < k and (i, s) not in busy]
                        if cand:
                            i = min(cand, key=lambda i: (load[i], (i + i_) % Vn)); load[i] += 1; busy.add((i, s)); ids.append(i)
                    rows.append(dict(day=d, camp=c, shift=f"{hm(o1 + s * sh * 60)}-{hm(o1 + (s + 1) * sh * 60)}", volunteers=len(ids), ids=",".join(map(str, sorted(ids)))))
        du = one("doctor_until"); cov = []
        for s in range(ns):
            a, b = o1 + s * sh * 60, o1 + (s + 1) * sh * 60
            h = max(0, min(b, tm(du)) - a) / 60 if du else None
            cov.append(dict(shift=f"{hm(a)}-{hm(b)}", doctor_hours=h, gap=f"no doctor {hm(max(a, tm(du)))}-{hm(b)}" if du and h < sh else "covered"))
        P["areas"]["shifts"] = dict(volunteers=Vn, slots_per_day=need_s, doctor_coverage=cov, roster=rows)
        chk("all areas covered incl. doctor hours in shifts", bool(du), "doctor hours shown per shift" if du else "no doctor hours found", sr("doctor_until"))
        if du and any(c_["gap"] != "covered" for c_ in cov): chk("doctor covers every shift", None, "; ".join(c["gap"] for c in cov if c["gap"] != "covered") + " - volunteers + referral cover the gap", sr("doctor_until"))

    # ---- budget (restricted pools; trim bedding by priority if short)
    if fam and bpr:
        bp = pool_for("shelter"); other = sum(a for ar, _, a in lines if bp and pool_for(ar) is bp)
        kits = min(int(fam), int(max(0, bp["total"] - other) // bpr)) if bp else 0
        lines.append(("shelter", f"bedding kits x{kits}", kits * bpr)); P["areas"]["shelter"]["bedding_kits"] = kits
        P["areas"]["shelter"]["bedding_kits_short"] = int(fam) - kits
    out = []
    for ar, item, amt in lines:
        p = pool_for(ar)
        if p: p["spent"] += amt
        out.append(dict(area=ar, item=item, amount=amt, pool=p["name"] if p else "NO POOL"))
    if pools:
        P["areas"]["budget"] = dict(pools=[dict(pool=p["name"], only_for=",".join(p["areas"]) or "any", total=p["total"], spent=p["spent"], left=p["total"] - p["spent"]) for p in pools.values()], lines=out)
        chk("restricted funds respected", all(l["pool"] != "NO POOL" for l in out) and all(p["spent"] <= p["total"] + 1e-6 for p in pools.values()),
            "; ".join(f"{p['name']} {money(p['spent'])}/{money(p['total'])}" for p in pools.values()) + " - no cross-pool spending", min(p["src"] for p in pools.values()))
    for f in g("other"): P["notes"].append(f"unmodelled constraint (msg {f['src']}): {f.get('v')} [{','.join(f.get('for') or [])}]")
    P["facts"] = [dict(field=f["k"], scope=f.get("sc", ""), value=str(f.get("v", "")), msg=f["src"], sender=f.get("sender")) for f in ch]
    P["ctx"] = dict(fam=fam, kg=kg, price=price, nd=nd, vehicles=V, pools={p["name"]: dict(areas=p["areas"], total=p["total"]) for p in pools.values()}, nd_src=sr("op_start"), no_transfer=sr("no_transfer"))
    return P


def world(recs):
    ch, log, raw = build(recs); P = plan(ch, raw); P["log"] = log; return P



# ------------------------------------------------------------------ messages that propose something (validated by code)
def extras(r, ctx):
    V = []; fam, kg, price, nd = ctx.get("fam"), ctx.get("kg"), ctx.get("price"), ctx.get("nd")
    for f in r.get("f") or []:
        if f.get("k") == "proposal":
            ty = str(f.get("ty") or "").lower(); n = int(num(f.get("n")) or 1); h = num(f.get("h")); kgn = num(f.get("kg")) or (fam * kg * h if fam and kg and h else None)
            v = next((v for v in ctx["vehicles"] if ty and (ty in v["ty"] or v["ty"] in ty)), None)
            if v and kgn and kgn > v["cap"] * n: V.append(f"R-WEIGHT weight limit (msg {v['src']}): {v['name']} carries {v['cap']:g} kg per trip -> {n} trip(s) = {v['cap'] * n:g} kg, but this needs {kgn:,.0f} kg")
            if h and nd and h > nd: V.append(f"R-HORIZON operation length (msg {ctx.get('nd_src')}): {h:g} days of rations requested, operation is {nd} days")
            ft = sum(p["total"] for p in ctx["pools"].values() if "food" in p["areas"])
            if kgn and price and ft and kgn * price > ft: V.append(f"R-FUND restricted food fund: {money(kgn * price)} needed > {money(ft)} food fund")
        if f.get("k") == "transfer":
            a = next((p for n, p in ctx["pools"].items() if same(n, f.get("sc"))), None); b = next((p for n, p in ctx["pools"].items() if same(n, f.get("v"))), None)
            if ctx.get("no_transfer") or (a and b and a["areas"] != b["areas"]): V.append(f"R-TRANSFER money must not move between donor funds (msg {ctx.get('no_transfer')}): transfer {f.get('sc')} -> {f.get('v')} refused")
    return V

