"""JARVIS server (text chat first). Standard library only, so there is nothing to install.

Environment variables (set them on Render under Environment, or in a local .env file):
  AI_PROVIDER         "groq" (fast, free), "anthropic" (default) or "openai"
  AI_API_KEY          your AI provider key (empty slot until you add it)
  AI_MODEL            model name (defaults below)
  ELEVENLABS_API_KEY  reserved for the voice phase (not used yet)
  ELEVENLABS_VOICE_ID reserved for the voice phase (not used yet)
"""
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).parent
STATIC = BASE / "static"

SYSTEM_PROMPT = (
    "You are JARVIS, a calm, sharp, loyal personal AI assistant. "
    "Answer clearly and concisely, in plain text. Be warm but never rambling. "
    "If you are unsure, say so instead of guessing."
)

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-4-5",
    "openai": "gpt-4o-mini",
    "groq": "llama-3.3-70b-versatile",
}
# OpenAI-style chat endpoints (Groq uses the same format as OpenAI)
OPENAI_STYLE_URLS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}


def load_env_file():
    env = BASE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def cfg():
    provider = os.environ.get("AI_PROVIDER", "anthropic").lower()
    return {
        "provider": provider,
        "key": os.environ.get("AI_API_KEY", "").strip(),
        "model": os.environ.get("AI_MODEL", "").strip() or DEFAULT_MODELS.get(provider, ""),
    }


def post_json(url, headers, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "User-Agent": "jarvis/1.0", **headers}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def ask_ai(messages):
    c = cfg()
    if not c["key"]:
        return "My AI brain is not connected yet. Add AI_API_KEY in the environment settings, then redeploy."
    try:
        if c["provider"] == "anthropic":
            data = post_json(
                "https://api.anthropic.com/v1/messages",
                {"x-api-key": c["key"], "anthropic-version": "2023-06-01"},
                {"model": c["model"], "max_tokens": 1024, "system": SYSTEM_PROMPT, "messages": messages},
            )
            return "".join(b.get("text", "") for b in data.get("content", [])).strip() or "(empty reply)"
        if c["provider"] in OPENAI_STYLE_URLS:
            data = post_json(
                OPENAI_STYLE_URLS[c["provider"]],
                {"Authorization": "Bearer " + c["key"]},
                {"model": c["model"], "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages},
            )
            return data["choices"][0]["message"]["content"].strip()
        return "Unknown AI_PROVIDER '%s'. Use 'groq', 'anthropic' or 'openai'." % c["provider"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        return "The AI provider returned an error (%s). %s" % (e.code, detail)
    except Exception as e:  # network down, timeout, etc.
        return "I could not reach the AI provider: %s" % e


def clean_messages(raw):
    out = []
    for m in (raw or [])[-30:]:
        role, text = m.get("role"), str(m.get("content", "")).strip()
        if role in ("user", "assistant") and text:
            out.append({"role": role, "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/status":
            c = cfg()
            return self._send(200, json.dumps({
                "ai_ready": bool(c["key"]),
                "provider": c["provider"],
                "voice_ready": bool(os.environ.get("ELEVENLABS_API_KEY", "").strip()),
            }))
        self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/chat":
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, json.dumps({"error": "bad request"}))
        msgs = clean_messages(body.get("messages"))
        if not msgs:
            return self._send(400, json.dumps({"error": "no message"}))
        self._send(200, json.dumps({"reply": ask_ai(msgs)}))

    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    load_env_file()
    port = int(os.environ.get("PORT", 8000))
    print("JARVIS online on port %d" % port)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
