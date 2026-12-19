"""Local Codex rollout adapter. No prompt text or account identifiers in the cache."""
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path


def parse_rollout(path, native_id):
    records, legacy = {}, {}
    model = "Codex (未知模型)"
    with path.open("rb") as stream:
        for index, line in enumerate(stream):
            # Skip tool outputs and messages without decoding their contents.
            if not any(key in line[:256] for key in (b'turn_context', b'token_usage_record', b'event_msg')):
                continue
            try:
                row = json.loads(line)
                p = row["payload"]
                kind = row["type"]
                if kind == "turn_context":
                    model = p.get("model") or model
                    continue
                if kind == "token_usage_record":
                    if p.get("thread_id") and p["thread_id"] != native_id:
                        continue
                    bucket = records
                    key = p.get("response_id") or str(index)
                    usage = p["usage"]
                elif kind == "event_msg" and p.get("type") == "token_count":
                    info = p.get("info") or {}
                    usage = info["last_token_usage"]
                    total = info.get("total_token_usage") or {}
                    key = str(total.get("total_tokens", index))
                    bucket = legacy
                else:
                    continue
                ts = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
                inp = max(0, int(usage["input_tokens"]))
                cached = min(inp, max(0, int(usage.get("cached_input_tokens") or 0)))
                out = max(0, int(usage["output_tokens"]))
                think = min(out, max(0, int(usage.get("reasoning_output_tokens") or 0)))
                if inp + out:
                    bucket.setdefault(key, (ts, model, inp-cached, out, think, out-think, cached))
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                continue
    return records or legacy


def sync_codex(db, home=None):
    root = Path(home or os.environ.get("CODEX_HOME") or Path.home()/".codex")
    seen = set()
    changed = 0
    for folder in ("sessions", "archived_sessions"):
        for path in (root/folder).rglob("rollout-*.jsonl"):
            native = path.stem[-36:]
            cid = "codex:" + native
            if cid in seen:
                continue
            try:
                stat = path.stat()
                sig = (stat.st_mtime_ns, stat.st_size)
                old = db.execute("SELECT jsonl_mtime_ns,jsonl_size FROM synced_convs WHERE conv_id=?", (cid,)).fetchone()
                seen.add(cid)
                if old and tuple(old) == sig:
                    continue
                rows = parse_rollout(path, native)
            except OSError:
                continue
            db.execute("DELETE FROM requests WHERE conv_id=?", (cid,))
            for step, (key, values) in enumerate(rows.items(), 1):
                rid = cid + ":" + hashlib.sha256(key.encode()).hexdigest()
                db.execute("""INSERT INTO requests
                    (req_id,conv_id,dir_hash,step_idx,created_at,model,input_tokens,output_tokens,
                     thinking_tokens,response_tokens,cache_read_tokens,cache_creation_tokens,
                     ttft_ms,latency_ms,gen_ms,cost_usd,cache_saved_usd)
                     VALUES (?,?,'codex',?,?,?,?,?,?,?,?,0,0,0,0,0,0)""", (rid,cid,step,*values))
            db.execute("""INSERT OR REPLACE INTO synced_convs VALUES
                (?, 'codex', 0, 0, ?, ?, ?, strftime('%s','now'))""",
                (cid,*sig,"Codex · " + path.stem[8:27]))
            changed += 1
    return len(seen), changed
