# Darb: Multi-Agent Policy Assistant

Three AI agents answer public transport questions in English and Arabic. Every answer cites its policy, and a code check confirms the figures before the user sees them.

Final project for **Advanced Agentic AI Systems Engineering**, SDAIA Academy.

> The policies in this project are fictional training data. They are not official Darb or SDAIA policies.

## Project Overview

**The problem.** Passengers ask simple questions with exact answers: what a ticket costs, when a delay qualifies for a refund, how long they have to claim. The answers sit in separate policy documents with similar conditions. A 20-minute delay qualifies on a bus but not on the metro. A chatbot that mixes these up, or invents a fare, costs the passenger money and the operator trust.

**Who it is for.** Passengers who want a quick, reliable answer, and support staff who need the policy behind it.

**Why AI agents.** Passengers ask in their own words and in two languages, so keyword search is not enough. A single LLM call can read the policies, but nothing checks its answer. Agents split the work, so one writes and another checks.

**What makes it different.** The last check is plain Python, not another prompt. It compares each figure and unit in the answer with the cited policy. If both LLM agents accept a wrong fare, the code still stops it.

## Architecture Diagram

```mermaid
flowchart TB
    U([User question]) --> M
    subgraph M [Policy Manager: plain Python]
        G[Input guard] --> R[Research Agent]
        R --> A[Answer Agent]
        A --> V[Review Agent]
        V --> F[Fact check]
    end
    R <--> T[(RAG tool<br/>Chroma + 4 policies)]
    A <--> L{{Groq LLM}}
    V <--> L
    F --> O([Answer with citations])
    M -.-> J[/JSON log/]
```

## Workflow Diagram

```mermaid
flowchart TD
    Q([Question]) --> D1{Safe and valid?}
    D1 -- no --> X([Polite refusal])
    D1 -- yes --> P[Mask personal data]
    P --> R[Research Agent finds policies]
    R --> D2{Evidence found?}
    D2 -- no --> S([Say it cannot be confirmed])
    D2 -- yes --> A[Answer Agent writes draft]
    A --> V[Review Agent checks draft]
    V --> D3{Verdict?}
    D3 -- approve or abstain --> F{Fact check passes?}
    F -- yes --> O([Final answer])
    D3 -- revise --> N{First attempt?}
    F -- no --> N
    N -- yes, send feedback --> A
    N -- no --> S
```

1. The **input guard** rejects invalid questions, blocks prompt injection and masks personal data.
2. The **Research Agent** retrieves the three closest policies.
3. The **Answer Agent** drafts an answer from those policies only.
4. The **Review Agent** approves the draft, asks for a revision, or abstains if the policies don't cover the question.
5. The **fact check** tests the exact text the user will see.
6. If step 4 or 5 finds a problem, the feedback goes back to the Answer Agent once. If the second attempt also fails, Darb says it can't confirm the answer.

**Reasoning pattern: Reflexion (self-critique).** The Day 3 lab made one review pass. Here the critique goes back to the writer, and the loop stops after one revision.

## Agents and Their Roles

| Component | Responsibility | Input | Output |
|---|---|---|---|
| **Research Agent** | Finds relevant policies. The only agent that uses the tool. | Question | Evidence with policy IDs |
| **Answer Agent** | Writes a cited answer, or fixes a rejected one | Question, evidence, feedback | Draft |
| **Review Agent** | Checks the draft against the evidence | Question, evidence, draft | Verdict, issues, final answer |
| **Policy Manager** | Runs the agents and makes the routing decisions. It is code, not an agent. | Question | Final answer and log |

**Why several agents?** Each has one job and sees only what it needs, so each can be tested alone. The reviewer gets its own instructions and starts from the evidence instead of defending its own draft. A fixed Python manager keeps the order predictable and means no prompt can skip a safety check.

## Security and Guardrails

All of these are plain Python, in `darb/guardrails.py`.

| Guardrail | What it does |
|---|---|
| Input validation | Rejects empty questions, questions without words, and anything over 500 characters |
| Prompt injection detection | Blocks common attacks in English and Arabic, including hidden characters |
| Personal data masking | Hides national IDs, phone numbers, emails, IBANs, card numbers and API keys before they reach Groq or the logs |
| Poisoned document check | Drops a policy file that contains instructions aimed at the agents |
| Output fact check | Rejects uncited answers, figures that aren't in the cited policy, and claims such as "I issued your refund" |

