#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
T3 Code Antigravity Pure-Local Per-Account & Per-Session Usage / TTFT / Speed Engine.
- 100% local read-only scanning (opens external SQLite DBs with `?mode=ro`).
- ZERO outbound network calls (never touches proxies, OAuth, or external APIs).
- Extracts exact per-request TTFT, total latency, pure streaming tok/s, thinking/output/cached tokens
  directly from local Antigravity ACP conversation `.db` protobufs + `transcript_full.jsonl`,
  and joins with T3 `statev2.sqlite`, `settings.json`, and Cockpit's local quota SQLite.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import statistics
import sys
import time
import webbrowser
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from agy_dashboard_ui import render_dashboard_html  # noqa: E402

TZ_CN = timezone(timedelta(hours=8))

HOME = Path.home()
T3_USERDATA = Path(os.environ.get("T3_USERDATA_DIR") or (HOME / ".t3" / "userdata"))
T3_DB = T3_USERDATA / "statev2.sqlite"
T3_SETTINGS = T3_USERDATA / "settings.json"
T3_COCKPIT_BINDINGS = T3_USERDATA / "t3code_cockpit_bindings.json"
AGY_PROVIDERS_DIR = T3_USERDATA / "providers" / "antigravity"

COCKPIT_DIR = Path(os.environ.get("COCKPIT_TOOLS_DIR") or (HOME / ".cockpit_tools"))
COCKPIT_ACCOUNTS_DB = COCKPIT_DIR / "antigravity_accounts.sqlite"
COCKPIT_QUOTA_DB = COCKPIT_DIR / "platform-quota-history-v1.sqlite"
COCKPIT_LOGS_DIR = COCKPIT_DIR / "logs"

WATCHDOG_CFG = THIS_DIR / "config.json"
RUNTIME_CACHE_DIR = Path(os.environ.get("T3_AGY_CACHE_DIR") or (HOME / ".t3-agy-local-usage"))
RUNTIME_CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DB = RUNTIME_CACHE_DIR / "agy_local_usage_cache.sqlite"
DEFAULT_HTML_OUT = RUNTIME_CACHE_DIR / "agy_usage_dashboard.html"
DEFAULT_PORT = 18791

SEED_ENUM_MODELS: dict[int, str] = {
    1427: "gemini-4-carbon-high",
    1525: "gemini-4-hydrogen-high",
    1530: "gemini-4-hydrogen-tiered-high",
    1532: "gemini-4-neon-high",
    1535: "gemini-4-neon-xhigh",
    1669: "gemini-flash-worker-agy",
    1681: "gemini-pro-orchestrator-argon",
}

# (input_per_1M, output_per_1M, cache_read_per_1M, cache_create_per_1M)
MODEL_PRICING_RULES: list[tuple[str, tuple[float, float, float, float]]] = [
    ("gemini-4-carbon", (4.00, 20.00, 0.20, 0.0)),
    ("gemini-4-argon", (4.00, 20.00, 0.20, 0.0)),
    ("gemini-pro-orchestrator-argon", (4.00, 20.00, 0.20, 0.0)),
    ("gemini-4-neon", (3.00, 15.00, 0.15, 0.0)),
    ("gemini-4-hydrogen", (1.50, 7.50, 0.075, 0.0)),
    ("gemini-3.6-flash", (0.75, 3.75, 0.075, 0.0)),
    ("gemini-3.5-flash-lite", (0.30, 2.50, 0.03, 0.0)),
    ("gemini-3.5-flash", (1.50, 9.00, 0.15, 0.0)),
    ("gemini-3.1-pro", (2.00, 12.00, 0.20, 0.0)),
    ("gemini-3-pro", (2.00, 12.00, 0.20, 0.0)),
    ("gemini-3-flash", (0.50, 3.00, 0.05, 0.0)),
    ("gemini-2.5-pro", (0.75, 3.75, 0.075, 0.0)),
    ("gemini-2.5-flash-lite", (0.10, 0.40, 0.01, 0.0)),
    ("gemini-2.5-flash", (0.30, 2.50, 0.03, 0.0)),
    ("gemini-flash", (0.50, 3.00, 0.05, 0.0)),
    ("claude-opus-5-5", (4.00, 20.00, 0.20, 5.00)),
    ("claude-opus-5", (5.00, 25.00, 0.50, 6.25)),
    ("claude-opus-4", (5.00, 25.00, 0.50, 6.25)),
    ("claude-sonnet-5-5", (2.00, 10.00, 0.10, 2.50)),
    ("claude-sonnet-5", (2.00, 10.00, 0.20, 2.50)),
    ("claude-sonnet-4", (3.00, 15.00, 0.30, 3.75)),
    ("claude-haiku-5", (0.10, 0.50, 0.01, 0.125)),
    ("claude-haiku", (0.80, 4.00, 0.08, 1.00)),
    ("gpt-6.3-astra", (8.00, 40.00, 0.40, 10.0)),
    ("gpt-6.2-astra", (8.00, 40.00, 0.40, 10.0)),
    ("gpt-6-astra", (10.00, 50.00, 1.00, 12.5)),
    ("gpt-6", (2.00, 10.00, 0.10, 2.50)),
]

def _default_historical_label(inst_id: str) -> str:
    short = inst_id.replace("antigravity_", "")[:8]
    return f"历史 AGY 实例 ({short})"


def ro_connect(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=5.0)


def estimate_cost(model: str, inp: int, outp: int, cache_r: int, cache_c: int) -> tuple[float, float]:
    m = (model or "").lower()
    rates = (2.00, 10.00, 0.15, 0.0)  # sensible default
    for prefix, r in MODEL_PRICING_RULES:
        if prefix in m:
            rates = r
            break
    in_r, out_r, cr_r, cc_r = rates
    cost = (inp * in_r + outp * out_r + cache_r * cr_r + cache_c * cc_r) / 1_000_000.0
    saved = max(0.0, (cache_r * (in_r - cr_r)) / 1_000_000.0)
    return cost, saved


# --- Minimal Pure-Python Protobuf Wire Reader ---

def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    res = 0
    shift = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, pos
        shift += 7
    return res, pos


def _parse_pb(buf: bytes) -> list[tuple[int, int, int | bytes]]:
    pos = 0
    n = len(buf)
    out: list[tuple[int, int, int | bytes]] = []
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            v, pos = _read_varint(buf, pos)
            out.append((fn, wt, v))
        elif wt == 2:
            ln, pos = _read_varint(buf, pos)
            out.append((fn, wt, buf[pos : pos + ln]))
            pos += ln
        elif wt == 1:
            out.append((fn, wt, buf[pos : pos + 8]))
            pos += 8
        elif wt == 5:
            out.append((fn, wt, buf[pos : pos + 4]))
            pos += 4
        else:
            break
    return out


