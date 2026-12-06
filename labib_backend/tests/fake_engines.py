"""Faux moteurs pour tester LABIB sans LLM : imite l'API Ollama et une API compatible OpenAI."""
import asyncio
import json

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI()


@app.get("/api/tags")
def tags():
    return {"models": [{"name": "llama3.1:8b"}]}


@app.post("/api/chat")
async def ollama_chat(req: Request):
    body = await req.json()
    prompt = body["messages"][0]["content"]
    answer = "```python\ndef f(): return 1\n```" if "def " in prompt else "Here is a short, correct answer to your request. It is complete and clear."
    if "FAILME" in prompt:
        answer = ""
    if body.get("stream"):
        return StreamingResponse(_ollama_chunks(answer), media_type="application/x-ndjson")
    return {"message": {"content": answer}, "eval_count": 42}


async def _ollama_chunks(answer: str):
    if answer:
        yield json.dumps({"message": {"content": answer}}) + "\n"
    yield json.dumps({"done": True, "eval_count": 42, "eval_duration": 420_000_000}) + "\n"


@app.get("/v1/models")
def models():
    return {"data": [{"id": "fake"}]}


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    answer = (f"[{body['model']} / effort={body.get('reasoning_effort')}] "
              "A detailed answer. Step one. Step two. Step three. ```code``` return x;")
    if body.get("stream"):
        return StreamingResponse(_openai_chunks(answer), media_type="text/event-stream")
    return {"choices": [{"message": {"content": answer}}], "usage": {"completion_tokens": 120}}


async def _openai_chunks(answer: str):
    midpoint = len(answer) // 2
    for part in (answer[:midpoint], answer[midpoint:]):
        yield "data: " + json.dumps({"choices": [{"delta": {"content": part}}]}) + "\n\n"
        await asyncio.sleep(0.01)
    yield 'data: {"choices":[],"usage":{"completion_tokens":120}}\n\n'
    yield "data: [DONE]\n\n"
