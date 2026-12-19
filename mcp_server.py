#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Zero-Dependency MCP Server + T3 MCP App (`ui://`) Plugin for Antigravity Local Usage.
- Works natively in T3 Code (Desktop & Mobile T3 Connect), Claude Desktop, Cursor, etc.
- Zero ASAR patching required; survives all T3 Code updates automatically.
- Zero outbound network requests (100% local read-only SQLite + JSONL scanning).

Add to T3 Code (Settings -> Integrations -> MCP Servers):
  Command: python
  Args:    ["/path/to/t3-agy-local-usage/mcp_server.py"]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

import agy_local_usage as engine  # noqa: E402
from agy_dashboard_ui import render_dashboard_html  # noqa: E402

UI_RESOURCE_URI = "ui://agy-local-usage/dashboard.html"
MCP_APP_MIME = "text/html;profile=mcp-app"


def _mask_email(s: str) -> str:
    s = (s or "").strip()
    if "@" in s:
        loc, dom = s.split("@", 1)
        return loc[: min(3, len(loc))] + "****@" + dom
    return (s[:3] + "****") if s else "--"


def _mask_name(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return "--"
    keep = 1 if len(s) <= 3 else 3
    return s[:keep] + "***"


def _format_markdown_summary(data: dict, range_key: str = "7", mask_privacy: bool = True) -> str:
    label_map = {"1": "今日", "7": "近 7 天", "30": "近 30 天", "0": "全部累计"}
    rk = range_key if range_key in label_map else "7"
    meta = data.get("meta") or {}
    acct_stats = {a["instance_id"]: a for a in (data.get("ranges", {}).get(rk, {}).get("accounts") or [])}

    lines = [
        f"### 流量明细（{label_map[rk]} · 0 联网只读 · 同步 {meta.get('sync_ms', 0)}ms）",
        "",
        "| 账号 | 等级 | 身份/代理 | 配额(5h/周) | 会话/请求 | 总 Token (缓存率) | P50 TTFT | 流式速度 | 等价价值 |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for acc in data.get("accounts") or []:
        if not acc.get("is_active") and rk != "0":
            continue
        st = acct_stats.get(acc["instance_id"]) or {}
        if not st.get("req_count") and not acc.get("is_active"):
            continue
        tot = (st.get("input_tokens") or 0) + (st.get("cache_read_tokens") or 0) + (st.get("output_tokens") or 0)
        denom = (st.get("input_tokens") or 0) + (st.get("cache_read_tokens") or 0)
        cpct = f"{(st.get('cache_read_tokens', 0) / denom * 100):.1f}%" if denom > 0 else "0%"
        tps = (
            f"{(st['stream_out_tokens'] / (st['stream_gen_ms'] / 1000.0)):.1f} t/s"
            if (st.get("stream_gen_ms") or 0) >= 100
            else "--"
        )
        ttft = f"{(st.get('p50_ttft_ms', 0) / 1000.0):.1f}s" if st.get("p50_ttft_ms") else "--"
        q = acc.get("quota") or {}
        q_txt = f"{q.get('gemini_5h', '--')}% / {q.get('gemini_weekly', '--')}%"
        raw_id = acc.get("email") or acc["instance_id"]
        disp_id = _mask_email(raw_id) if mask_privacy else raw_id
        if acc.get("proxy_port"):
            disp_id += f" `:{acc['proxy_port']}`"
        disp_name = _mask_name(acc["display_name"]) if mask_privacy else acc["display_name"]
        cost = f"${st.get('cost_usd', 0):.2f}"
        if acc.get("provider") == "Codex":
            disp_id, q_txt, cost = "GPT · Codex", "--", "--"
            if acc["instance_id"] in ("codex", "codex_unlinked"):
                disp_name = "默认实例" if acc["instance_id"] == "codex" else "未关联"
        tier_lbl = acc.get("tier_label") or "--"
        lines.append(
            f"| `{disp_name}` | `{tier_lbl}` | {disp_id} | {q_txt} | "
            f"{st.get('session_count', 0)} / {st.get('req_count', 0)} | "
            f"{tot / 1e6:.2f}M ({cpct}) | {ttft} | {tps} | {cost} |"
        )
    return "\n".join(lines)


def handle_request(msg: dict) -> dict | None:
    method = msg.get("method", "")
    req_id = msg.get("id")

    # Notifications have no `id`
    if req_id is None:
        return None

    def ok(result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def err(code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    try:
        if method == "initialize":
            params = msg.get("params") or {}
            client_proto = params.get("protocolVersion") or "2025-03-26"
            return ok(
                {
                    "protocolVersion": client_proto,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                        "extensions": {
                            "io.modelcontextprotocol/ui": {
                                "mimeTypes": [MCP_APP_MIME],
                            }
                        },
                    },
                    "serverInfo": {
                        "name": "t3-agy-local-usage",
                        "version": "1.0.0",
                    },
                }
            )

        if method == "ping":
            return ok({})

        if method == "resources/list":
            return ok(
                {
                    "resources": [
                        {
                            "uri": UI_RESOURCE_URI,
                            "name": "Antigravity & GPT/Codex Local Usage Dashboard",
                            "description": "Offline per-account & per-session token, TTFT, and streaming tok/s dashboard",
                            "mimeType": MCP_APP_MIME,
                        }
                    ]
                }
            )

        if method == "resources/read":
            params = msg.get("params") or {}
            uri = params.get("uri")
            if uri != UI_RESOURCE_URI:
                return err(-32602, f"Unknown resource URI: {uri}")
            payload = engine.build_dashboard_payload(do_sync=True)
            html = render_dashboard_html(payload)
            return ok(
                {
                    "contents": [
                        {
                            "uri": UI_RESOURCE_URI,
                            "mimeType": MCP_APP_MIME,
                            "text": html,
                        }
                    ]
                }
            )

        if method == "tools/list":
            return ok(
                {
                    "tools": [
                        {
                            "name": "show_agy_usage_dashboard",
                            "description": (
                                "Render the interactive pure-local Antigravity and GPT/Codex usage, "
                                "Cockpit quota, P50 TTFT, streaming speed (tok/s), and per-session dashboard."
                            ),
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "range_days": {
                                        "type": "integer",
                                        "description": "1=today, 7=last 7 days, 30=last 30 days, 0=all-time",
                                        "default": 7,
                                    },
                                    "mask_privacy": {
                                        "type": "boolean",
                                        "description": "Mask account emails (first 3 chars + ****@domain)",
                                        "default": True,
                                    },
                                },
                            },
                            "_meta": {
                                "ui": {"resourceUri": UI_RESOURCE_URI},
                                "ui/resourceUri": UI_RESOURCE_URI,
                            },
                        },
                        {
                            "name": "get_agy_session_requests",
                            "description": "Get per-request TTFT, latency, tok/s, and token breakdown for a session conv_id.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "conv_id": {"type": "string", "description": "Dashboard conv_id, including codex: prefix when present"},
                                    "limit": {"type": "integer", "default": 50},
                                },
                                "required": ["conv_id"],
                            },
                        },
                    ]
                }
            )

        if method == "tools/call":
            params = msg.get("params") or {}
            tname = params.get("name")
            targs = params.get("arguments") or {}

            if tname == "show_agy_usage_dashboard":
                rk = str(targs.get("range_days", 7))
                mask_p = bool(targs.get("mask_privacy", True))
                data = engine.build_dashboard_payload(do_sync=True)
                md = _format_markdown_summary(data, range_key=rk, mask_privacy=mask_p)
                return ok(
                    {
                        "content": [{"type": "text", "text": md}],
                        "_meta": {
                            "ui": {"resourceUri": UI_RESOURCE_URI},
                            "ui/resourceUri": UI_RESOURCE_URI,
                        },
                    }
                )

            if tname == "get_agy_session_requests":
                cid = str(targs.get("conv_id") or "")
                lim = int(targs.get("limit") or 50)
                reqs = engine.get_session_requests(cid, limit=lim)
                return ok(
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"conv_id": cid, "requests": reqs}, ensure_ascii=False, indent=2),
                            }
                        ]
                    }
                )

            return err(-32601, f"Unknown tool: {tname}")

        return err(-32601, f"Method not found: {method}")
    except Exception as exc:
        return err(-32603, f"Internal error: {exc}")


def serve_stdio() -> None:
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer

    while True:
        first_line = stdin_buf.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        # Auto-support both standard MCP newline-delimited JSON and Content-Length framing
        use_content_length = False
        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            clen = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr_line = stdin_buf.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            raw_body = stdin_buf.read(clen)
        else:
            raw_body = stripped

        try:
            msg = json.loads(raw_body.decode("utf-8"))
        except Exception:
            continue

        resp = handle_request(msg)
        if resp is not None:
            out_bytes = json.dumps(resp, ensure_ascii=False).encode("utf-8")
            if use_content_length:
                stdout_buf.write(f"Content-Length: {len(out_bytes)}\r\n\r\n".encode("ascii") + out_bytes)
            else:
                stdout_buf.write(out_bytes + b"\n")
            stdout_buf.flush()


if __name__ == "__main__":
    serve_stdio()
