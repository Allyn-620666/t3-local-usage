# T3 Local Usage

[简体中文](README.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

Find the sessions that consumed the most tokens, inspect cache hits, and compare model response times when timing data is available. The dashboard reads local Antigravity and GPT/Codex logs. It requires Python 3.10+ and uses only the standard library. The interface is currently in Chinese.

## Run locally

Download and extract the repository or clone it. From the project directory, run:

```bash
python agy_local_usage.py --serve --open
```

Open [the dashboard](http://127.0.0.1:18791) and press Ctrl+C in the terminal to stop it. On Windows you can also use [the launcher](scripts/start_local_dashboard_win.bat). Use `python3` if needed.

- Run `python agy_local_usage.py` for a terminal summary.
- Run `python agy_local_usage.py --export-html` to create a private offline snapshot.
- Select a source and time range, click an instance, then sort sessions by token count. Expand a session to inspect recent requests. The model panel counts individual requests. Filtering sessions by model retains the totals of each matching session.

## What the numbers mean

**Antigravity** reads local ACP databases and transcripts. When timestamps are present, the dashboard reports time to first token, elapsed time and estimated output speed. These measurements include provider processing and cannot measure network ping alone. Optional Cockpit history supplies quota samples. Reference prices can fall back to defaults and are unsuitable for billing.

**Codex** scans the sessions and archived_sessions directories under CODEX_HOME, including sessions outside T3. Per-response records take precedence over legacy token-count events. Cached input and reasoning output are already included in input and output, respectively. Missing timing, cost and quota data is left unavailable.

**Attribution** follows T3 instances. An instance can change accounts. Codex sessions without a unique T3 mapping are grouped under 未关联 (unlinked). Today starts at midnight UTC+8. Seven- and thirty-day ranges are rolling windows.

## Optional integrations

**MCP**. Configure a stdio server with command `python` and the absolute path to [mcp_server.py](mcp_server.py) as its only argument. Call `show_agy_usage_dashboard` for a summary, or `get_agy_session_requests` with a dashboard conversation ID for details. Interactive rendering requires a client with MCP Apps support.

**Experimental desktop panel**. This modifies the installed T3 app.asar. Tested on a copy of T3 Code Beta 0.1.16 for Windows. Save your work and exit T3 first. Keep the project directory and the versioned backup.

```bash
python patch_t3_panel.py --dry-run-test
python patch_t3_panel.py --apply
```

Reopen T3 and press Alt+U. Drag the pill to reposition it or right-click to reset. Updates may replace the patch. To restore the backup, exit T3 and run `python patch_t3_panel.py --restore`.

## Privacy and configuration

The scanner reads source files locally and writes its own cache. The web server listens on loopback only. No provider API key or proxy is required. Display masking does **not** redact the underlying data. Keep HTML, JSON, CLI output and caches private. MCP results may enter a client or model context.

Override the defaults with `T3_USERDATA_DIR` (~/.t3/userdata), `CODEX_HOME` (~/.codex), `COCKPIT_TOOLS_DIR` (~/.cockpit_tools), `T3_AGY_CACHE_DIR` (~/.t3-agy-local-usage), or `T3_APP_ASAR` (auto-detected). Empty results may indicate missing logs or a changed upstream format.

Independent community project. No affiliation with T3 Code, OpenAI, Google or Cockpit Tools.
