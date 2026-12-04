"""llm_reader.py - the ONLY place a model is used: messy text (English / Roman Urdu) -> compact JSON facts.
No arithmetic, no decisions. Works with ANY OpenAI-compatible endpoint (Gemini, Groq, Ollama on a laptop, ...),
so no SDK is needed and a local model can earn the small-model bonus. Token counts are copied from the API response, never estimated."""
import os, re, json, time
from urllib import request as rq
from urllib.error import HTTPError

TRACE = []                       # every model call of the current run, in order
LIMIT = dict(t0=time.time(), secs=120, calls=99)
FATAL = {"hit": False}           # set on 401/403/404: retrying the same request cannot help

PROMPT = """Extract relief-operation facts from messages (English/Roman Urdu). Output JSON only:
{"m":[{"i":int,"s":"sender","d":"DD Mon"|null,"rel":0|1,"f":[fact,...]}]}
rel=0 if the message says nothing about shelter, food, transport, medical, money or volunteers.
fact={"k":KEY,"v":value,"sc":scope,"u":unit,"t":when,"for":[areas],"ty":type,"n":count,"cap":kg,"cost":Rs,"gen":1,"h":days,"kg":kg}; omit unused fields.
Numbers as numbers, times 24h "HH:MM", dates "DD Mon". Use the message's own date; null if none.
KEYS: camp_cap(sc=camp,v=people) wc_share(v=fraction like 0.70) families(sc=who counted,v) ppl_per_family
op_start op_end op_days kg_per_family_day fund(sc=donor/pool,v=Rs,t=release date,for=[food|medical|shelter|transport])
price_ration_kg price_bedding_family price_medicine_person vehicle(sc=name,ty=type word,n=count,cap=kg,cost=Rs/trip,gen=1 if generator)
access(sc=camp,v=[vehicle types that can reach it],[]=unreachable) doctor_until volunteers max_hours_day shift_hours open close min_per_shift
trips_per_day(sc=vehicle type or empty,v=max trips per vehicle per day) conflict_rule(sc=key,v=higher|lower|latest) no_transfer(v=1) proposal(ty=vehicle type,n=trips,h=days of rations,kg=if stated)
transfer(sc=from fund,v=to fund) other(v=short text,for=[area]) for any constraint not listed. Facts only, no commentary."""

# model sometimes names a key differently: map to the engine's key (wording only, no pack facts)
ALIAS = {"family_count": "families", "family": "families", "families_count": "families", "people_per_family": "ppl_per_family"}


def start_run(secs, max_calls):
    """full run: 120 s; update: 60 s and <=5 calls (brief limits) - the caller passes a safety margin"""
    TRACE.clear(); FATAL["hit"] = False
    LIMIT.update(t0=time.time(), secs=secs, calls=max_calls)


def left(): return LIMIT["secs"] - (time.time() - LIMIT["t0"])


def env(path=".env"):
    """load KEY=VALUE lines from .env without overriding variables already set in the shell"""
    if os.path.exists(path):
        for l in open(path, encoding="utf-8-sig"):
            l = l.strip()
            if "=" in l and not l.startswith("#"):
                k, v = l.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def llm(area, system, user):
    """One OpenAI-compatible chat call. Returns text or None. Always traced with the API's own token counts. Never raises."""
    if len(TRACE) >= LIMIT["calls"] or left() < 4: return None
    model = os.environ.get("LLM_MODEL", "?")
    out = err = None; u = {}; t0 = time.time()
    try:
        body = {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        body.update(json.loads(os.environ.get("LLM_EXTRA") or "{}"))
        # a User-Agent is required: some gateways (Cloudflare in front of Groq) answer 403 to urllib's default one
        req = rq.Request(os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                         {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "hackshpere-relief-planner/1.0",
                          "Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "none")})
        r = json.load(rq.urlopen(req, timeout=max(3, min(int(os.environ.get("LLM_TIMEOUT", "40")), left() - 3))))
        out = r["choices"][0]["message"]["content"]; u = r.get("usage") or {}; model = r.get("model", model)
    except HTTPError as e:
        try: body_txt = e.read().decode("utf-8", "replace")[:160]
        except Exception: body_txt = ""
        err = f"HTTP {e.code} {e.reason} {body_txt}".strip()
        if e.code in (401, 403, 404): FATAL["hit"] = True
    except KeyError as e:
        err = f"missing setting or field {e}"; FATAL["hit"] = True
    except Exception as e:
        err = repr(e)[:200]
    TRACE.append(dict(n=len(TRACE) + 1, model=model, area=area, input=system + "\n---\n" + user,
                      output=out if out is not None else "ERROR " + str(err),
                      tin=u.get("prompt_tokens"), tout=u.get("completion_tokens"), tot=u.get("total_tokens"), secs=round(time.time() - t0, 1)))
    return out


def jparse(s):
    return json.loads(re.sub(r"^```(?:json)?|```$", "", (s or "").strip(), flags=re.M).strip())


def read(text, start):
    """language -> facts. ONE batched call (+1 retry only if output is unusable and time remains). Never raises.
    Returns a list of message records, or None when the model gave nothing usable (caller keeps the old plan)."""
    user = f"Number messages from {start}.\n{text}"
    for a in range(2):
        n = len(TRACE)
        out = llm("reading", PROMPT, user if a == 0 else user + "\nReturn ONLY valid JSON in the schema.")
        if len(TRACE) == n: return None                      # no call made (time or call cap reached)
        try:
            obj = jparse(out)
            m = obj.get("m") or obj.get("messages") if isinstance(obj, dict) else obj
            assert isinstance(m, list) and m, "no message list"
            m = [r for r in m if isinstance(r, dict)]
            assert m, "no message objects"
            for k, item in enumerate(m):
                if not isinstance(item.get("f"), list): item["f"] = []
                for f in item["f"]:
                    if isinstance(f, dict) and f.get("k") in ALIAS: f["k"] = ALIAS[f["k"]]
            return m
        except Exception as e:
            TRACE[-1]["output"] += f"\n[R-VALID unusable model output: {repr(e)[:80]}]"
            if FATAL["hit"] or left() < 8: break
    return None
