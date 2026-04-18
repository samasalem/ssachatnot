# CCE Advisor Terminal Chatbot

A terminal-based academic advisor for the CCE department. The project combines a rule-based planning engine with an optional local LLM layer. The engine remains the source of truth for academic decisions such as eligibility, prerequisites, credit limits, elective requirements, roadmap generation, and graduation checks. The LLM is used to classify free-form user requests into intents and to rewrite grounded answers in a more natural style when a local model server is available.

## Current scope

This version supports:

- terminal-based interaction
- student onboarding at startup
- next-semester planning
- full roadmap generation until graduation
- in-session chat history memory
- rule-based eligibility and prerequisite checks
- elective suggestions based on interests and rules
- special summer graduation exception
- local LLM-based intent classification and reply polishing when available

The current project is centered around CCE academic data stored in JSON files, including courses, default term sequencing, rules, department info, FAQ content, and interest-to-elective mappings.

## Project structure

```text
cce_advisor/
├── data/
│   ├── content.json
│   ├── courses.json
│   ├── default_plan.json
│   └── rules.json
├── main.py
├── engine.py
├── llm.py
├── requirements.txt
└── README.md
```

## Core design decisions

### 1) Rule-based academic engine
The academic logic is implemented in `engine.py`. It loads the JSON files, validates course codes, checks prerequisites, evaluates special course rules, calculates earned credit hours, determines academic stage, recommends electives, builds the next-term plan, and simulates a full roadmap until graduation.

### 2) LLM is not the academic decision maker
The LLM layer in `llm.py` is not supposed to invent academic rules. Its role is limited to:

- intent classification for natural-language requests
- answer rewriting and explanation polishing

The engine should remain the source of truth for:

- course eligibility
- prerequisite checks
- GPA load limits
- elective requirements
- special summer graduation exception
- roadmap construction
- graduation readiness

### 3) Terminal-first workflow
The current version is intentionally terminal-based. It does not depend on FastAPI or a web interface yet. The chatbot starts by collecting the student profile and then stays in a loop where the user can ask direct commands or natural-language questions.

### 4) Session memory only
Chat history is stored in memory for the current terminal session only. There is no database in this version.

## Data files

### `data/courses.json`
Contains all courses used by the planner, including:

- mandatory courses
- training courses
- graduation project courses
- elective courses
- credit hours
- prerequisites
- elective group metadata
- optional tags for elective matching

### `data/default_plan.json`
Contains the default term-by-term study plan used mainly for fresh students and also as a reference for normal course ordering.

### `data/rules.json`
Contains the academic rules used by the planner, including:

- academic stages
- elective group requirements
- special course rules
- semester system
- graduation requirements
- regular GPA-based credit hour limits
- summer semester rules
- special summer graduation exception
- roadmap settings

### `data/content.json`
Contains the chatbot-facing academic content, including:

- course coding system description
- department overview
- program vision and mission
- program objectives
- graduate skills
- interest categories mapped to electives
- FAQ-style answers

## Python files

### `main.py`
Responsible for:

- student onboarding
- input loop in the terminal
- command handling
- routing free-form chat to the LLM intent classifier
- managing session state such as last generated plan, last roadmap, and chat history

### `engine.py`
Responsible for:

- loading and indexing JSON data
- student profile operations
- prerequisite checking
- earned credit calculations
- academic stage detection
- eligibility checks
- elective recommendation
- next-term planning
- roadmap generation
- formatting plan and roadmap outputs

### `llm.py`
Responsible for:

- checking whether a local model server is available
- rewriting grounded answers naturally
- classifying free-form user messages into supported intents

## Current data and rule assumptions

The planner currently assumes:

- `completed_courses` means passed courses only
- fresh students start from the default plan and ignore GPA/completed courses in the initial roadmap logic
- Group A requires 2 electives after the student reaches the relevant credit threshold
- Group B requires 4 electives after the student reaches the relevant credit threshold
- graduation requires 160 credit hours and two graduation projects
- regular semester load depends on GPA
- summer normally allows 2 countable courses
- summer can allow 3 countable courses under the special graduation exception when the rule conditions are met

## Local model setup

The recommended local model for this project is:

