"""Faux moteurs pour tester LABIB sans LLM : imite l'API Ollama et une API compatible OpenAI."""
from fastapi import FastAPI, Request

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
    return {"message": {"content": answer}, "eval_count": 42}

@app.get("/v1/models")
def models():
    return {"data": [{"id": "fake"}]}

@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    return {"choices": [{"message": {"content": f"[{body['model']} / effort={body.get('reasoning_effort')}] A detailed answer. Step one. Step two. Step three. ```code``` return x;"}}],
            "usage": {"completion_tokens": 120}}
