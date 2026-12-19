#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
T3 Code (Beta) Native Panel One-Click ASAR Injector & Restorer.
- Safely patches ONLY `resources/app.asar` (20.8 MB, 2 fixed entry files: `boot.cjs` & `preload.cjs`).
- Does NOT depend on any Vite hashed chunk filenames — survives version changes cleanly!
- Creates versioned pristine backup `app.asar.orig.<version>-<hash>.bak` before modifying anything.
- Recomputes SHA-256 block integrity metadata for full `@electron/asar` spec compliance.
- Supports:
    --status         Check current T3 version & patch status
    --dry-run-test   Full sandbox test on a temp copy of app.asar (patch + node --check + restore hash check)
    --apply          Apply patch (optionally with --restart-t3 to gracefully close & reopen T3)
    --restore        Restore pristine official app.asar from backup
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
USAGE_SCRIPT = THIS_DIR / "agy_local_usage.py"
_META_DIR = Path(os.environ.get("T3_AGY_CACHE_DIR") or (Path.home() / ".t3-agy-local-usage"))
_META_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_META_FILE = _META_DIR / "t3_patch_backup_meta.json"

def _discover_t3_install() -> tuple[Path, Path]:
    """Auto-discover T3 Code (Stable / Beta / Nightly) across Windows, macOS, and Linux."""
    env_asar = os.environ.get("T3_APP_ASAR")
    if env_asar:
        p = Path(env_asar)
        return p.parent.parent / "T3 Code (Beta).exe", p

    if sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        for folder, exe_names in [
            ("t3code", ["T3 Code (Beta).exe", "T3 Code.exe", "T3 Code (Nightly).exe"]),
            ("T3 Code", ["T3 Code.exe", "T3 Code (Beta).exe"]),
        ]:
            base = local_app / "Programs" / folder
            asar = base / "resources" / "app.asar"
            if asar.exists():
                for en in exe_names:
                    if (base / en).exists():
                        return base / en, asar
                return base / exe_names[0], asar
        fallback_base = local_app / "Programs" / "t3code"
        return fallback_base / "T3 Code (Beta).exe", fallback_base / "resources" / "app.asar"

    if sys.platform == "darwin":
        for app_name in ["T3 Code (Beta).app", "T3 Code.app", "T3 Code (Nightly).app"]:
            for root in [Path("/Applications"), Path.home() / "Applications"]:
                app_dir = root / app_name
                asar = app_dir / "Contents" / "Resources" / "app.asar"
                exe = app_dir / "Contents" / "MacOS" / app_name.replace(".app", "")
                if asar.exists():
                    return exe, asar
        app_dir = Path("/Applications/T3 Code (Beta).app")
        return app_dir / "Contents" / "MacOS" / "T3 Code (Beta)", app_dir / "Contents" / "Resources" / "app.asar"

    # Linux common locations
    for base in [Path("/opt/T3 Code (Beta)"), Path("/opt/t3code"), Path("/usr/lib/t3code")]:
        asar = base / "resources" / "app.asar"
        if asar.exists():
            return base / "t3code", asar
    return Path("/opt/t3code/t3code"), Path("/opt/t3code/resources/app.asar")


T3_EXE, T3_APP_ASAR = _discover_t3_install()

PATCH_START = "/* __T3_LOCAL_USAGE_PATCH_V1_START__ */"
PATCH_END = "/* __T3_LOCAL_USAGE_PATCH_V1_END__ */"

ASAR_BLOCK_SIZE = 4 * 1024 * 1024  # 4 MB standard Electron ASAR integrity block size


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def compute_asar_integrity(data: bytes) -> dict:
    blocks = []
    if len(data) == 0:
        blocks.append(sha256_hex(b""))
    else:
        for off in range(0, len(data), ASAR_BLOCK_SIZE):
            blocks.append(sha256_hex(data[off : off + ASAR_BLOCK_SIZE]))
    return {
        "algorithm": "SHA256",
        "hash": sha256_hex(data),
        "blockSize": ASAR_BLOCK_SIZE,
        "blocks": blocks,
    }


# --- Pure-Python Chromium Pickle ASAR Reader / Writer ---

