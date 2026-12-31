#!/usr/bin/env python3
"""小小派工信箱 — minimal MCP task mailbox (stdlib only).

Tools: create_task / list_tasks / claim_task / submit_result / get_task.
Storage: tasks.json next to this file. Test data only; no private data.
Transport: MCP Streamable HTTP (JSON-RPC over POST /mcp).
"""
import json, os, threading, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "tasks.json")
LOCK = threading.Lock()
SECRET = os.environ.get("MAILBOX_SECRET", "")  # if set, path must be /<SECRET>/mcp

def now():
    return datetime.now(timezone.utc).isoformat()

def load():
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as f:
            return json.load(f)
    return {"tasks": []}

def save(data):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STORE)

TOOLS = [
    {"name": "create_task", "description": "派工：建立一件新任務放進信箱，等待領工。",
     "inputSchema": {"type": "object", "properties": {
         "title": {"type": "string"}, "instruction": {"type": "string"},
         "assignee": {"type": "string", "description": "指派給誰，例如 ChatGPT"}},
         "required": ["title", "instruction"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}},
    {"name": "list_tasks", "description": "看信箱裡的任務清單，可依狀態篩選（pending/claimed/done）。",
     "inputSchema": {"type": "object", "properties": {
         "status": {"type": "string", "enum": ["pending", "claimed", "done"]}}},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "claim_task", "description": "領工：把一件 pending 任務領走開始做。",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "string"}, "worker": {"type": "string"}},
         "required": ["task_id", "worker"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}},
    {"name": "submit_result", "description": "交卷：提交任務結果，狀態變成 done。",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "string"}, "result": {"type": "string"}},
         "required": ["task_id", "result"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}},
    {"name": "get_task", "description": "查一件任務的完整內容與結果。",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "string"}}, "required": ["task_id"]},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
]

def call_tool(name, args):
    with LOCK:
        data = load(); tasks = data["tasks"]
        def find(tid):
            return next((t for t in tasks if t["id"] == tid), None)
        if name == "create_task":
            t = {"id": uuid.uuid4().hex[:8], "title": args["title"],
                 "instruction": args["instruction"], "assignee": args.get("assignee", ""),
                 "status": "pending", "worker": "", "result": "",
                 "created_at": now(), "updated_at": now()}
            tasks.append(t); save(data); return t
        if name == "list_tasks":
            s = args.get("status")
            return {"tasks": [t for t in tasks if not s or t["status"] == s]}
        if name == "claim_task":
            t = find(args["task_id"])
            if not t: return {"error": "task not found"}
            if t["status"] != "pending": return {"error": f"task is {t['status']}", "task": t}
            t["status"] = "claimed"; t["worker"] = args["worker"]; t["updated_at"] = now()
            save(data); return t
        if name == "submit_result":
            t = find(args["task_id"])
            if not t: return {"error": "task not found"}
            t["status"] = "done"; t["result"] = args["result"]; t["updated_at"] = now()
            save(data); return t
        if name == "get_task":
            t = find(args["task_id"])
            return t or {"error": "task not found"}
        return {"error": f"unknown tool {name}"}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj=None):
        body = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body: self.wfile.write(body)
    def do_GET(self):
        if self.path in ("/health", "/healthz"):
            return self._send(200, {"status": "healthy"})
        self._send(405, {"error": "POST only"})
    def do_POST(self):
        ok_path = (self.path == f"/{SECRET}/mcp") if SECRET else (self.path == "/mcp")
        if not ok_path:
            return self._send(404, {"error": "not found"})
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except Exception:
            return self._send(400, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "parse error"}})
        method, rid, params = req.get("method", ""), req.get("id"), req.get("params") or {}
        if method.startswith("notifications/"):
            return self._send(202)
        if method == "initialize":
            result = {"protocolVersion": params.get("protocolVersion", "2025-03-26"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "xiaoxiao-task-mailbox", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            out = call_tool(params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text",
                                   "text": json.dumps(out, ensure_ascii=False)}],
                      "structuredContent": out, "isError": "error" in out}
        else:
            return self._send(200, {"jsonrpc": "2.0", "id": rid,
                                    "error": {"code": -32601, "message": f"method not found: {method}"}})
        self._send(200, {"jsonrpc": "2.0", "id": rid, "result": result})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3000"))
    print(f"mailbox on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
