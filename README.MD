# HackShpere - Flood Relief Planner

**One command for the first pack and for every later message:** `python main.py messages.txt`

- First run: reads the whole file (1 model call) and builds the 5-day plan.
- Later runs (any new file, pasted message, or the same file with messages appended): only text not seen before is read (1 model call, limit 5, 55 s). Each new message passes a gate; a message that would break a rule is rejected, the plan stays valid, and the trace names the rule.
- UI: `streamlit run app.py` (same `run()` pipeline as the CLI). Static copy: `output/plan.html`.

## Setup
```
pip install -r requirements.txt        # only needed for the Streamlit UI
cp .env.example .env                   # then fill LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
```
Any OpenAI-compatible endpoint works (Groq, Gemini, Ollama on a laptop). Never commit `.env`.

Outputs (git-ignored, written in `output/`): `final_plan.json`, `trace.txt`, `execution_trace.json`, `rejected_messages.json`, `plan.html`. State lives in `.state/` (delete it to start a fresh judged run, or use the UI reset button).

## Architecture: the model reads, code decides
| File | Role | Model calls |
|---|---|---|
| `llm_reader.py` | Messy English/Roman Urdu text -> compact JSON facts. One batched call, one retry, time and call guards. Tokens copied from the API response. | tag `reading` only |
| `rules_engine.py` | Conflict resolution, family count, rations, camp split, fund pools, purchases vs release dates, trips, volunteer roster, doctor hours, validation, rule codes. | 0 |
| `main.py` | State, full run vs update, accept/reject gate, trace, output files. | 0 |
| `report.py` | Terminal text, trace text, `plan.html`. | 0 |
| `app.py` | Streamlit dashboard: one tab per area, checks, messages, trace. | 0 |

No pack facts are typed in code; the prompt holds only field names.

## Why these choices
- **Model only for language.** Reading Roman Urdu / varied wording is the one thing code cannot do; arithmetic, conflicts, planning and validation are deterministic code (0 tokens, auditable).
- **One batched call per pack, one call per update.** Compact schema, JSON-only output, temperature 0. Only the `reading` area ever calls a model, so an update never exceeds the 5-call limit.
- **Failure handling.** A model error or bad JSON gives one retry (none on 401/403/404), then the plan is kept unchanged and the text is not marked processed, so it can be retried. Missing settings never crash the run.

## Rule codes (printed in trace and UI)
R-COUNT, R-CAMP-CAP, R-WC-SECTION, R-FOOD-FUND, R-WEIGHT, R-ROAD, R-COLD, R-MED-FUND, R-VOLUNTEER, R-COVER, R-FUND (restricted pools), R-TRANSFER, R-HORIZON, R-IRRELEVANT, R-VALID (unusable model output / unknown field). Stale and conflicting facts are logged as STALE / CONFLICT with both message numbers and the rule that decided.

## Update gate
A new message becomes facts; code rebuilds a candidate plan and validates it. A violating proposal (weight, horizon, restricted funds, fund transfer) or a newly failing check => message rejected, plan unchanged, the trace gives the rule code, the numbers and the source message.

## Priority when supply is short
Medicine cold chain > food (same ration for all, shortfall on the last days) > transport for food/medicine > bedding (women-and-children families first). Money never crosses pools.

## Troubleshooting
`HTTP 403` in the trace: the trace now shows the server's reply. A User-Agent header is sent (Groq's gateway blocks urllib's default one). If it still fails, test the key: `curl https://api.groq.com/openai/v1/models -H "Authorization: Bearer $LLM_API_KEY"`.