def read_asar(asar_path: Path) -> tuple[dict, bytes, int]:
    raw = asar_path.read_bytes()
    p0, p1, p2, p3 = struct.unpack("<IIII", raw[:16])
    if p0 != 4:
        raise ValueError(f"Unexpected ASAR pickle header p0={p0}")
    header_json = raw[16 : 16 + p3].decode("utf-8")
    tree = json.loads(header_json)
    data_offset = 8 + p1
    payload = raw[data_offset:]
    return tree, payload, data_offset


def get_asar_file_bytes(tree: dict, payload: bytes, rel_path: str) -> bytes:
    node = tree
    for part in rel_path.split("/"):
        node = node["files"][part]
    off = int(node["offset"])
    sz = int(node["size"])
    return payload[off : off + sz]


def build_modified_asar(tree: dict, orig_payload: bytes, replacements: dict[str, bytes]) -> bytes:
    """Rebuild ASAR archive replacing specified relative paths with new byte contents."""
    new_tree = json.loads(json.dumps(tree))
    chunks: list[bytes] = []
    cursor = 0

    def walk_and_pack(node: dict, prefix: str = "") -> None:
        nonlocal cursor
        files = node.get("files")
        if not isinstance(files, dict):
            return
        for name, child in files.items():
            cur_path = f"{prefix}/{name}" if prefix else name
            if "files" in child:
                walk_and_pack(child, cur_path)
            elif child.get("unpacked") or "link" in child:
                # Unpacked files & symlinks have no bytes inside the ASAR payload
                continue
            else:
                if cur_path in replacements:
                    fdata = replacements[cur_path]
                    child["size"] = len(fdata)
                    child["offset"] = str(cursor)
                    child["integrity"] = compute_asar_integrity(fdata)
                else:
                    old_off = int(child["offset"])
                    old_sz = int(child["size"])
                    fdata = orig_payload[old_off : old_off + old_sz]
                    child["offset"] = str(cursor)
                chunks.append(fdata)
                cursor += len(fdata)

    walk_and_pack(new_tree)

    header_bytes = json.dumps(new_tree, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    p3 = len(header_bytes)
    pad_len = (4 - (p3 % 4)) % 4
    aligned_len = p3 + pad_len
    p2 = aligned_len + 4
    p1 = aligned_len + 8
    p0 = 4
    pickle_hdr = struct.pack("<IIII", p0, p1, p2, p3) + header_bytes + (b"\x00" * pad_len)
    return pickle_hdr + b"".join(chunks)


def strip_existing_patch(src: str) -> str:
    if PATCH_START not in src:
        return src
    s_idx = src.index(PATCH_START)
    e_idx = src.index(PATCH_END) + len(PATCH_END)
    cleaned = src[:s_idx].rstrip() + "\n" + src[e_idx:].lstrip("\n")
    return cleaned


def build_boot_patch() -> str:
    py_exe = Path(sys.executable).as_posix()
    script_path = USAGE_SCRIPT.as_posix()
    return f"""
{PATCH_START}
;(function setupT3LocalUsageMainBridge() {{
  try {{
    const electron = require("electron");
    const {{ execFile }} = require("node:child_process");
    const fs = require("node:fs");
    if (!electron || !electron.ipcMain) return;

    const PREFERRED_PY = {json.dumps(py_exe)};
    const USAGE_SCRIPT = {json.dumps(script_path)};

    function resolvePython() {{
      if (PREFERRED_PY && fs.existsSync(PREFERRED_PY)) return PREFERRED_PY;
      return "python";
    }}

    function runUsageIpc(reqPayload) {{
      return new Promise((resolve, reject) => {{
        if (!fs.existsSync(USAGE_SCRIPT)) {{
          return reject(new Error("未找到本地统计脚本: " + USAGE_SCRIPT));
        }}
        const py = resolvePython();
        const argJson = JSON.stringify(reqPayload || {{ action: "dashboard", sync: true }});
        execFile(
          py,
          ["-X", "utf8", USAGE_SCRIPT, "--ipc", argJson],
          {{ windowsHide: true, maxBuffer: 64 * 1024 * 1024, timeout: 45000 }},
          (err, stdout, stderr) => {{
            if (err) {{
              return reject(new Error((stderr || err.message || String(err)).trim()));
            }}
            try {{
              resolve(JSON.parse(stdout));
            }} catch (parseErr) {{
              reject(new Error("解析统计 JSON 失败: " + parseErr.message));
            }}
          }}
        );
      }});
    }}

    electron.ipcMain.removeHandler("t3:local-usage:invoke");
    electron.ipcMain.handle("t3:local-usage:invoke", async (_event, payload) => {{
      return await runUsageIpc(payload);
    }});

    electron.ipcMain.removeHandler("t3:local-usage:open-browser");
    electron.ipcMain.handle("t3:local-usage:open-browser", async () => {{
      const res = await runUsageIpc({{ action: "export_html" }});
      if (res && res.path && electron.shell) {{
        await electron.shell.openPath(res.path);
      }}
      return res;
    }});
  }} catch (_err) {{
    // Never block T3 boot on plugin error
  }}
}})();
{PATCH_END}
"""


def build_preload_patch() -> str:
    return f"""
{PATCH_START}
;(function setupT3LocalUsagePreloadUI() {{
  try {{
    const electron = require("electron");
    if (!electron || !electron.ipcRenderer || !electron.contextBridge) return;

    const invokeMain = (payload) => electron.ipcRenderer.invoke("t3:local-usage:invoke", payload);
    const openInBrowser = () => electron.ipcRenderer.invoke("t3:local-usage:open-browser");

    try {{
      electron.contextBridge.exposeInMainWorld("t3LocalUsage", {{
        query: (payload) => invokeMain(payload),
        openBrowser: () => openInBrowser()
      }});
    }} catch (_) {{}}

    function detectTheme() {{
      try {{
        const htmlCls = document.documentElement.className || "";
        const dataTheme = document.documentElement.getAttribute("data-theme") || "";
        if (/light/i.test(htmlCls) || /light/i.test(dataTheme)) return "light";
        if (/dark/i.test(htmlCls) || /dark/i.test(dataTheme)) return "dark";
        const bg = getComputedStyle(document.body || document.documentElement).backgroundColor || "";
        const m = bg.match(/\\d+/g);
        if (m && m.length >= 3) {{
          const lum = (0.299 * Number(m[0]) + 0.587 * Number(m[1]) + 0.114 * Number(m[2]));
          return lum > 150 ? "light" : "dark";
        }}
      }} catch (_) {{}}
      return "dark";
    }}

    let modalOverlay = null;
    let isOpening = false;

    async function openUsageModal() {{
      if (modalOverlay) {{
        closeUsageModal();
        return;
      }}
      if (isOpening) return;
      isOpening = true;

      const theme = detectTheme();
      const isLight = theme === "light";

      const overlay = document.createElement("div");
      overlay.id = "t3-local-usage-modal-overlay";
      overlay.style.cssText = [
        "position:fixed",
        "inset:0",
        "z-index:2147483600",
        "background:rgba(0,0,0,0.58)",
        "backdrop-filter:blur(5px)",
        "display:flex",
        "align-items:center",
        "justify-content:center",
        "padding:18px 22px"
      ].join(";");

      const card = document.createElement("div");
      card.style.cssText = [
        "width:min(1440px, 100%)",
        "height:min(900px, 100%)",
        "background:" + (isLight ? "#f4f6fa" : "#0d0f14"),
        "color:" + (isLight ? "#0f172a" : "#e8ecf4"),
        "border:1px solid " + (isLight ? "rgba(15,23,42,0.16)" : "rgba(255,255,255,0.14)"),
        "border-radius:12px",
        "box-shadow:0 22px 60px rgba(0,0,0,0.55)",
        "display:flex",
        "flex-direction:column",
        "overflow:hidden"
      ].join(";");

      const hdr = document.createElement("div");
      hdr.style.cssText = [
        "height:38px",
        "padding:0 14px",
        "display:flex",
        "align-items:center",
        "justify-content:space-between",
        "border-bottom:1px solid " + (isLight ? "rgba(15,23,42,0.09)" : "rgba(255,255,255,0.08)"),
        "background:" + (isLight ? "#ffffff" : "#151821"),
        "font-size:12px",
        "user-select:none",
        "flex:none"
      ].join(";");

      const leftTitle = document.createElement("div");
      leftTitle.style.cssText = "display:flex;align-items:center;gap:8px;font-weight:600;";
      leftTitle.innerHTML = '<span>⚡ 流量明细</span><span style="font-weight:400;opacity:0.65;font-size:11px">纯本地只读扫描 · 0 外网请求 · Alt+U 快捷开关</span>';

      const rightBtns = document.createElement("div");
      rightBtns.style.cssText = "display:flex;align-items:center;gap:8px;";

      const extBtn = document.createElement("button");
      extBtn.textContent = "↗ 独立浏览器打开";
      extBtn.style.cssText = [
        "border:1px solid " + (isLight ? "rgba(15,23,42,0.15)" : "rgba(255,255,255,0.14)"),
        "background:transparent",
        "color:inherit",
        "border-radius:6px",
        "padding:3px 9px",
        "font-size:11.5px",
        "cursor:pointer"
      ].join(";");
      extBtn.onclick = async () => {{
        extBtn.textContent = "⏳ 打开中...";
        try {{ await openInBrowser(); }} catch (_) {{}}
        extBtn.textContent = "↗ 独立浏览器打开";
      }};

      const closeBtn = document.createElement("button");
      closeBtn.textContent = "关闭 (Esc) ✕";
      closeBtn.style.cssText = extBtn.style.cssText;
      closeBtn.onclick = () => closeUsageModal();

      rightBtns.appendChild(extBtn);
      rightBtns.appendChild(closeBtn);
      hdr.appendChild(leftTitle);
      hdr.appendChild(rightBtns);

      const bodyBox = document.createElement("div");
      bodyBox.style.cssText = "flex:1;position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;";
      bodyBox.innerHTML = '<div style="font-size:13px;opacity:0.75">⏳ 正在增量扫描本地 Antigravity 会话与 Cockpit 配额库...</div>';

      card.appendChild(hdr);
      card.appendChild(bodyBox);
      overlay.appendChild(card);
      overlay.addEventListener("click", (ev) => {{
        if (ev.target === overlay) closeUsageModal();
      }});

      document.body.appendChild(overlay);
      modalOverlay = overlay;
      isOpening = false;

      try {{
        const res = await invokeMain({{ action: "render_html", sync: true }});
        if (!modalOverlay) return;
        if (res && res.html) {{
          const iframe = document.createElement("iframe");
          iframe.style.cssText = "width:100%;height:100%;border:0;display:block;";
          let htmlStr = res.html.replace(
            'document.documentElement.setAttribute("data-theme", themeParam || "auto");',
            'document.documentElement.setAttribute("data-theme", ' + JSON.stringify(theme) + ');'
          );
          bodyBox.innerHTML = "";
          bodyBox.appendChild(iframe);
          iframe.srcdoc = htmlStr;
        }} else {{
          bodyBox.innerHTML = '<div style="color:#f43f5e;padding:20px">读取失败: 未返回有效页面</div>';
        }}
      }} catch (err) {{
        if (modalOverlay) {{
          bodyBox.innerHTML = '<div style="color:#f43f5e;padding:24px;max-width:620px;white-space:pre-wrap">本地扫描执行出错:\\n' +
            String(err && err.message ? err.message : err) + '</div>';
        }}
      }}
    }}

    function closeUsageModal() {{
      if (modalOverlay && modalOverlay.parentNode) {{
        modalOverlay.parentNode.removeChild(modalOverlay);
      }}
      modalOverlay = null;
      isOpening = false;
    }}

    function mountEntryButtons() {{
      if (!document.body) return;

      // 1. Draggable pill with viewport-relative placement
      if (!document.getElementById("t3-local-usage-pill")) {{
        const wrap = document.createElement("div");
        wrap.id = "t3-local-usage-pill";
        const collapsed = localStorage.getItem("t3_local_usage_pill_min") === "1";
        wrap.style.cssText = [
          "position:fixed",
          "right:12px",
          "top:48%", "touch-action:none", "user-select:none", "white-space:nowrap",
          "z-index:2147483000",
          "display:inline-flex",
          "align-items:center",
          "gap:2px",
          "border-radius:999px",
          "background:rgba(24,28,39,0.86)",
          "color:#e8ecf4",
          "border:1px solid rgba(255,255,255,0.15)",
          "box-shadow:0 4px 14px rgba(0,0,0,0.28)",
          "backdrop-filter:blur(8px)",
          "font-size:11.5px",
          "padding:2px"
        ].join(";");

        const mainBtn = document.createElement("button");
        mainBtn.style.cssText = "border:0;background:transparent;color:inherit;cursor:pointer;padding:3px 8px;border-radius:999px;font-size:11.5px;font-weight:500;display:inline-flex;align-items:center;gap:4px;";
        const toggleBtn = document.createElement("button");
        toggleBtn.style.cssText = "border:0;background:transparent;color:rgba(232,236,244,0.6);cursor:pointer;padding:2px 5px;border-radius:999px;font-size:10px;";

        function syncPillState(isMin) {{
          if (isMin) {{
            mainBtn.textContent = "⚡";
            mainBtn.title = "流量明细 (Alt+U)";
            toggleBtn.textContent = "›";
            toggleBtn.title = "展开标签";
          }} else {{
            mainBtn.textContent = "⚡ 流量明细";
            mainBtn.title = "打开本地流量明细 / TTFT / 会话耗时排行 (快捷键 Alt+U)";
            toggleBtn.textContent = "‹";
            toggleBtn.title = "收起为小图标";
          }}
        }}
        syncPillState(collapsed);

        mainBtn.onclick = () => openUsageModal();
        toggleBtn.onclick = (e) => {{
          e.stopPropagation();
          const cur = localStorage.getItem("t3_local_usage_pill_min") === "1";
          localStorage.setItem("t3_local_usage_pill_min", cur ? "0" : "1");
          syncPillState(!cur);
        }};

        wrap.appendChild(mainBtn);
        wrap.appendChild(toggleBtn);
        document.body.appendChild(wrap);
        const key = "t3_usage_position_v2";
        let pos = null, drag = null, suppress = false;
        try {{ pos = JSON.parse(localStorage.getItem(key)); }} catch {{}}
        function place() {{
          const w = Math.max(0, innerWidth - wrap.offsetWidth - 16);
          const h = Math.max(0, innerHeight - wrap.offsetHeight - 16);
          wrap.style.right = "auto";
          wrap.style.left = 8 + w * (pos?.x ?? 1) + "px";
          wrap.style.top = 8 + h * (pos?.y ?? 0.48) + "px";
        }}
        mainBtn.title += " · 拖动移位，右键复位";
        wrap.onpointerdown = e => {{
          if (!e.isPrimary || e.button !== 0) return;
          suppress = false;
          drag = {{id:e.pointerId, x:e.clientX, y:e.clientY, l:wrap.offsetLeft, t:wrap.offsetTop}};
          e.target.setPointerCapture(e.pointerId);
        }};
        wrap.onpointermove = e => {{
          if (!drag || e.pointerId !== drag.id) return;
          const dx=e.clientX-drag.x, dy=e.clientY-drag.y;
          if (!suppress && Math.hypot(dx,dy)<5) return;
          suppress = true;
          const ratio = (v,size) => Math.max(0,Math.min(1,(v-8)/Math.max(1,size-16)));
          pos = {{x:ratio(drag.l+dx,innerWidth-wrap.offsetWidth), y:ratio(drag.t+dy,innerHeight-wrap.offsetHeight)}};
          place();
        }};
        wrap.onpointerup = wrap.onpointercancel = wrap.onlostpointercapture = e => {{
          if (drag?.id !== e.pointerId) return;
          drag = null;
          if (suppress) localStorage.setItem(key, JSON.stringify(pos));
        }};
        wrap.addEventListener("click", e => {{
          if (suppress && e.detail) {{ e.preventDefault(); e.stopImmediatePropagation(); }}
          suppress = false;
        }}, true);
        wrap.oncontextmenu = e => {{ e.preventDefault(); pos=null; localStorage.removeItem(key); place(); }};
        window.addEventListener("resize", place);
        new ResizeObserver(place).observe(wrap);
        place();
      }}

      // 2. Inject inline button directly inside T3's native Usage page (Ctrl+U) header!
      const buttons = document.querySelectorAll("button");
      for (let i = 0; i < buttons.length; i++) {{
        const b = buttons[i];
        const txt = ((b.textContent || "") + " " + (b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "")).trim();
        if (/Refresh usage|Refresh limits|刷新用量|刷新限额/i.test(txt) && b.parentElement) {{
          if (!b.parentElement.querySelector(".t3-local-usage-inline-btn")) {{
            const ib = document.createElement("button");
            ib.className = "t3-local-usage-inline-btn";
            ib.type = "button";
            ib.textContent = "⚡ 流量明细";
            ib.title = "查看本地流量明细、会话排行、首字延迟 TTFT 与流式速度 (Alt+U)";
            ib.style.cssText = [
              "border:1px solid rgba(79,140,255,0.45)",
              "background:rgba(79,140,255,0.14)",
              "color:#4f8cff",
              "border-radius:6px",
              "height:28px",
              "padding:0 10px",
              "font-size:12px",
              "font-weight:500",
              "cursor:pointer",
              "display:inline-flex",
              "align-items:center",
              "gap:5px",
              "margin-right:6px"
            ].join(";");
            ib.onclick = (ev) => {{
              ev.preventDefault();
              ev.stopPropagation();
              openUsageModal();
            }};
            b.parentElement.insertBefore(ib, b);
          }}
        }}
      }}
    }}

    window.addEventListener("keydown", (ev) => {{
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey && (ev.key === "u" || ev.key === "U" || ev.code === "KeyU")) {{
        ev.preventDefault();
        openUsageModal();
      }} else if (ev.key === "Escape" && modalOverlay) {{
        ev.preventDefault();
        closeUsageModal();
      }}
    }}, true);

    const startUI = () => {{
      mountEntryButtons();
      const obs = new MutationObserver(() => mountEntryButtons());
      obs.observe(document.body, {{ childList: true, subtree: true }});
    }};

    if (document.readyState === "loading") {{
      window.addEventListener("DOMContentLoaded", startUI, {{ once: true }});
    }} else {{
      startUI();
    }}
  }} catch (_err) {{}}
}})();
{PATCH_END}
"""


def inspect_asar_status(asar_path: Path) -> dict:
    tree, payload, _ = read_asar(asar_path)
    pkg = json.loads(get_asar_file_bytes(tree, payload, "package.json").decode("utf-8"))
    boot_src = get_asar_file_bytes(tree, payload, "apps/desktop/dist-electron/boot.cjs").decode("utf-8", errors="replace")
    preload_src = get_asar_file_bytes(tree, payload, "apps/desktop/dist-electron/preload.cjs").decode("utf-8", errors="replace")
    version_tag = f"{pkg.get('version', 'unknown')}-{pkg.get('t3codeCommitHash', 'unknown')}"
    is_patched = (PATCH_START in boot_src) and (PATCH_START in preload_src)
    backup_path = asar_path.parent / f"app.asar.orig.{version_tag}.bak"
    return {
        "asar_path": str(asar_path),
        "version": pkg.get("version"),
        "commit": pkg.get("t3codeCommitHash"),
        "version_tag": version_tag,
        "is_patched": is_patched,
        "backup_path": str(backup_path),
        "backup_exists": backup_path.exists(),
    }


def is_t3_running() -> bool:
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq T3 Code (Beta).exe", "/NH"],
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
        ).decode("gbk", errors="ignore")
        return "T3 Code (Beta).exe" in out
    except Exception:
        return False


