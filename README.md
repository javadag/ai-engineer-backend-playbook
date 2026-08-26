# 🏥 AI Clinic Receptionist — AI Engineering Backend Playground

A production-style backend project exploring modern **AI Engineering** and **LLM system design**. 

This project implements an intelligent clinic receptionist agent capable of booking appointments, checking doctor availability, looking up patient records, and answering clinic policy questions via Retrieval-Augmented Generation (RAG).

---

## 🎯 What I'm Learning & Practicing Here

- **Agentic Workflows**: Multi-step tool calling and conversation state management using **LangGraph**.
- **Retrieval-Augmented Generation (RAG)**: Ingesting clinic documents/policies and performing semantic search with embeddings & **pgvector**.
- **Robust Backend APIs**: Designing clean REST endpoints, dependency injection, and schema validation with **FastAPI** & **SQLModel**.
- **Asynchronous Task Queues**: Offloading notifications and heavy background jobs using **Celery** and **Redis**.
- **LLM Observability & Tracing**: Monitoring agent reasoning steps, latency, and token usage with **Langfuse**.
- **LLM Evals & Testing**: Evaluating agent responses and test coverage using **DeepEval** and **Pytest**.

---

## 🛠️ Tech Stack

- **Framework**: [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/)
- **AI / LLM Framework**: [LangGraph](https://langchain-ai.github.io/langgraph/) & [LangChain](https://www.langchain.com/)
- **Database & ORM**: [PostgreSQL](https://www.postgresql.org/) (with [pgvector](https://github.com/pgvector/pgvector)) / SQLite + [SQLModel](https://sqlmodel.tiangolo.com/)
- **Background Worker / Broker**: [Celery](https://docs.celeryq.dev/) + [Redis](https://redis.io/)
- **Package & Environment Manager**: [uv](https://docs.astral.sh/uv/)
- **Observability**: [Langfuse](https://langfuse.com/)
- **Testing & Evals**: [Pytest](https://docs.pytest.org/) + [DeepEval](https://confident-ai.com/)

---

## 📁 Project Structure

```text
fastapi-app/
├── app/
│   ├── agent/         # LangGraph workflow, system prompt & agent tools
│   ├── api/           # FastAPI v1 route handlers (chat, appointments, doctors, etc.)
│   ├── core/          # Config, database setup, and Langfuse observability
│   ├── models/        # SQLModel database models (Doctor, Patient, Appointment, etc.)
│   ├── schemas/       # Pydantic request/response schemas
│   ├── services/      # Embedding service, knowledge retrieval, and business logic
│   └── workers/       # Celery application and background worker tasks
├── data/              # Documents for knowledge base ingestion
├── scripts/           # DB seed scripts & document ingestion pipeline
├── tests/             # Unit tests and DeepEval LLM evaluation test suites
├── docker-compose.yml # PostgreSQL (with pgvector) & Redis services
├── Makefile           # Convenient shortcuts for dev, test, and ingestion
└── pyproject.toml     # Project metadata and dependencies
```

---

## 🚀 Quick Start

### 1. Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) package manager
- [Docker](https://www.docker.com/) & Docker Compose

### 2. Environment Setup

Copy `.env.example` to `.env` and configure your API keys:

```bash
cp .env.example .env
```

Add your OpenRouter/OpenAI API key:
```env
OPENROUTER_API_KEY=your_api_key_here
```

### 3. Start the Full Stack

You can launch the database, Redis, seed data, ingest knowledge docs, and start both the Celery worker and FastAPI server in a single command:

```bash
make up
```

Once running:
- **Interactive Swagger Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check**: [http://localhost:8000/](http://localhost:8000/)

---

## 💻 Handy Commands

| Command | Description |
|---|---|
| `make up` | Start infrastructure, seed DB, ingest docs, and launch worker + API |
| `make dev` | Start FastAPI server with hot reload |
| `make services` | Start Postgres & Redis Docker containers |
| `make worker` | Start the Celery worker |
| `make seed` | Seed database with sample clinic data |
| `make ingest` | Ingest clinic documents into the vector store |
| `make tests` | Run fast unit tests (no LLM costs) |
| `make test-all` | Run complete test suite including live LLM evaluations |
| `make typecheck` | Run static type checks with Pyright |
| `make teardown` | Stop and remove Docker containers |