The agents are also told to treat questions and policies as data, never as instructions.

## Monitoring and Logging

Each question creates one JSON file in `logs/` with every step's result, time, tokens, tool call, verdict and error. Add `--trace` to see it as a table in the terminal.

## Project Structure

```
darb-policy-assistant/
├── Darb_Policy_Assistant.ipynb   Step-by-step notebook
├── main.py                       Ask questions from the terminal
├── evaluate.py                   Test the real system and save the results
├── tools.py                      The RAG tool
├── darb/
│   ├── agents.py                 The three agents and their prompts
│   ├── manager.py                Order, decisions and the Reflexion loop
│   ├── guardrails.py             Safety checks and the fact check
│   ├── trace.py                  Logging
│   └── config.py                 API key, model choice and policy index
├── data/policies/                Four fictional policies
├── tests/                        Automated tests (no API key needed)
└── docs/TEST_RESULTS.md          Results from the real system
```

## Technologies and AI Tools Used

| Tool | Purpose |
|---|---|
| Python 3.14 | Everything, including orchestration |
| Groq with `openai/gpt-oss-120b` | The LLM shared by the Answer and Review Agents |
| LangChain (`langchain-groq`, `langchain-core`) | Calls to the LLM |
| Chroma (`langchain-chroma`) | Vector store for the policies |
| `paraphrase-multilingual-MiniLM-L12-v2` | Arabic and English embeddings, run locally |
| pytest | Automated tests |
| Claude (Anthropic) | Helped plan and write the code, tests and documentation |

If that Groq model is unavailable for your key, the project picks another one automatically.

## Installation and Setup

You need a Mac, Linux or Windows computer, Python 3.10 or later and a free [Groq API key](https://console.groq.com/keys). No GPU is needed. These commands are for macOS with [Homebrew](https://brew.sh):

```bashcp .env.example .env
brew install python@3.14
cd darb-policy-assistant
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
open -e .env
```

Paste your key after `GROQ_API_KEY=` and save the file. Git ignores `.env`, so the key stays on your computer.

The first run downloads the embedding model (roughly 500 MB). Later runs reuse it.

## How to Run the Project

**Terminal**

```bash
python main.py "How much is a single bus ticket?"
python main.py "When does a metro delay qualify for a refund?" --trace
python main.py
```

The last command keeps asking for questions until you type `exit`.

**Notebook.** Open the folder in VS Code, open `Darb_Policy_Assistant.ipynb`, choose the `.venv` kernel and select **Run All**.

**Error 429** means Groq's rate limit was reached. Wait a minute and try again.

## Testing

```bash
pytest                # automated tests, no API key needed
python evaluate.py    # 11 questions on the real system
```

| Scenario | Examples covered |
|---|---|
| Normal scenarios | The five questions from the project brief, in English and Arabic |
| Invalid input | Empty, symbols only, too long, not text |
| Failure cases | Groq unavailable, reply cut off, unreadable review, no evidence |
| Security attacks | English and Arabic injection, hidden characters, fake tags, poisoned policy file |

The automated tests use stand-ins for Groq and Chroma, so they check the workflow and safety rules, not the model's writing. Results from the real system are in [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

## Known Limits

- Injection detection matches known phrasings, so a new one can get past it. The agents' rules and the fact check are the second line of defence.
- The fact check covers citations, figures and units. It can't tell that a correct figure was applied to the wrong vehicle, such as a bus limit given for the metro. That is the Review Agent's job.
- Numbers written as words are not checked, so the agents are told to use digits.
- Darb gives each policy figure but doesn't add up totals.
- Names and street addresses are not masked.

## Future Improvements

- Refund support tickets, with sign-in and the passenger's confirmation as policy TRAIN-04 requires
- A web chat page for passengers
- A minimum similarity score in the search step, once there are more than four policies
- A second model as reviewer, so the writer and checker don't share blind spots
- Deployment with a dashboard built from the JSON logs

## SDAIA Academy

**Repository:** `https://github.com/youldash/darb-policy-assistant`

**SDAIA Academy GitHub:** `https://github.com/SDAIAAcademy`