def stop_t3_gracefully(timeout_sec: float = 12.0) -> bool:
    if not is_t3_running():
        return True
    subprocess.run(
        ["taskkill", "/IM", "T3 Code (Beta).exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if not is_t3_running():
            time.sleep(0.4)
            return True
        time.sleep(0.3)
    return not is_t3_running()


def apply_patch_to_asar(asar_path: Path, backup_dir: Path | None = None) -> dict:
    tree, payload, _ = read_asar(asar_path)
    pkg = json.loads(get_asar_file_bytes(tree, payload, "package.json").decode("utf-8"))
    version_tag = f"{pkg.get('version', 'unknown')}-{pkg.get('t3codeCommitHash', 'unknown')}"

    boot_rel = "apps/desktop/dist-electron/boot.cjs"
    preload_rel = "apps/desktop/dist-electron/preload.cjs"

    boot_orig = get_asar_file_bytes(tree, payload, boot_rel).decode("utf-8")
    preload_orig = get_asar_file_bytes(tree, payload, preload_rel).decode("utf-8")
    already_patched = (PATCH_START in boot_orig) or (PATCH_START in preload_orig)

    bdir = backup_dir or asar_path.parent
    bak_path = bdir / f"app.asar.orig.{version_tag}.bak"
    if not already_patched and not bak_path.exists():
        shutil.copy2(asar_path, bak_path)
        if backup_dir is None and asar_path == T3_APP_ASAR:
            BACKUP_META_FILE.write_text(
                json.dumps(
                    {
                        "version_tag": version_tag,
                        "backup_path": str(bak_path),
                        "orig_sha256": file_sha256(bak_path),
                        "backed_up_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    new_boot = strip_existing_patch(boot_orig).rstrip() + "\n" + build_boot_patch().strip() + "\n"
    new_preload = strip_existing_patch(preload_orig).rstrip() + "\n" + build_preload_patch().strip() + "\n"

    new_asar_bytes = build_modified_asar(
        tree,
        payload,
        {
            boot_rel: new_boot.encode("utf-8"),
            preload_rel: new_preload.encode("utf-8"),
        },
    )

    tmp_path = asar_path.with_suffix(".asar.patched.tmp")
    tmp_path.write_bytes(new_asar_bytes)

    # Self-verify freshly packed ASAR before replacing!
    v_tree, v_payload, _ = read_asar(tmp_path)
    assert PATCH_START in get_asar_file_bytes(v_tree, v_payload, boot_rel).decode("utf-8")
    assert PATCH_START in get_asar_file_bytes(v_tree, v_payload, preload_rel).decode("utf-8")

    os.replace(tmp_path, asar_path)
    return {
        "ok": True,
        "version_tag": version_tag,
        "backup_path": str(bak_path),
        "patched_size": len(new_asar_bytes),
    }


def restore_asar(asar_path: Path, backup_dir: Path | None = None) -> dict:
    st = inspect_asar_status(asar_path)
    bdir = backup_dir or asar_path.parent
    bak_path = bdir / f"app.asar.orig.{st['version_tag']}.bak"

    if bak_path.exists():
        tmp_path = asar_path.with_suffix(".asar.restore.tmp")
        shutil.copy2(bak_path, tmp_path)
        os.replace(tmp_path, asar_path)
        return {"ok": True, "mode": "restored_from_backup", "backup_path": str(bak_path)}

    # Fallback: strip patch markers directly if backup file was manually removed
    tree, payload, _ = read_asar(asar_path)
    boot_rel = "apps/desktop/dist-electron/boot.cjs"
    preload_rel = "apps/desktop/dist-electron/preload.cjs"
    clean_boot = strip_existing_patch(get_asar_file_bytes(tree, payload, boot_rel).decode("utf-8"))
    clean_preload = strip_existing_patch(get_asar_file_bytes(tree, payload, preload_rel).decode("utf-8"))
    clean_bytes = build_modified_asar(
        tree,
        payload,
        {
            boot_rel: clean_boot.encode("utf-8"),
            preload_rel: clean_preload.encode("utf-8"),
        },
    )
    tmp_path = asar_path.with_suffix(".asar.restore.tmp")
    tmp_path.write_bytes(clean_bytes)
    os.replace(tmp_path, asar_path)
    return {"ok": True, "mode": "stripped_markers_inline"}


def run_dry_run_test() -> None:
    print("=== 沙箱无损预检测试 (复制 app.asar 到临时目录完整验证注入 + JS语法 + 字节级还原) ===")
    if not T3_APP_ASAR.exists():
        raise FileNotFoundError(f"未找到 T3 app.asar: {T3_APP_ASAR}")

    with tempfile.TemporaryDirectory(prefix="t3_asar_test_") as td:
        tdir = Path(td)
        test_asar = tdir / "app.asar"
        shutil.copy2(T3_APP_ASAR, test_asar)
        orig_hash = file_sha256(test_asar)
        print(f"  1. 原始 app.asar SHA256: {orig_hash}")

        res = apply_patch_to_asar(test_asar, backup_dir=tdir)
        print(f"  2. 注入成功: version={res['version_tag']}, 新包大小={res['patched_size']:,} bytes")

        # Re-Apply idempotency check
        res2 = apply_patch_to_asar(test_asar, backup_dir=tdir)
        assert res2["patched_size"] == res["patched_size"], "Idempotency size mismatch!"
        print("  3. 幂等性校验通过 (重复执行不会叠加补丁或污染备份)")

        # Extract patched boot.cjs & preload.cjs and run `node --check` syntax validation!
        v_tree, v_payload, _ = read_asar(test_asar)
        boot_js = tdir / "boot.cjs"
        preload_js = tdir / "preload.cjs"
        boot_js.write_bytes(get_asar_file_bytes(v_tree, v_payload, "apps/desktop/dist-electron/boot.cjs"))
        preload_js.write_bytes(get_asar_file_bytes(v_tree, v_payload, "apps/desktop/dist-electron/preload.cjs"))

        node_bin = shutil.which("node")
        if node_bin:
            subprocess.run([node_bin, "--check", str(boot_js)], check=True)
            subprocess.run([node_bin, "--check", str(preload_js)], check=True)
            print(f"  4. Node.js 语法校验 (`node --check`) 全部通过! ({node_bin})")
        else:
            print("  4. 本机 PATH 未找到独立 node，跳过外部 node --check")

        # Verify every single non-patched file inside ASAR has 100% identical SHA-256 to original!
        o_tree, o_payload, _ = read_asar(T3_APP_ASAR)

        def collect_hashes(tr: dict, pl: bytes, pref: str = "") -> dict[str, str]:
            out = {}
            for k, v in tr.get("files", {}).items():
                cp = f"{pref}/{k}" if pref else k
                if "files" in v:
                    out.update(collect_hashes(v, pl, cp))
                elif not v.get("unpacked") and "link" not in v:
                    off, sz = int(v["offset"]), int(v["size"])
                    out[cp] = sha256_hex(pl[off : off + sz])
            return out

        oh = collect_hashes(o_tree, o_payload)
        nh = collect_hashes(v_tree, v_payload)
        assert set(oh.keys()) == set(nh.keys()), "ASAR file tree keys changed!"
        unchanged_cnt = 0
        for k in oh:
            if k not in ("apps/desktop/dist-electron/boot.cjs", "apps/desktop/dist-electron/preload.cjs"):
                assert oh[k] == nh[k], f"Unexpected byte change in {k}!"
                unchanged_cnt += 1
        print(f"  5. 包内其余 {unchanged_cnt} 个文件逐字节 SHA256 比对 100% 一致!")

        # Restore test
        restore_asar(test_asar, backup_dir=tdir)
        restored_hash = file_sha256(test_asar)
        assert restored_hash == orig_hash, "Restored SHA256 mismatch!"
        print(f"  6. 一键还原测试通过: 还原后 SHA256 与原包 100% 一致 ({restored_hash[:16]}...)")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="T3 Code Native Usage Panel Injector & Restorer")
    ap.add_argument("--status", action="store_true", help="Show current T3 version and patch status")
    ap.add_argument("--dry-run-test", action="store_true", help="Run full non-destructive sandbox verification")
    ap.add_argument("--apply", action="store_true", help="Inject native local usage panel into T3 app.asar")
    ap.add_argument("--restore", action="store_true", help="Restore official pristine T3 app.asar")
    ap.add_argument("--restart-t3", action="store_true", help="Automatically close T3 before patching and reopen after")
    args = ap.parse_args()

    if args.dry_run_test:
        run_dry_run_test()
        return

    if not T3_APP_ASAR.exists():
        print(f"[错误] 未找到 T3 安装包文件: {T3_APP_ASAR}")
        sys.exit(1)

    if args.status or not (args.apply or args.restore):
        st = inspect_asar_status(T3_APP_ASAR)
        print(f"T3 Code 版本 : {st['version']} (commit {st['commit']})")
        print(f"ASAR 路径    : {st['asar_path']}")
        print(f"当前注入状态 : {'✅ 已注入流量明细面板' if st['is_patched'] else '⚪ 官方原版 (未注入)'}")
        print(f"原版备份文件 : {st['backup_path']} ({'已存在' if st['backup_exists'] else '首次注入时自动创建'})")
        print(f"T3 运行状态  : {'运行中' if is_t3_running() else '未运行'}")
        return

    was_running = is_t3_running()
    if was_running:
        if not args.restart_t3:
            print("[提示] 检测到 T3 Code 正在运行，Windows 锁定了 app.asar。")
            print("       请关闭 T3 Code 后重试，或使用 `--restart-t3` / 双击 `一键注入T3原生面板.bat` 自动重启并注入。")
            sys.exit(2)
        print("正在优雅关闭 T3 Code (Beta)...")
        if not stop_t3_gracefully():
            print("[错误] 无法关闭正在运行的 T3 Code 进程，请手动退出 T3 Code 后再试。")
            sys.exit(3)

    if args.apply:
        res = apply_patch_to_asar(T3_APP_ASAR)
        print(f"✅ 注入完成! 版本={res['version_tag']}, 原版备份={res['backup_path']}")
    elif args.restore:
        res = restore_asar(T3_APP_ASAR)
        print(f"✅ 已还原 T3 官方原版! ({res['mode']})")

    if was_running and args.restart_t3 and T3_EXE.exists():
        print("正在重新启动 T3 Code (Beta)...")
        subprocess.Popen([str(T3_EXE)], close_fds=True)


if __name__ == "__main__":
    main()