- `Qwen3.5-2B-UD-Q4_K_XL.gguf`

The intended runtime is a local `llama-server` instance compatible with OpenAI-style chat endpoints.

Example PowerShell command:

```powershell
cd "C:\Users\z0053beh\Downloads"
Remove-Item Env:LLAMA_CHAT_TEMPLATE_KWARGS -ErrorAction SilentlyContinue
$env:LLAMA_CHAT_TEMPLATE_KWARGS='{"enable_thinking":false}'
.\llama_build\llama-server.exe -m .\models\Qwen3.5-2B-UD-Q4_K_XL.gguf -ngl 99 -c 131072 --port 8000 --host 0.0.0.0
```

## Environment variables

Create a `.env` file with values similar to:

```env
LLM_BASE_URL=http://localhost:8000/v1
LLM_MODEL=Qwen3.5-2B-UD-Q4_K_XL
LLM_TEMPERATURE=0.2
LLM_MAX_TOKENS=512
LLM_TIMEOUT=120
```

If the local model server is not available, the rule-based planner still works, but the conversational rewriting layer and free-form intent classification will fall back to simpler behavior.

## Install

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
```

### Windows PowerShell

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Linux / macOS

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

From inside the project folder:

```bash
python main.py
```

## What happens on startup

The program asks for:

- name
- whether the student is fresh
- GPA
- completed courses
- expected graduation year
- whether summer terms should be included in the roadmap
- starting season
- interests

If the user is marked as a fresh student, the profile starts with GPA `0.0`, an empty completed-course list, and a default-plan-oriented study path.

## Commands

```text
help
profile
remaining
eligible
plan
roadmap
electives
details CODE
add CODE1,CODE2
remove CODE1,CODE2
set gpa X
summer on
summer off
season fall
season spring
season summer
interests A,B
history
reset
quit
exit
```

## Natural-language examples

The project is intended to support both direct commands and natural requests such as:

```text
Make me a plan for next semester
Create a roadmap until graduation
Why did you choose these courses?
Can I take CSE422?
Show my profile
What do I still need to graduate?
```

## Typical behavior

### `plan`
The system:

- checks current prerequisites
- applies regular or summer load rules
- ranks eligible candidates
- selects courses for the next term
- attaches reasons for the chosen courses

### `roadmap`
The system:

- starts from the current profile state
- builds one term at a time
- marks selected courses as completed in the simulation
- repeats until graduation requirements are satisfied or planning stalls
- prints a final summary

### `electives`
The system:

- checks current elective eligibility
- filters by elective group rules
- uses interests to prioritize relevant electives

## Dependencies

Current `requirements.txt` includes:

- `requests`
- `python-dotenv`
- `llama-cpp-python`

The first two are actively used by the current terminal chatbot and local configuration flow. The current LLM integration is designed around a local HTTP model server. The `llama-cpp-python` dependency may be kept for future direct in-process inference experiments, but the intended workflow here is the local `llama-server` setup.

## Current limitations

- chat history is only in memory
- no database or persistent profiles
- no web UI yet
- no authentication or multi-user support
- general free-form academic QA is limited by the built-in content and the quality of the local model
- roadmap generation is heuristic and practical, not globally optimal
- some long responses may need careful handling to avoid unnecessary LLM rewriting or truncation
- the README should stay aligned with any future fixes in `llm.py`, especially around the local server endpoint and free-form intent routing

## Recommended next improvements

Suggested next steps:

1. strengthen free-form intent handling and follow-up explanation quality
2. keep full plan and roadmap objects in session state for better later explanations
3. avoid rewriting long structured outputs like full roadmaps unless necessary
4. improve explanation generation from structured reason facts
5. add better handling for out-of-scope questions that are not grounded in the current CCE data
6. optionally add profile persistence and saved sessions later
7. add a web UI or API layer after the terminal version is stable

## Summary

This project is a compact academic advisor for the CCE department that combines:

- structured CCE data in JSON files
- a deterministic planning engine in Python
- a local LLM layer for better interaction
- a terminal interface for simple testing and iteration

The main strength of the current design is that academic correctness is handled by the rule engine, while the LLM is reserved for language understanding and explanation.
