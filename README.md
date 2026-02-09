# AI Customer Support Agent

An intelligent customer support chatbot built with FastAPI, LangGraph, and Streamlit.  
It handles common e-commerce support queries like order status, cancellations, delivery ETA, refunds, and escalation to human support.

## Live Demo

[Open Live App](https://nitish75577-ai-customer-support-agent.hf.space)

## Features

- Intent-based support flow using LangGraph
- Hinglish + English response style detection
- Order ID follow-up flow for actions that need verification
- Refund policy retrieval from PDF or fallback text
- Human support ticket creation
- SQLite persistence for orders, tickets, and chat logs
- Optional LLM fallback for unknown queries using Groq

## Tech Stack

- Backend: FastAPI, LangGraph
- Frontend: Streamlit
- Database: SQLite
- LLM (optional): Groq API

## Project Structure

```text
backend/
  main.py
  chat_router.py
  langgraph_agent.py
  database/
frontend/
  streamlit_app.py
data/
  refund_policy.pdf
requirements.txt
```

## Local Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in project root:

```env
GROQ_API_KEY=your_groq_api_key
MODEL_NAME=llama-3.1-70b-versatile
```

`GROQ_API_KEY` is optional. Without it, known intents still work and unknown-intent replies use fallback behavior.

## Run the App

1. Start backend:

```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

2. Start frontend (new terminal):

```bash
streamlit run frontend/streamlit_app.py
```

3. Open:

- Frontend: `http://localhost:8501`
- Backend health: `http://localhost:8000/`

## API Endpoint

`POST /chat`

Request body:

```json
{
  "message": "Cancel my order",
  "order_id": null,
  "pending_intent": null
}
```

Response includes:

- `intent`
- `response`
- `needs_order_id`
- `pending_intent`
- `language`

## Seeded Demo Order IDs

Use these sample IDs locally:

`12345`, `67890`, `11111`, `22222`, `33333`, `44444`, `55555`, `66666`, `77777`, `88888`
