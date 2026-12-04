🛟HackShpere Flood Relief Planner
The model reads. Code decides. An agent system that turns a pile of messy, conflicting flood-relief messages (English + Roman Urdu) into a valid 5-day plan for shelter, food, transport, medical, budget and volunteer shifts, and keeps that plan valid as new messages arrive.

One command for everything:

python -m streamlit run app.py
The same command handles the first pack and every later message. No flags, hints or edits.

✨ Why it is different
Idea	What we did
Fewest tokens	One batched model call reads the whole pack. An update sends only the new message: 1 call (limit is 5).
Model only where language needs it	Reading Roman Urdu and varied wording is the only model job. Arithmetic, conflicts, planning and validation are plain code: 0 tokens, deterministic, auditable.
Never trusts a message blindly	Every new message goes through a gate. If it would break a rule, it is rejected, the plan stays valid, and the trace names the exact rule, the numbers and the source message.
Nothing typed in	No pack facts live in the code. The prompt contains field names only.
Honest trace	Every model call is numbered with model, area tag, input, output and the token counts exactly as the API reported them. Never estimated.
Crash-proof	Bad JSON, timeouts, missing settings or a 403 never crash the plan. The plan is kept and the text stays retryable.
🧠 Architecture


The model is used in one place only: llm_reader.py (reading). Everything else is plain code.

messages.txt ──► llm_reader.py ──► facts (JSON) ──► rules_engine.py ──► plan + checks
                 (1 model call,                      (pure code,           │
                  area = reading)                     0 model calls)       ▼
                                                              main.py gate: accept / reject
                                                                           │
                                         trace.txt · final_plan.json · plan.html · UI
File	Role	Model calls
llm_reader.py	Messy text → compact JSON facts. One batched call, one retry, time and call guards.	reading only
rules_engine.py	Conflict resolution, family count, rations, camp split, fund pools, purchase dates, trips, volunteer roster, doctor hours, validation, rule codes.	0
main.py	State, full run vs update, accept/reject gate, trace, output files.	0
report.py	Terminal text, trace text, plan.html.	0
app.py	Streamlit dashboard: one tab per area, checks, messages, trace.	0
We deliberately did not build many agents. Every part exists for a reason, and none of them is a model call that plain code could do.

📋 What the plan covers
Shelter: camp capacity kept, separate women-and-children section in every camp, families split across camps.
Food: ration kg from the resolved family count, bought only with food money, following donor release dates.
Transport: weight limits kept, closed roads avoided, medicines always in the generator + cold-box vehicle, cheapest valid trips.
Medical: medicine packs from the medical fund only, doctor rounds inside the doctor's hours.
Budget: every fund is its own pool. Money never crosses pools; a shortfall is reported, never covered from another fund.
Shifts: volunteer roster within max hours, minimum people per shift, doctor coverage shown per shift.
🛡 Catching wrong and stale messages
Situation	What happens	Rule code
Two family counts disagree	The rule from the director's message decides (higher count), both messages are named	R-COUNT
Old price vs new price	The older fact is marked STALE, the newer one is used	STALE
Proposal heavier than a vehicle can carry	Rejected, with the kg and the limit	R-WEIGHT
Proposal longer than the operation	Rejected, with the day counts	R-HORIZON
Proposal that needs more than the food fund	Rejected, with both amounts	R-FUND
Request to move money between funds	Rejected	R-TRANSFER
Message unrelated to relief	Ignored and flagged	R-IRRELEVANT
Unusable model output	Plan kept, text stays retryable	R-VALID
Priority rule when supply falls short: cold-chain medicines → food (every family gets the same ration, shortfall on the last days) → transport for food and medicine → bedding kits (women-and-children families first). Money never crosses pools.

Each decision in the trace points to its source message and its rule.

🔄 Updating the plan
Run the first pack: python main.py messages.txt.
Add a new message: append it to the file, or put it in a new file, then run python main.py <file> again.
Only text not seen before is read: 1 model call, 55 s guard.
The gate rebuilds the plan in code and validates it. Accept, or reject with the exact reason.
The trace prints a separate token total for each update and a grand total at the end.
🚀 Setup
pip install -r requirements.txt     # only for the Streamlit UI
copy .env.example .env              # then fill in the three settings
python main.py sample_pack.txt
streamlit run app.py                # optional dashboard
.env settings: LLM_BASE_URL, LLM_MODEL, LLM_API_KEY. Any OpenAI-compatible endpoint works: Groq, Gemini, or a model running on your own laptop. Never commit .env.

Outputs (in output/): trace.txt, final_plan.json, execution_trace.json, rejected_messages.json, plan.html.

🖥 Interface
One tab per area: Shelter, Food, Transport, Medical, Budget, Shifts
Rule checks with PASS / WARN / FAIL badges and source messages
Rejected, ignored and stale messages flagged with the reason
Trace panel: numbered calls, model, area, input, output, tokens, totals
Static copy of everything in output/plan.html
🔧 Troubleshooting
HTTP 403 in the trace means the model server refused the request. The trace shows the server's reply. A User-Agent header is sent, because some gateways block Python's default one. If it still fails, check your key:

curl https://api.groq.com/openai/v1/models -H "Authorization: Bearer YOUR_KEY"
👥 Team
ANM Squad · HackShpere 2026 · GDG On Campus, COMSATS University Attock



https://github.com/Asma-345/Hacksphere
