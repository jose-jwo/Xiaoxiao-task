# 小小派工信箱 (MCP task mailbox)

Minimal MCP server (Python stdlib only) for testing task handoff between AI clients.

Tools: `create_task`, `list_tasks`, `claim_task`, `submit_result`, `get_task`.
Endpoint: `POST /mcp` (JSON-RPC), `GET /health`.
Optional env `MAILBOX_SECRET`: when set, endpoint path becomes `/<secret>/mcp`.
Test data only — do not put private data in tasks.