def _parse_ts(buf: bytes) -> float:
    sec = 0
    ns = 0
    for fn, wt, v in _parse_pb(buf):
        if wt == 0 and isinstance(v, int):
            if fn == 1:
                sec = v
            elif fn == 2:
                ns = v
    return sec + ns / 1e9


_RE_T3_INSTR = re.compile(r"<t3_code_instructions>[\s\S]*?</t3_code_instructions>", re.I)
_RE_XML_TAGS = re.compile(r"</?(?:USER_REQUEST|user_request|ADDITIONAL_METADATA|SYSTEM_MESSAGE)[^>]*>", re.I)


def _clean_prompt_snippet(text: str) -> str:
    if not text:
        return ""
    s = _RE_T3_INSTR.sub("", text)
    if "User message:" in s:
        s = s.rsplit("User message:", 1)[-1]
    s = _RE_XML_TAGS.sub("", s)
    s = " ".join(s.strip().split())
    return s[:64]


def _parse_jsonl_info(jsonl_path: Path) -> tuple[dict[int, dict], str]:
    """Extract step_index -> {model, created_at, ...} and fallback title snippet."""
    step_map: dict[int, dict] = {}
    fallback_title = ""
    if not jsonl_path.exists():
        return step_map, fallback_title
    try:
        with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                tp = o.get("type")
                if tp == "PLANNER_RESPONSE":
                    idx = o.get("step_index")
                    if isinstance(idx, int):
                        step_map[idx] = {
                            "model": o.get("model") or "",
                            "created_at": o.get("created_at") or "",
                            "input_tokens": int(o.get("input_tokens") or 0),
                            "output_tokens": int(o.get("output_tokens") or 0),
                            "cache_read_tokens": int(o.get("cache_read_tokens") or 0),
                        }
                elif not fallback_title and o.get("source") == "USER" and isinstance(o.get("content"), str):
                    cand = _clean_prompt_snippet(o["content"])
                    if cand:
                        fallback_title = cand
    except Exception:
        pass
    return step_map, fallback_title


