"""main.py - ONE command for the first pack and for every later message:   python main.py messages.txt

First run (no accepted messages yet)  -> FULL RUN : read the whole file (1 model call), plan with code.
Later runs (state exists)             -> UPDATE   : only text not seen before is read (1 model call, limit 5),
                                         every new message passes a gate; the plan is rebuilt by code and validated.
A message that would break a rule / check is REJECTED, the plan stays unchanged and the trace names the rule."""
import sys, os, json, time
import llm_reader as LR
from rules_engine import world, extras
import report

D, OUT = ".state", "output"
STATE = os.path.join(D, "state.json")
FULL_SECS, UPD_SECS, UPD_CALLS = 110, 55, 5          # brief: 120 s / 60 s / 5 calls, we keep a margin


def fresh(): return dict(recs=[], rej=[], seen=[], size=0, runs=[])


def load():
    try: return json.load(open(STATE, encoding="utf-8"))
    except Exception: return None


def save(S):
    os.makedirs(D, exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(S, open(tmp, "w", encoding="utf-8"), indent=1, default=str)
    os.replace(tmp, STATE)


def new_text(raw, seen):
    """the part of `raw` that has not been processed yet (file that grew, a separate file, or a pasted message)"""
    for p in sorted(seen, key=len, reverse=True):
        if raw.strip() == p.strip(): return ""
        if raw.startswith(p): return raw[len(p):]
    return raw


def gate(r, recs):
    """(ok, code, why): would adding message r keep the plan valid? Pure code, zero model calls."""
    P0 = world(recs)
    viol = extras(r, P0["ctx"])
    if viol: return False, viol[0].split()[0], "; ".join(viol)
    P1 = world(recs + [r])
    before = {c["name"] for c in P0["checks"] if c["ok"] is False}
    new = [c for c in P1["checks"] if c["ok"] is False and c["name"] not in before]
    if new: return False, new[0]["code"], "; ".join(f"{c['code']} check '{c['name']}' would fail: {c['detail']} (source msg {c['src']})" for c in new)
    return True, "", ""


def renumber(rs, used):
    """message ids must be unique and numeric; the model may repeat or drop them"""
    nxt = max(used or [0]) + 1
    for r in rs:
        try: i = int(r.get("i"))
        except Exception: i = None
        if i is None or i in used: i = nxt
        r["i"] = i; used.add(i); nxt = max(nxt, i + 1)
    return rs


def run(raw):
    """the single pipeline used by the CLI and by the Streamlit UI. Returns the saved state."""
    LR.env()
    S = load() or fresh()
    full = not S["recs"]
    if full: S = fresh()                                  # a first/failed run always starts clean
    new = new_text(raw, S["seen"])
    label = "FULL RUN" if full else f"UPDATE {sum(1 for r in S['runs'] if r['label'].startswith('UPDATE')) + 1}"
    ev = []
    if not new.strip():
        ev.append("nothing new: these messages were already processed (plan unchanged, 0 model calls)")
        S["runs"].append(dict(label=label, calls=[], events=ev)); emit(S); return S
    used = {r["i"] for r in S["recs"]} | {x["i"] for x in S["rej"]}      # ignored/rejected ids stay taken
    LR.start_run(FULL_SECS if full else UPD_SECS, 99 if full else UPD_CALLS)
    got = LR.read(new, start=max(used or [0]) + 1)
    calls = [dict(c) for c in LR.TRACE]
    if got is None:                                       # model error / unusable output: plan is kept, text stays retryable
        ev.append("R-VALID model gave no usable output (error, timeout or bad JSON): plan unchanged, these messages were NOT marked as processed so you can run again")
        S["runs"].append(dict(label=label, calls=calls, events=ev)); emit(S); return S
    got = renumber(got, used)
    log0 = world(S["recs"])["log"] if S["recs"] else []
    base = []
    for r in got:                                         # every message passes the same gate, in arrival order
        who = f"msg {r['i']} ({r.get('s', '?')})"
        if not r.get("rel", 1) or not r.get("f"):
            why = "nothing about shelter, food, transport, medical, money or volunteers: ignored"
            S["rej"].append(dict(kind="ignored", i=r["i"], s=r.get("s"), code="R-IRRELEVANT", why=why)); ev.append(f"IGNORED {who}: R-IRRELEVANT {why}"); continue
        ok, code, why = (True, "", "") if full else gate(r, S["recs"])   # full run: judged together below
        if ok and full: base.append(r)
        elif ok: S["recs"].append(r); ev.append(f"ACCEPTED {who}: plan rebuilt by code, all checks still pass")
        else:
            S["rej"].append(dict(kind="rejected", i=r["i"], s=r.get("s"), code=code, why=why.removeprefix(code).strip())); ev.append(f"REJECTED {who}: {why} -> plan unchanged")
    if full:                                              # first pack: facts first, then judge proposals against the resulting plan
        ctx = world(base)["ctx"]; keep = []
        for r in base:
            v = extras(r, ctx)
            if v: S["rej"].append(dict(kind="rejected", i=r["i"], s=r.get("s"), code=v[0].split()[0], why="; ".join(v).removeprefix(v[0].split()[0]).strip())); ev.append(f"REJECTED msg {r['i']} ({r.get('s', '?')}): {'; '.join(v)} -> plan unchanged")
            else: keep.append(r); ev.append(f"ACCEPTED msg {r['i']} ({r.get('s', '?')})")
        S["recs"] = keep
    P = world(S["recs"])
    old = {l["why"] for l in log0}
    ev += [("CONFLICT/STALE " if not l["why"].startswith("R-") else "") + l["why"] for l in P["log"] if l["why"] not in old]
    for c in P["checks"]: ev.append(f"DECISION [{'PASS' if c['ok'] else 'WARN' if c['ok'] is None else 'FAIL'}] {c['code']} {c['name']}: {c['detail']} (source msg {c['src']})")
    S["seen"].append(new); S["size"] = sum(len(x) for x in S["seen"])
    S["runs"].append(dict(label=label, calls=calls, events=ev)); emit(S)
    return S


def emit(S):
    """write state + the files the judges upload"""
    save(S); os.makedirs(OUT, exist_ok=True)
    P = world(S["recs"])
    w = lambda n, s: open(os.path.join(OUT, n), "w", encoding="utf-8").write(s)
    w("final_plan.json", json.dumps(P, indent=1, default=str))
    w("execution_trace.json", json.dumps(S["runs"], indent=1, default=str))
    w("trace.txt", report.text_trace(S["runs"]) + "\n")
    w("rejected_messages.json", json.dumps(S["rej"], indent=1, default=str))
    w("plan.html", report.page(S, P))


def main():
    if len(sys.argv) < 2: print("Usage: python main.py <messages.txt>"); return 2
    if not os.path.exists(sys.argv[1]): print(f"Error: file '{sys.argv[1]}' not found."); return 2
    raw = open(sys.argv[1], encoding="utf-8-sig").read()
    S = run(raw)
    print(report.text_plan(world(S["recs"])) if S["recs"] else "\n(no plan yet)")
    print("\n================ TRACE ================" + report.text_trace(S["runs"], only_last=True))
    rej = S["rej"]
    if rej: print("\n================ REJECTED / IGNORED ================\n" + "\n".join(f"  {x['kind'].upper()} msg {x['i']} ({x['s']}) {x['code']}: {x['why']}" for x in rej))
    calls = [c for r in S["runs"] for c in r["calls"]]
    print(f"\nTOTAL TOKENS (ALL RUNS): {report.tok(calls)[2]} across {len(calls)} model call(s). Files in {OUT}/ (plan.html, trace.txt, final_plan.json, rejected_messages.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
