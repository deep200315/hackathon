# Chief

**Done. And checked.** Chief is a shift-bus assistant for the WorkElate "Will Mira catch her bus?" challenge. A rider asks
which gate to use; Chief names a gate only when the approved transport sheet and a confirmed boarding marshal agree, says
"ask the transport desk" otherwise, and checks every reply against the rules engine before it is shown. A model may phrase an
answer. It can never change the gate.

This repo holds our entries for **both** WorkElate challenges: **Mira** ("Will Mira catch her bus?", in `engine/`) and
**Renewal** ("Are the 12 buses booked?", in `renewal/`). Each has a rules engine for the scored answers, an AI agent
(Chief) on top, and a page in one web console for the demo.

## For the judges: run it in one minute

You need only **Python 3.9 or later**. No installs, no internet, no API key. Each command works from any folder and takes
the folder that holds `questions.jsonl` and the data tables (the same files as in the kit's `data/<size>/<track>`).
It never reads `checks.jsonl`.

```sh
python3 engine/solve.py  <folder-with-questions.jsonl> -o mira-answers.jsonl      # Mira
python3 renewal/solve.py <folder-with-questions.jsonl> -o renewal-answers.jsonl   # Renewal
```

Then grade with the organisers' checker, from the kit folder:

```sh
cd kit/Mira    && python3 check.py shuttle 1000 <path>/mira-answers.jsonl
cd kit/Renewal && python3 check.py renewal 1000 <path>/renewal-answers.jsonl
```

| Challenge | 1,000 people | 10,000 people | AI calls for the scored answers |
|---|---|---|---|
| Mira | 20/20 in 0.14 s | 20/20 in 1.7 s | 0 ($0) |
| Renewal | 20/20 in 0.04 s | 20/20 in 0.37 s | 0 ($0) |

Useful options (both engines take the same ones):

| Option | What it does |
|---|---|
| `--stats` | prints load, answer and total seconds and peak memory |
| `--explain <question-id>` | explains one answer in plain English: the records used and one rejected |
| `--update <file> --table <name> --replay <question-id>` | applies changed or duplicate records, then re-answers one question and says what changed |
| `--baseline` | the simple full-scan version we measured against (same answers, slower) |

Ready-made update files are in `engine/demo/updates/` and `renewal/demo/updates/`. The filled-in submission notes are
[engine/docs/SUBMISSION.md](engine/docs/SUBMISSION.md) (Mira) and [renewal/docs/SUBMISSION.md](renewal/docs/SUBMISSION.md)
(Renewal). Tests: `python3 -m unittest discover -s tests`, run inside `engine/` or `renewal/`.

Chief's memory builds on published ideas: CoALA (episodic, semantic and procedural memory for language agents),
bitemporal databases (valid time vs the time a fact was learned), Graphiti/Zep (facts invalidated by newer facts
rather than deleted), MemGPT (paging memory into a fixed context budget) and Certificate Transparency (an
append-only, hash-chained log).

## Repo map

```
engine/     Python stdlib-only engine and agent: mira/ (rules, memory, verifier, tools), solve.py, chief.py,
            evals/ (36 hand-written cases), tests/, demo/story.txt, outputs/
practice/   the four practice tracks (people, memory, context, rush); not part of the web app
kit/        the organisers' files and data: read only. Data lives in kit/Mira/data/{1000,10000}/shuttle
backend/    FastAPI wrapper over the engine (no rules of its own)
frontend/   Next.js 16 console: Console, Mira vs Robin, Evals
renewal/    Python stdlib-only Renewal engine and agent: renew/ (rules, claims, forensics, firewall, memory), solve.py,
            chief.py, evals/ (32 hand-written cases), tests/, demo/leena.txt, outputs/
docs/       APP-SPEC.md (what the web app does), design-guide.md (visual language), the talk scripts
```

`kit/` is the organisers' material. Do not edit it; its data is large and git-ignored, so put the data folders in place
(`kit/Mira/data/{1000,10000}/shuttle`, `kit/Renewal/data/{1000,10000}/renewal`) before running anything.

## Run the engine (Python 3.9+, standard library only)

```sh
cd engine
python3 -m unittest discover -s tests                                   # engine tests
python3 solve.py ../kit/Mira/data/1000/shuttle -o /tmp/pilot.jsonl      # answer every question
python3 solve.py ../kit/Mira/data/1000/shuttle --explain xea9e1cec7cb9  # explain one answer
python3 evals/run_evals.py --offline                                    # 36 eval cases, no network
python3 chief.py --script demo/story.txt --offline --trace              # the Mira and Robin story
python3 chief.py ../kit/Mira/data/1000/shuttle "Which gate for my shift bus?" \
    --login mira.sen@tamarind.example --at 2026-12-14T08:53+05:30 --offline --trace
```

## Practice tracks and the organisers' checkers

```sh
cd practice && python3 -m unittest discover -s tests                    # practice tests
cd practice && python3 run.py <people|memory|context|rush> <data_dir> -o out.jsonl

cd kit/Mira && python3 check.py shuttle 1000 ../../engine/outputs/pilot.jsonl
cd kit/Mira && python3 check.py shuttle 10000 ../../engine/outputs/rollout.jsonl
cd kit/Renewal && python3 check.py renewal 1000 ../../renewal/outputs/pilot.jsonl
cd kit/Renewal && python3 check.py renewal 10000 ../../renewal/outputs/rollout.jsonl
```

## Run the Renewal engine and agent

```sh
cd renewal
python3 -m unittest discover -s tests                                         # engine + agent tests
python3 solve.py ../kit/Renewal/data/1000/renewal -o /tmp/pilot.jsonl          # answer every question
python3 solve.py ../kit/Renewal/data/1000/renewal --explain x29e267e6f08b      # Leena at 4:12 pm, explained
python3 evals/run_evals.py --offline                                           # 32 eval cases, no network
python3 chief.py --script demo/leena.txt --offline                             # the 4:12 to 5:01 live test
```

## Web console

Two processes: the backend on port 8000 and the frontend on port 3000.

```sh
# backend (Python 3.11+)
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
.venv/bin/python -m pytest                      # backend tests

# frontend (Node 20+), in a second terminal
cd frontend
npm install
npm run dev                                     # or: npm run build && npm run start
npm run lint
```

Open http://localhost:3000. Pick a company size, a rider and a minute (08:40 to 09:05 on 2026-12-14, India time), then ask.
The time strip shows, minute by minute, whether the gate is confirmed (teal), still unconfirmed (grey) or in dispute (amber
outline). "Mira vs Robin" asks both riders the same question at 09:00 in the 10,000-person data. "Evals" runs the 36 offline cases.
"Renewal" is Leena's desk: pick a case, a viewer and a minute (15:00 to 17:30) to see the Buses and Price lanes, and
ask Chief in the chat (drafts are simulated; nothing is ever sent).

The backend answers from the engine with no model by default. Rider questions that the rules do not cover need a Gemini key.

### Environment variables

| Variable | Where | Default | Meaning |
|---|---|---|---|
| `ENGINE_DIR` | backend | `<repo>/engine` | folder holding `mira/`, `evals/`, `solve.py` |
| `MIRA_DATA` | backend, engine | `<repo>/kit/Mira/data` | folder holding `{1000,10000}/shuttle` |
| `GEMINI_API_KEY` | backend, engine | unset | optional; without it Chief runs offline (rules only). Never logged or returned |
| `GEMINI_MODEL` | backend, engine | `gemini-2.5-flash-lite` | model name |
| `CORS_ORIGINS` | backend | `http://localhost:3000` | comma-separated browser origins |
| `CHIEF_LOG_TURNS` | backend | `false` | set `true` to keep a log of chat turns (see below) |
| `CHIEF_LOG_DIR` | backend | `<repo>/backend/logs` | folder for `turns.jsonl` |
| `RENEWAL_DIR` | backend | `<repo>/renewal` | folder holding `renew/` |
| `RENEWAL_DATA` | backend | `<repo>/kit/Renewal/data` | folder holding `{1000,10000}/renewal` |
| `NEXT_PUBLIC_API_URL` | frontend | `http://localhost:8000` | where the console finds the backend |

Backend variables can also go in `backend/.env` (see `backend/.env.example`).

### Turn log

With `CHIEF_LOG_TURNS=true` the backend appends one JSON line per turn (question, reply, decision, trajectory, usage) to
`turns.jsonl`, and the chat panel shows an "Export session" button that downloads that session's turns. It is off by
default, the folder is git-ignored, and every line is scrubbed when a note is forgotten: lines that quote the note are
removed from the file.

### API

`GET /health`, `GET /api/riders`, `POST /api/ask`, `POST /api/forget`, `POST /api/session/reset`, `GET /api/timeline`,
`GET /api/explain/{question_id}`, `GET /api/evals`, `GET /api/turns`. Interactive docs at http://localhost:8000/docs. Times are `HH:MM`
(2026-12-14, India time) or full ISO with an offset.

**The login is trusted input in this demo.** The console lets you pick the rider, and the backend believes the login it is
given. A real deployment must take the login from the caller's authentication instead.

### Docker (backend only)

```sh
docker build -f backend/Dockerfile -t chief-backend .
docker run -p 8080:8080 -v "$PWD/kit/Mira/data:/data:ro" chief-backend
```