def init_cache_db() -> sqlite3.Connection:
    con = sqlite3.connect(str(CACHE_DB), timeout=10.0)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS synced_convs (
            conv_id TEXT PRIMARY KEY,
            dir_hash TEXT NOT NULL,
            db_mtime_ns INTEGER NOT NULL,
            db_size INTEGER NOT NULL,
            jsonl_mtime_ns INTEGER NOT NULL,
            jsonl_size INTEGER NOT NULL,
            fallback_title TEXT NOT NULL DEFAULT '',
            synced_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS requests (
            req_id TEXT PRIMARY KEY,
            conv_id TEXT NOT NULL,
            dir_hash TEXT NOT NULL,
            step_idx INTEGER NOT NULL,
            created_at REAL NOT NULL,
            model_enum INTEGER NOT NULL DEFAULT 0,
            model TEXT NOT NULL,
            input_tokens INTEGER NOT NULL,
            output_tokens INTEGER NOT NULL,
            thinking_tokens INTEGER NOT NULL,
            response_tokens INTEGER NOT NULL,
            cache_read_tokens INTEGER NOT NULL,
            cache_creation_tokens INTEGER NOT NULL,
            ttft_ms INTEGER NOT NULL,
            latency_ms INTEGER NOT NULL,
            gen_ms INTEGER NOT NULL,
            cost_usd REAL NOT NULL,
            cache_saved_usd REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_requests_conv ON requests(conv_id);
        CREATE INDEX IF NOT EXISTS idx_requests_dir_ts ON requests(dir_hash, created_at);
        CREATE TABLE IF NOT EXISTS model_enums (
            model_enum INTEGER PRIMARY KEY,
            model TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS account_tiers (
            account_key TEXT PRIMARY KEY,
            raw_tier TEXT NOT NULL,
            updated_at INTEGER NOT NULL
        );
        """
    )
    for k, v in SEED_ENUM_MODELS.items():
        con.execute("INSERT OR IGNORE INTO model_enums(model_enum, model) VALUES (?, ?)", (k, v))
    con.commit()
    return con


def sync_local_conversations() -> dict:
    """Incrementally scan all Antigravity conversation .db + transcript jsonl files."""
    t0 = time.perf_counter()
    cache_con = init_cache_db()

    enum_lookup: dict[int, str] = dict(SEED_ENUM_MODELS)
    for me, mn in cache_con.execute("SELECT model_enum, model FROM model_enums").fetchall():
        enum_lookup[int(me)] = str(mn)

    existing: dict[str, tuple[int, int, int, int]] = {}
    for cid, dm, ds, jm, js in cache_con.execute(
        "SELECT conv_id, db_mtime_ns, db_size, jsonl_mtime_ns, jsonl_size FROM synced_convs"
    ).fetchall():
        existing[cid] = (dm, ds, jm, js)

    updated_convs = 0
    seen_convs = 0
    now_int = int(time.time())

    if AGY_PROVIDERS_DIR.is_dir():
        for hdir_entry in sorted(AGY_PROVIDERS_DIR.iterdir()):
            if not hdir_entry.is_dir():
                continue
            dir_hash = hdir_entry.name
            acp_base = hdir_entry / "antigravity-acp"
            cdir = acp_base / "conversations"
            bdir = acp_base / "brain"
            if not cdir.is_dir():
                continue

            for db_file in cdir.iterdir():
                if db_file.suffix != ".db":
                    continue
                seen_convs += 1
                conv_id = db_file.stem
                try:
                    db_st = db_file.stat()
                except OSError:
                    continue

                jsonl_file = bdir / conv_id / ".system_generated" / "logs" / "transcript_full.jsonl"
                if not jsonl_file.exists():
                    jsonl_file = bdir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
                if jsonl_file.exists():
                    try:
                        jst = jsonl_file.stat()
                        jm, js = jst.st_mtime_ns, jst.st_size
                    except OSError:
                        jm, js = 0, 0
                else:
                    jm, js = 0, 0

                sig = (db_st.st_mtime_ns, db_st.st_size, jm, js)
                if existing.get(conv_id) == sig:
                    continue

                # Parse changed conversation
                step_map, fallback_title = _parse_jsonl_info(jsonl_file)
                try:
                    acon = ro_connect(db_file)
                    rows = acon.execute(
                        "SELECT idx, metadata FROM steps WHERE step_type=15 AND metadata IS NOT NULL ORDER BY idx"
                    ).fetchall()
                    acon.close()
                except Exception:
                    continue

                req_rows = []
                for idx, md in rows:
                    if not isinstance(md, (bytes, bytearray)):
                        continue
                    t1 = t6 = t7 = 0.0
                    m_enum = 0
                    inp = outp = cache_c = cache_r = think_tok = resp_tok = 0
                    for fn_id, wt, val in _parse_pb(bytes(md)):
                        if wt == 2 and isinstance(val, (bytes, bytearray)):
                            if fn_id == 1:
                                t1 = _parse_ts(val)
                            elif fn_id == 6:
                                t6 = _parse_ts(val)
                            elif fn_id == 7:
                                t7 = _parse_ts(val)
                            elif fn_id == 9:
                                for sfn, swt, sv in _parse_pb(val):
                                    if swt == 0 and isinstance(sv, int):
                                        if sfn == 1:
                                            m_enum = sv
                                        elif sfn == 2:
                                            inp = sv
                                        elif sfn == 3:
                                            outp = sv
                                        elif sfn == 4:
                                            cache_c = sv
                                        elif sfn == 5:
                                            cache_r = sv
                                        elif sfn == 9:
                                            think_tok = sv
                                        elif sfn == 10:
                                            resp_tok = sv

                    jinfo = step_map.get(idx) or {}
                    if not (inp or outp or cache_r):
                        inp = jinfo.get("input_tokens", 0)
                        outp = jinfo.get("output_tokens", 0)
                        cache_r = jinfo.get("cache_read_tokens", 0)
                    if not (inp or outp or cache_r):
                        continue

                    if resp_tok == 0 and outp > think_tok:
                        resp_tok = outp - think_tok

                    model_name = jinfo.get("model") or ""
                    if model_name and m_enum:
                        if enum_lookup.get(m_enum) != model_name:
                            enum_lookup[m_enum] = model_name
                            cache_con.execute(
                                "INSERT OR REPLACE INTO model_enums(model_enum, model) VALUES (?, ?)",
                                (m_enum, model_name),
                            )
                    if not model_name:
                        model_name = enum_lookup.get(m_enum, f"gemini-agy-{m_enum}" if m_enum else "gemini-agy")

                    if t1 <= 0 and jinfo.get("created_at"):
                        try:
                            t1 = datetime.fromisoformat(jinfo["created_at"].replace("Z", "+00:00")).timestamp()
                        except Exception:
                            t1 = db_st.st_mtime

                    ttft_ms = max(0, round((t6 - t1) * 1000)) if (t1 > 0 and t6 >= t1) else 0
                    latency_ms = max(0, round((t7 - t1) * 1000)) if (t1 > 0 and t7 >= t1) else 0
                    gen_ms = max(0, latency_ms - ttft_ms)
                    cost_usd, saved_usd = estimate_cost(model_name, inp, outp, cache_r, cache_c)

                    req_rows.append(
                        (
                            f"{conv_id}:{idx}",
                            conv_id,
                            dir_hash,
                            idx,
                            t1 if t1 > 0 else db_st.st_mtime,
                            m_enum,
                            model_name,
                            inp,
                            outp,
                            think_tok,
                            resp_tok,
                            cache_r,
                            cache_c,
                            ttft_ms,
                            latency_ms,
                            gen_ms,
                            cost_usd,
                            saved_usd,
                        )
                    )

                cache_con.execute("DELETE FROM requests WHERE conv_id=?", (conv_id,))
                if req_rows:
                    cache_con.executemany(
                        """
                        INSERT INTO requests (
                            req_id, conv_id, dir_hash, step_idx, created_at, model_enum, model,
                            input_tokens, output_tokens, thinking_tokens, response_tokens,
                            cache_read_tokens, cache_creation_tokens, ttft_ms, latency_ms, gen_ms,
                            cost_usd, cache_saved_usd
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        req_rows,
                    )
                cache_con.execute(
                    """
                    INSERT OR REPLACE INTO synced_convs (
                        conv_id, dir_hash, db_mtime_ns, db_size, jsonl_mtime_ns, jsonl_size, fallback_title, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (conv_id, dir_hash, sig[0], sig[1], sig[2], sig[3], fallback_title, now_int),
                )
                updated_convs += 1

    from codex_usage import sync_codex
    seen, changed = sync_codex(cache_con)
    seen_convs += seen
    updated_convs += changed

    # Backfill any previously unknown model_enum names if learned later
    cache_con.execute(
        """
        UPDATE requests
        SET model = (SELECT m.model FROM model_enums m WHERE m.model_enum = requests.model_enum)
        WHERE model LIKE 'gemini-agy-%'
          AND EXISTS (SELECT 1 FROM model_enums m WHERE m.model_enum = requests.model_enum)
        """
    )
    cache_con.commit()
    total_reqs = cache_con.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
    cache_con.close()
    sync_ms = round((time.perf_counter() - t0) * 1000)
    return {
        "sync_ms": sync_ms,
        "seen_convs": seen_convs,
        "updated_convs": updated_convs,
        "total_requests": total_reqs,
    }


def _cockpit_log_mask_email(email: str) -> str:
    """Reproduce Cockpit app.log email mask (`ab***z@e***e.org`) for deterministic local tier matching."""
    email = (email or "").strip()
    if "@" not in email:
        return ""
    loc, dom = email.split("@", 1)
    loc_m = (loc[:2] + "***" + loc[-1]) if len(loc) >= 3 else (loc[:1] + "***")
    if "." in dom:
        dhead, dtail = dom.split(".", 1)
        dom_m = (dhead[:1] + "***" + dhead[-1] + "." + dtail) if len(dhead) >= 2 else ("***." + dtail)
    else:
        dom_m = dom[:1] + "***"
    return f"{loc_m}@{dom_m}".lower()


def normalize_plan_tier(raw_tier: str, display_name: str = "") -> tuple[str, str]:
    """
    Map raw Google/Cockpit tier ID or fallback display name to (tier_code, tier_label):
      - ('pro', 'PRO')              -> Yellow
      - ('ultra_5x', 'ULTRA 5x')    -> Gold (g1-ultra-lite-tier)
      - ('ultra_20x', 'ULTRA 20x')  -> Gold-Red (g1-ultra-tier)
    """
    rt = (raw_tier or "").strip().lower()
    if rt:
        if "ultra-lite" in rt or "5x" in rt:
            return "ultra_5x", "ULTRA 5x"
        if "ultra" in rt or "20x" in rt:
            return "ultra_20x", "ULTRA 20x"
        if "pro" in rt:
            return "pro", "PRO"
        if "free" in rt or "standard" in rt:
            return "free", "FREE"

    dn = (display_name or "").strip().lower()
    if dn:
        if "5x" in dn or "ultra-lite" in dn:
            return "ultra_5x", "ULTRA 5x"
        if "20x" in dn or "ultra" in dn:
            return "ultra_20x", "ULTRA 20x"
        if re.search(r"(?:^|[^a-z])pro(?:[^a-z]|$)", dn):
            return "pro", "PRO"
    return "", ""


_RE_COCKPIT_TIER = re.compile(r"\[([^\]]+)\]\s*订阅识别成功:\s*([A-Za-z0-9_.-]+)")


def _load_local_account_tiers() -> dict[str, str]:
    """Read & cache subscription tiers from Cockpit local app.log* files (100% offline)."""
    cache_con = init_cache_db()
    learned: dict[str, str] = {
        str(k): str(v) for k, v in cache_con.execute("SELECT account_key, raw_tier FROM account_tiers").fetchall()
    }
    changed = False
    if COCKPIT_LOGS_DIR.is_dir():
        now_int = int(time.time())
        for lf in sorted(COCKPIT_LOGS_DIR.glob("app.log*")):
            if not lf.is_file():
                continue
            try:
                with lf.open("r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if "订阅识别成功:" not in line:
                            continue
                        m = _RE_COCKPIT_TIER.search(line)
                        if m:
                            mk = m.group(1).strip().lower()
                            rt = m.group(2).strip().lower()
                            if learned.get(mk) != rt:
                                learned[mk] = rt
                                cache_con.execute(
                                    "INSERT OR REPLACE INTO account_tiers(account_key, raw_tier, updated_at) VALUES (?, ?, ?)",
                                    (mk, rt, now_int),
                                )
                                changed = True
            except OSError:
                continue
    if changed:
        cache_con.commit()
    cache_con.close()
    return learned


def _load_t3_metadata() -> tuple[dict[str, dict], dict[str, dict], dict[str, str]]:
    """
    Returns:
      - instance_meta: instance_id -> {display_name, is_active, proxy_port, cockpit_account_id, email}
      - conv_meta: conv_id -> {thread_id, title, project, instance_id}
      - hash_to_instance: sha256(instance_id) -> instance_id
    """
    instance_meta: dict[str, dict] = {}
    hash_to_instance: dict[str, str] = {}

    def register_instance(inst_id: str, display_name: str = "", is_active: bool = False, proxy_port: str = ""):
        if not inst_id:
            return
        h = hashlib.sha256(inst_id.encode("utf-8")).hexdigest()
        hash_to_instance[h] = inst_id
        cur = instance_meta.get(inst_id)
        if not cur:
            instance_meta[inst_id] = {
                "instance_id": inst_id,
                "dir_hash": h,
                "display_name": display_name or _default_historical_label(inst_id),
                "is_active": is_active,
                "proxy_port": proxy_port,
                "cockpit_account_id": "",
                "email": "",
                "raw_tier": "",
                "tier_code": "",
                "tier_label": "",
            }
        else:
            if display_name:
                cur["display_name"] = display_name
            if is_active:
                cur["is_active"] = True
            if proxy_port:
                cur["proxy_port"] = proxy_port

    # 1. Read T3 settings.json for active Antigravity instances & isolated proxy ports
    if T3_SETTINGS.exists():
        try:
            s = json.loads(T3_SETTINGS.read_text(encoding="utf-8"))
            pis = s.get("providerInstances") or {}
            if isinstance(pis, dict):
                for inst_id, cfg in pis.items():
                    if not isinstance(cfg, dict):
                        continue
                    if cfg.get("driver") == "antigravity" or inst_id.startswith("antigravity"):
                        proxy_port = ""
                        for env_item in cfg.get("environment") or []:
                            if isinstance(env_item, dict) and env_item.get("name") in ("HTTP_PROXY", "HTTPS_PROXY"):
                                m = re.search(r":(\d{2,5})\b", str(env_item.get("value") or ""))
                                if m:
                                    proxy_port = m.group(1)
                                    break
                        register_instance(
                            inst_id,
                            display_name=str(cfg.get("displayName") or inst_id),
                            is_active=True,
                            proxy_port=proxy_port,
                        )
        except Exception:
            pass

    # Always ensure default 'antigravity' hash is registered
    if "antigravity" not in instance_meta:
        register_instance("antigravity", display_name="Antigravity (Default)", is_active=False)

    # 2. Read watchdog config.json fallback names if any
    if WATCHDOG_CFG.exists():
        try:
            wcfg = json.loads(WATCHDOG_CFG.read_text(encoding="utf-8"))
            for item in wcfg.get("accounts") or []:
                iid = item.get("t3_instance_id")
                if iid and iid not in instance_meta:
                    register_instance(iid, display_name=f"{item.get('display_name', iid)} (历史实例)", is_active=False)
        except Exception:
            pass

    # 3. Read T3 statev2.sqlite for threads, projects, and all historical provider_instance_ids
    conv_meta: dict[str, dict] = {}
    if T3_DB.exists():
        try:
            tcon = ro_connect(T3_DB)
            projects = {
                pid: ptitle
                for pid, ptitle in tcon.execute("SELECT project_id, title FROM projection_projects").fetchall()
            }
            threads = {
                tid: (title or "", projects.get(pid, ""))
                for tid, pid, title in tcon.execute(
                    "SELECT thread_id, project_id, title FROM orchestration_v2_projection_threads"
                ).fetchall()
            }
            for pi, tid, pj in tcon.execute(
                "SELECT provider_instance_id, thread_id, payload_json "
                "FROM orchestration_v2_projection_provider_threads WHERE driver='antigravity'"
            ).fetchall():
                inst_id = pi or "antigravity"
                register_instance(inst_id)
                try:
                    p = json.loads(pj)
                    nid = (p.get("nativeThreadRef") or {}).get("nativeId")
                except Exception:
                    nid = None
                if nid:
                    t_title, p_title = threads.get(tid, ("", ""))
                    conv_meta[nid] = {
                        "thread_id": tid,
                        "title": t_title,
                        "project": p_title,
                        "instance_id": inst_id,
                    }
            tcon.close()
        except Exception:
            pass

    # 4. Read Cockpit bindings & Cockpit antigravity_accounts.sqlite (read-only) for emails & account_ids
    cockpit_emails: dict[str, tuple[str, str, str]] = {}
    if COCKPIT_ACCOUNTS_DB.exists():
        try:
            ccon = ro_connect(COCKPIT_ACCOUNTS_DB)
            for aid, email, name, plan_type in ccon.execute(
                "SELECT account_id, email, name, plan_type FROM summaries"
            ).fetchall():
                pt = "" if str(plan_type or "") in ("", "None", "null") else str(plan_type)
                cockpit_emails[str(aid)] = (str(email or ""), str(name or ""), pt)
            ccon.close()
        except Exception:
            pass

    learned_tiers = _load_local_account_tiers()

    if T3_COCKPIT_BINDINGS.exists():
        try:
            b = json.loads(T3_COCKPIT_BINDINGS.read_text(encoding="utf-8"))
            for inst_id, info in b.items():
                if isinstance(info, dict) and inst_id in instance_meta:
                    caid = str(info.get("accountId") or "")
                    if caid:
                        instance_meta[inst_id]["cockpit_account_id"] = caid
                        em, nm, pt = cockpit_emails.get(caid, ("", "", ""))
                        if em:
                            instance_meta[inst_id]["email"] = em
                        if pt:
                            instance_meta[inst_id]["raw_tier"] = pt
        except Exception:
            pass

    for m in instance_meta.values():
        raw_t = m.get("raw_tier") or ""
        if not raw_t and m.get("email"):
            mk = _cockpit_log_mask_email(m["email"])
            raw_t = learned_tiers.get(mk, "")
        t_code, t_label = normalize_plan_tier(raw_t, m.get("display_name") or "")
        m["raw_tier"] = raw_t
        m["tier_code"] = t_code
        m["tier_label"] = t_label

    return instance_meta, conv_meta, hash_to_instance


def _load_cockpit_quotas(cockpit_account_ids: list[str]) -> dict[str, tuple[dict, list[list[float]]]]:
    """Read latest quota & 7-day 2-hour sparkline from Cockpit's local SQLite (0 network!)."""
    result: dict[str, tuple[dict, list[list[float]]]] = {}
    valid_ids = [x for x in cockpit_account_ids if x]
    if not valid_ids or not COCKPIT_QUOTA_DB.exists():
        return result

    try:
        qcon = ro_connect(COCKPIT_QUOTA_DB)
        placeholders = ",".join("?" for _ in valid_ids)
        # Latest metrics per account
        rows = qcon.execute(
            f"""
            SELECT account_id, metric, remaining, reset_at, MAX(observed_at)
            FROM quota_observations
            WHERE platform='antigravity' AND account_id IN ({placeholders})
              AND metric IN ('gemini-5h', 'gemini-weekly', '3p-5h', '3p-weekly')
            GROUP BY account_id, metric
            """,
            valid_ids,
        ).fetchall()

        qmap: dict[str, dict] = defaultdict(dict)
        max_obs_ms = 0
        for aid, metric, rem, rst, obs in rows:
            if obs and obs > max_obs_ms:
                max_obs_ms = obs
            if metric == "gemini-5h":
                qmap[aid]["gemini_5h"] = rem
                qmap[aid]["gemini_5h_reset"] = rst
                qmap[aid]["observed_at"] = obs
            elif metric == "gemini-weekly":
                qmap[aid]["gemini_weekly"] = rem
                qmap[aid]["gemini_weekly_reset"] = rst
            elif metric == "3p-5h":
                qmap[aid]["claude_5h"] = rem
            elif metric == "3p-weekly":
                qmap[aid]["claude_weekly"] = rem

        # 7-day sparkline of gemini-5h (bucketed every 2 hours)
        anchor_ms = max_obs_ms or int(time.time() * 1000)
        since_ms = anchor_ms - 7 * 86400 * 1000
        bucket_ms = 2 * 3600 * 1000
        srows = qcon.execute(
            f"""
            SELECT account_id, (observed_at / {bucket_ms}) * {bucket_ms} AS bkt, MIN(remaining)
            FROM quota_observations
            WHERE platform='antigravity' AND metric='gemini-5h'
              AND account_id IN ({placeholders}) AND observed_at >= ?
            GROUP BY account_id, bkt
            ORDER BY bkt ASC
            """,
            [*valid_ids, since_ms],
        ).fetchall()
        qcon.close()

        sparks: dict[str, list[list[float]]] = defaultdict(list)
        for aid, bkt, min_rem in srows:
            sparks[aid].append([round(bkt / 1000), int(min_rem)])

        for aid in valid_ids:
            result[aid] = (qmap.get(aid, {}), sparks.get(aid, []))
    except Exception:
        pass
    return result


def _calc_p50(vals: list[int]) -> int:
    if not vals:
        return 0
    return int(round(statistics.median(vals)))


def build_dashboard_payload(do_sync: bool = True) -> dict:
    sync_info = (
        sync_local_conversations()
        if do_sync
        else {"sync_ms": 0, "seen_convs": 0, "updated_convs": 0, "total_requests": 0}
    )

    instance_meta, conv_meta, hash_to_instance = _load_t3_metadata()
    cache_con = init_cache_db()

    fallback_titles: dict[str, str] = {
        cid: ft for cid, ft in cache_con.execute("SELECT conv_id, fallback_title FROM synced_convs").fetchall()
    }
    all_reqs = cache_con.execute(
        """
        SELECT conv_id, dir_hash, step_idx, created_at, model,
               input_tokens, output_tokens, thinking_tokens, response_tokens,
               cache_read_tokens, cache_creation_tokens,
               ttft_ms, latency_ms, gen_ms, cost_usd, cache_saved_usd
        FROM requests
        ORDER BY created_at ASC, step_idx ASC
        """
    ).fetchall()
    if not do_sync:
        sync_info["total_requests"] = len(all_reqs)
    cache_con.close()

    for account in instance_meta.values():
        account["provider"] = "Antigravity"
    if any(r[1] == "codex" for r in all_reqs):
        # Several T3 homes may point at the same rollout directory.
        # Only a unique native-thread binding can identify a T3 instance.
        bindings = defaultdict(set)
        try:
            configs = json.loads(T3_SETTINGS.read_text(encoding="utf8")).get("providerInstances", {})
        except (OSError, ValueError):
            configs = {}
        if T3_DB.exists():
            try:
                with ro_connect(T3_DB) as db:
                    for native, tid, title, iid in db.execute("""
                        SELECT json_extract(p.payload_json,'$.nativeThreadRef.nativeId'),t.thread_id,t.title,p.provider_instance_id
                        FROM orchestration_v2_projection_provider_threads p
                        JOIN orchestration_v2_projection_threads t ON t.thread_id=p.thread_id
                        WHERE p.driver='codex'"""):
                        if native:
                            cid = "codex:" + native
                            bindings[cid].add(iid or "codex")
                            conv_meta[cid] = dict(thread_id=tid,title=title,project="")
            except sqlite3.Error:
                pass
        for idx, row in enumerate(all_reqs):
            if row[1] != "codex":
                continue
            ids = bindings[row[0]]
            iid = next(iter(ids)) if len(ids) == 1 else "codex_unlinked"
            all_reqs[idx] = (row[0], iid, *row[2:])
            if iid not in instance_meta:
                cfg = configs.get(iid) or {}
                label = "GPT · 未关联" if iid == "codex_unlinked" else "GPT · 默认实例" if iid == "codex" else iid
                hash_to_instance[iid] = iid
                instance_meta[iid] = dict(instance_id=iid, dir_hash=iid, provider="Codex",
                    display_name=cfg.get("displayName") or label, is_active=cfg.get("enabled", True),
                    proxy_port="", cockpit_account_id="", email="", raw_tier="", tier_code="", tier_label="")

    # Ensure any unknown dir_hash is registered
    for r in all_reqs:
        dh = r[1]
        if dh not in hash_to_instance:
            inst_id = f"agy_{dh[:8]}"
            hash_to_instance[dh] = inst_id
            instance_meta[inst_id] = {
                "instance_id": inst_id,
                "dir_hash": dh,
                "provider": "Antigravity", "display_name": f"未命名实例 ({dh[:8]})",
                "is_active": False,
                "proxy_port": "",
                "cockpit_account_id": "",
                "email": "",
                "raw_tier": "",
                "tier_code": "",
                "tier_label": "",
            }

    # Attach Cockpit quotas
    caids = [m["cockpit_account_id"] for m in instance_meta.values() if m.get("cockpit_account_id")]
    quota_map = _load_cockpit_quotas(caids)
    for m in instance_meta.values():
        caid = m.get("cockpit_account_id") or ""
        q, sp = quota_map.get(caid, ({}, []))
        m["quota"] = q
        m["quota_sparkline"] = sp

    # Order accounts: active first (sorted by display_name), then historical by request volume
    acct_total_reqs = Counter(hash_to_instance[r[1]] for r in all_reqs)
    ordered_accounts = sorted(
        [
            m
            for m in instance_meta.values()
            if m["is_active"] or acct_total_reqs[m["instance_id"]] > 0
        ],
        key=lambda x: (0 if x["is_active"] else 1, -acct_total_reqs[x["instance_id"]], x["display_name"]),
    )

    now_dt = datetime.now(TZ_CN)
    now_ts = now_dt.timestamp()
    today_midnight_ts = now_dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    range_cutoffs: dict[str, float] = {
        "1": today_midnight_ts,
        "7": now_ts - 7 * 86400,
        "30": now_ts - 30 * 86400,
        "0": 0.0,
    }

    # Daily totals by account
    daily_by_acct: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in all_reqs:
        inst_id = hash_to_instance[r[1]]
        day_str = datetime.fromtimestamp(r[3], TZ_CN).strftime("%Y-%m-%d")
        daily_by_acct[day_str][inst_id] += int(r[5]) + int(r[6]) + int(r[9]) + int(r[10])

    daily_list = [{"day": d, "by_acct": dict(daily_by_acct[d])} for d in sorted(daily_by_acct.keys())]

    # Pre-slice range summaries ("1", "7", "30", "0")
    ranges_out: dict[str, dict] = {}
    for rk, cutoff in range_cutoffs.items():
        acct_agg = defaultdict(
            lambda: {
                "req_count": 0,
                "sessions": set(),
                "input_tokens": 0,
                "output_tokens": 0,
                "thinking_tokens": 0,
                "cache_read_tokens": 0,
                "cost_usd": 0.0,
                "cache_saved_usd": 0.0,
                "ttfts": [],
                "lats": [],
                "stream_out_tokens": 0,
                "stream_gen_ms": 0,
            }
        )
        sess_agg = defaultdict(
            lambda: {
                "req_count": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "thinking_tokens": 0,
                "cache_read_tokens": 0,
                "cost_usd": 0.0,
                "ttfts": [],
                "lats": [],
                "stream_out_tokens": 0,
                "stream_gen_ms": 0,
                "models": Counter(),
                "last_ts": 0.0,
                "dir_hash": "",
            }
        )
        model_agg = defaultdict(
            lambda: {
                "req_count": 0,
                "ttfts": [],
                "stream_out_tokens": 0,
                "stream_gen_ms": 0,
                "by_acct": defaultdict(lambda: {"req_count": 0, "ttfts": [], "stream_out_tokens": 0, "stream_gen_ms": 0}),
            }
        )

        for r in all_reqs:
            ts = float(r[3])
            if ts < cutoff:
                continue
            (
                cid,
                dh,
                step_idx,
                _,
                model,
                inp,
                outp,
                think_t,
                resp_t,
                cache_r,
                cache_c,
                ttft_ms,
                lat_ms,
                gen_ms,
                cost_usd,
                saved_usd,
            ) = r
            inst_id = hash_to_instance[dh]

            aa = acct_agg[inst_id]
            aa["req_count"] += 1
            aa["sessions"].add(cid)
            aa["input_tokens"] += inp
            aa["output_tokens"] += outp
            aa["thinking_tokens"] += think_t
            aa["cache_read_tokens"] += cache_r
            aa["cost_usd"] += cost_usd
            aa["cache_saved_usd"] += saved_usd
            if ttft_ms > 0:
                aa["ttfts"].append(ttft_ms)
            if lat_ms > 0:
                aa["lats"].append(lat_ms)
            if gen_ms >= 100 and outp >= 10:
                aa["stream_out_tokens"] += outp
                aa["stream_gen_ms"] += gen_ms

            sa = sess_agg[cid]
            sa["dir_hash"] = dh
            sa["req_count"] += 1
            sa["input_tokens"] += inp
            sa["output_tokens"] += outp
            sa["thinking_tokens"] += think_t
            sa["cache_read_tokens"] += cache_r
            sa["cost_usd"] += cost_usd
            sa["models"][model] += 1
            if ts > sa["last_ts"]:
                sa["last_ts"] = ts
            if ttft_ms > 0:
                sa["ttfts"].append(ttft_ms)
            if lat_ms > 0:
                sa["lats"].append(lat_ms)
            if gen_ms >= 100 and outp >= 10:
                sa["stream_out_tokens"] += outp
                sa["stream_gen_ms"] += gen_ms

            ma = model_agg[model]
            ma["req_count"] += 1
            if ttft_ms > 0:
                ma["ttfts"].append(ttft_ms)
            if gen_ms >= 100 and outp >= 10:
                ma["stream_out_tokens"] += outp
                ma["stream_gen_ms"] += gen_ms
            mab = ma["by_acct"][inst_id]
            mab["req_count"] += 1
            mab["tokens"] = mab.get("tokens", 0) + inp + outp + cache_r + cache_c
            if ttft_ms > 0:
                mab["ttfts"].append(ttft_ms)
            if gen_ms >= 100 and outp >= 10:
                mab["stream_out_tokens"] += outp
                mab["stream_gen_ms"] += gen_ms

        accounts_slice = []
        for acc in ordered_accounts:
            iid = acc["instance_id"]
            aa = acct_agg.get(iid)
            if not aa:
                accounts_slice.append({"instance_id": iid, "req_count": 0, "session_count": 0})
                continue
            accounts_slice.append(
                {
                    "instance_id": iid,
                    "req_count": aa["req_count"],
                    "session_count": len(aa["sessions"]),
                    "input_tokens": aa["input_tokens"],
                    "output_tokens": aa["output_tokens"],
                    "thinking_tokens": aa["thinking_tokens"],
                    "cache_read_tokens": aa["cache_read_tokens"],
                    "cost_usd": round(aa["cost_usd"], 4),
                    "cache_saved_usd": round(aa["cache_saved_usd"], 4),
                    "p50_ttft_ms": _calc_p50(aa["ttfts"]),
                    "avg_ttft_ms": round(sum(aa["ttfts"]) / len(aa["ttfts"])) if aa["ttfts"] else 0,
                    "p50_latency_ms": _calc_p50(aa["lats"]),
                    "avg_latency_ms": round(sum(aa["lats"]) / len(aa["lats"])) if aa["lats"] else 0,
                    "stream_out_tokens": aa["stream_out_tokens"],
                    "stream_gen_ms": aa["stream_gen_ms"],
                }
            )

        sessions_slice = []
        for cid, sa in sess_agg.items():
            cm = conv_meta.get(cid)
            inst_id = hash_to_instance[sa["dir_hash"]]
            title = (cm["title"] if cm and cm.get("title") else "") or fallback_titles.get(cid) or f"底层会话 {cid[:8]}"
            project = cm["project"] if cm else ""
            is_subagent = cm is None and not cid.startswith("codex:")
            tot_tok = sa["input_tokens"] + sa["output_tokens"] + sa["cache_read_tokens"]
            tok_s = round(sa["stream_out_tokens"] / (sa["stream_gen_ms"] / 1000.0), 1) if sa["stream_gen_ms"] >= 100 else 0.0
            primary_model = sa["models"].most_common(1)[0][0] if sa["models"] else ""
            sessions_slice.append(
                {
                    "conv_id": cid,
                    "thread_id": cm["thread_id"] if cm else "",
                    "title": title,
                    "project": project,
                    "is_subagent": is_subagent,
                    "instance_id": inst_id,
                    "primary_model": primary_model, "models": list(sa["models"]),
                    "req_count": sa["req_count"],
                    "total_tokens": tot_tok,
                    "input_tokens": sa["input_tokens"],
                    "output_tokens": sa["output_tokens"],
                    "thinking_tokens": sa["thinking_tokens"],
                    "cache_read_tokens": sa["cache_read_tokens"],
                    "cost_usd": None if cid.startswith("codex:") else round(sa["cost_usd"], 4),
                    "p50_ttft_ms": _calc_p50(sa["ttfts"]),
                    "avg_ttft_ms": round(sum(sa["ttfts"]) / len(sa["ttfts"])) if sa["ttfts"] else 0,
                    "avg_latency_ms": round(sum(sa["lats"]) / len(sa["lats"])) if sa["lats"] else 0,
                    "tok_per_s": tok_s,
                    "last_ts": round(sa["last_ts"]),
                }
            )

        models_slice = []
        for mname, ma in model_agg.items():
            by_a = {}
            for iid, mab in ma["by_acct"].items():
                by_a[iid] = {
                    "req_count": mab["req_count"], "tokens": mab["tokens"],
                    "p50_ttft_ms": _calc_p50(mab["ttfts"]),
                    "tok_per_s": round(mab["stream_out_tokens"] / (mab["stream_gen_ms"] / 1000.0), 1)
                    if mab["stream_gen_ms"] >= 100
                    else 0.0,
                }
            models_slice.append(
                {
                    "model": mname,
                    "req_count": ma["req_count"],
                    "p50_ttft_ms": _calc_p50(ma["ttfts"]),
                    "tok_per_s": round(ma["stream_out_tokens"] / (ma["stream_gen_ms"] / 1000.0), 1)
                    if ma["stream_gen_ms"] >= 100
                    else 0.0,
                    "by_acct": by_a,
                }
            )

        ranges_out[rk] = {
            "accounts": accounts_slice,
            "sessions": sessions_slice,
            "models": models_slice,
        }

    # Embed last 40 active conversations' per-request drilldowns for instant offline expand
    all_sessions_sorted = sorted(ranges_out["0"]["sessions"], key=lambda x: x["last_ts"], reverse=True)
    top_conv_ids = {s["conv_id"] for s in all_sessions_sorted[:40]}
    recent_reqs_by_conv: dict[str, list[dict]] = defaultdict(list)
    for r in all_reqs:
        if r[0] in top_conv_ids:
            recent_reqs_by_conv[r[0]].append(
                {
                    "step_idx": r[2],
                    "created_at": round(r[3]),
                    "model": r[4],
                    "input_tokens": r[5],
                    "output_tokens": r[6],
                    "thinking_tokens": r[7],
                    "response_tokens": r[8],
                    "cache_read_tokens": r[9],
                    "ttft_ms": r[11],
                    "latency_ms": r[12],
                    "cost_usd": None if r[0].startswith("codex:") else round(r[14], 5),
                }
            )
    for cid in list(recent_reqs_by_conv.keys()):
        recent_reqs_by_conv[cid] = recent_reqs_by_conv[cid][-60:]

    return {
        "meta": {
            "generated_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "now_ts": round(now_ts),
            **sync_info,
        },
        "accounts": ordered_accounts,
        "daily": daily_list,
        "ranges": ranges_out,
        "recent_requests_by_conv": dict(recent_reqs_by_conv),
    }


def get_session_requests(conv_id: str, limit: int = 120) -> list[dict]:
    cache_con = init_cache_db()
    rows = cache_con.execute(
        """
        SELECT step_idx, created_at, model, input_tokens, output_tokens,
               thinking_tokens, response_tokens, cache_read_tokens,
               ttft_ms, latency_ms, cost_usd
        FROM requests
        WHERE conv_id = ?
        ORDER BY step_idx DESC
        LIMIT ?
        """,
        (conv_id, limit),
    ).fetchall()
    cache_con.close()
    rows.reverse()
    return [
        {
            "step_idx": r[0],
            "created_at": round(r[1]),
            "model": r[2],
            "input_tokens": r[3],
            "output_tokens": r[4],
            "thinking_tokens": r[5],
            "response_tokens": r[6],
            "cache_read_tokens": r[7],
            "ttft_ms": r[8],
            "latency_ms": r[9],
            "cost_usd": None if conv_id.startswith("codex:") else round(r[10], 5),
        }
        for r in rows
    ]


def export_static_html(out_path: Path = DEFAULT_HTML_OUT) -> Path:
    payload = build_dashboard_payload(do_sync=True)
    html = render_dashboard_html(payload)
    out_path.write_text(html, encoding="utf-8")
    return out_path


# --- Loopback-only HTTP Server (127.0.0.1) ---

class _LocalDashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return  # silent loopback server

    def _send_json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local_request(self) -> bool:
        host = self.headers.get("Host", "").lower()
        port = self.server.server_port
        origin = self.headers.get("Origin")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (
            origin is not None and origin != f"http://{host}"
        ) or (self.command == "POST" and not origin):
            self.send_error(403)
            return False
        return True

    def do_GET(self) -> None:
        if not self._local_request():
            return
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path in ("/", "/index.html"):
            payload = build_dashboard_payload(do_sync=True)
            self._send_html(render_dashboard_html(payload))
        elif parsed.path == "/api/dashboard":
            do_sync = qs.get("sync", ["1"])[0] != "0"
            self._send_json(build_dashboard_payload(do_sync=do_sync))
        elif parsed.path == "/api/session":
            cid = qs.get("conv_id", [""])[0]
            self._send_json({"conv_id": cid, "requests": get_session_requests(cid)})
        elif parsed.path == "/api/health":
            self._send_json({"ok": True, "mode": "local_readonly"})
        else:
            self._send_json({"error": "not_found"}, status=404)

    def do_POST(self) -> None:
        if not self._local_request():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/export":
            out = export_static_html()
            self._send_json({"ok": True, "path": str(out)})
        else:
            self._send_json({"error": "not_found"}, status=404)


def serve_loopback(port: int = DEFAULT_PORT, open_browser: bool = False) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), _LocalDashboardHandler)
    url = f"http://127.0.0.1:{port}"
    print(f"[T3 Local Usage] 纯本地只读看板已启动 (仅监听本机回环，0 外网请求): {url}", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def print_cli_summary() -> None:
    data = build_dashboard_payload(do_sync=True)
    meta = data["meta"]
    print(f"=== 流量明细 ({meta['generated_at']}, 同步耗时 {meta['sync_ms']}ms) ===")
    for rk, label in [("1", "今日"), ("7", "近 7 天"), ("0", "全部累计")]:
        print(f"\n【{label}】")
        amap = {a["instance_id"]: a for a in data["ranges"][rk]["accounts"]}
        for acc in data["accounts"]:
            if not acc["is_active"] and rk != "0":
                continue
            st = amap.get(acc["instance_id"], {})
            if not st.get("req_count") and not acc["is_active"]:
                continue
            tot = (st.get("input_tokens", 0) or 0) + (st.get("cache_read_tokens", 0) or 0) + (st.get("output_tokens", 0) or 0)
            cpct = (
                round(st["cache_read_tokens"] / (st["input_tokens"] + st["cache_read_tokens"]) * 100, 1)
                if (st.get("input_tokens", 0) + st.get("cache_read_tokens", 0)) > 0
                else 0.0
            )
            tps = (
                round(st["stream_out_tokens"] / (st["stream_gen_ms"] / 1000.0), 1)
                if st.get("stream_gen_ms", 0) >= 100
                else 0.0
            )
            q = acc.get("quota") or {}
            q_str = f"5h:{q.get('gemini_5h', '--')}% / 周:{q.get('gemini_weekly', '--')}%"
            if acc.get("provider") == "Codex":
                print(f"  GPT · Codex ({acc['instance_id']}) | 会话:{st.get('session_count', 0)} | 请求:{st.get('req_count', 0)} | 总Token:{tot:,} (缓存率 {cpct}%)")
                continue
            tag = "在用" if acc["is_active"] else "历史"
            print(
                f"  [{tag}] {acc['display_name']} ({acc.get('email') or acc['instance_id']}"
                f"{' :' + acc['proxy_port'] if acc.get('proxy_port') else ''}) | 配额 {q_str}\n"
                f"       会话:{st.get('session_count', 0):3d} | 请求:{st.get('req_count', 0):4d} | "
                f"总Token:{tot/1e6:7.2f}M (缓存率 {cpct:4.1f}%) | "
                f"P50 TTFT:{st.get('p50_ttft_ms', 0)/1000:4.1f}s | 流式速度:{tps:5.1f} tok/s | "
                f"等价:${st.get('cost_usd', 0):6.2f}"
            )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="T3 Antigravity Pure-Local Multi-Account Usage Monitor")
    ap.add_argument("--ipc", type=str, help="JSON IPC request payload for T3 native panel")
    ap.add_argument("--json", action="store_true", help="Output full dashboard JSON to stdout")
    ap.add_argument("--no-sync", action="store_true", help="Skip incremental scan before dumping JSON")
    ap.add_argument("--export-html", nargs="?", const=str(DEFAULT_HTML_OUT), help="Export standalone offline HTML")
    ap.add_argument("--render-html", action="store_true", help="Print full self-contained HTML to stdout")
    ap.add_argument("--serve", action="store_true", help="Start loopback-only HTTP dashboard on 127.0.0.1")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="Loopback port (default 18791)")
    ap.add_argument("--open", action="store_true", help="Open browser when starting --serve")
    args = ap.parse_args()

    if args.ipc:
        req = json.loads(args.ipc)
        act = req.get("action", "dashboard")
        if act == "dashboard":
            out = build_dashboard_payload(do_sync=bool(req.get("sync", True)))
        elif act == "session_requests":
            cid = str(req.get("conv_id") or "")
            out = {"conv_id": cid, "requests": get_session_requests(cid)}
        elif act == "export_html":
            p = export_static_html()
            out = {"ok": True, "path": str(p)}
        elif act == "render_html":
            payload = build_dashboard_payload(do_sync=bool(req.get("sync", True)))
            out = {"ok": True, "html": render_dashboard_html(payload), "meta": payload["meta"]}
        else:
            out = {"error": f"unknown action: {act}"}
        sys.stdout.write(json.dumps(out, ensure_ascii=False))
        return

    if args.json:
        sys.stdout.write(json.dumps(build_dashboard_payload(do_sync=not args.no_sync), ensure_ascii=False))
        return

    if args.render_html:
        payload = build_dashboard_payload(do_sync=not args.no_sync)
        sys.stdout.write(render_dashboard_html(payload))
        return

    if args.export_html:
        p = export_static_html(Path(args.export_html))
        print(f"已导出单文件离线看板: {p}")
        return

    if args.serve:
        serve_loopback(port=args.port, open_browser=args.open)
        return

    print_cli_summary()


if __name__ == "__main__":
    main()
