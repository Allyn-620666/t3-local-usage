# -*- coding: utf-8 -*-
"""
Self-contained offline HTML/CSS/JS dashboard UI for T3 Antigravity Local Usage Monitor.
100% local inline CSS/JS/SVG — ZERO external network/CDN/font requests.
Works in 3 modes:
1. Embedded inside T3 Code via Electron IPC (`window.t3LocalUsage.query(...)`)
2. Served locally via loopback HTTP (`http://127.0.0.1:18791`)
3. Standalone offline single-file HTML export (`window.__INITIAL_DATA__` baked in)
"""

from __future__ import annotations
import json


DASHBOARD_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>流量明细</title>
<style>
  :root {
    --bg: #0d0f14;
    --bg-elev: #151821;
    --bg-card: #181c27;
    --bg-hover: #202636;
    --border: rgba(255, 255, 255, 0.08);
    --border-strong: rgba(255, 255, 255, 0.16);
    --fg: #e8ecf4;
    --fg-muted: #8e98ad;
    --fg-subtle: #646e82;
    --accent: #4f8cff;
    --accent-soft: rgba(79, 140, 255, 0.14);
    --green: #2dd4bf;
    --green-soft: rgba(45, 212, 191, 0.14);
    --amber: #f59e0b;
    --amber-soft: rgba(245, 158, 11, 0.15);
    --red: #f43f5e;
    --red-soft: rgba(244, 63, 94, 0.15);
    --purple: #a78bfa;
    --cyan: #38bdf8;
    --acct-0: #4f8cff;
    --acct-1: #2dd4bf;
    --acct-2: #f59e0b;
    --acct-3: #a78bfa;
    --acct-4: #fb7185;
    --acct-5: #38bdf8;
    --radius: 10px;
    --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    --font-mono: "Cascadia Mono", "JetBrains Mono", Consolas, ui-monospace, monospace;
  }
  @media (prefers-color-scheme: light) {
    html[data-theme="auto"] {
      --bg: #f4f6fa;
      --bg-elev: #ffffff;
      --bg-card: #ffffff;
      --bg-hover: #eef2f8;
      --border: rgba(15, 23, 42, 0.09);
      --border-strong: rgba(15, 23, 42, 0.18);
      --fg: #0f172a;
      --fg-muted: #526077;
      --fg-subtle: #7c899e;
      --accent: #2563eb;
      --accent-soft: rgba(37, 99, 235, 0.10);
      --green: #0d9488;
      --green-soft: rgba(13, 148, 136, 0.10);
      --amber: #d97706;
      --amber-soft: rgba(217, 119, 6, 0.11);
      --red: #e11d48;
      --red-soft: rgba(225, 29, 72, 0.10);
    }
  }
  html[data-theme="light"] {
    --bg: #f4f6fa;
    --bg-elev: #ffffff;
    --bg-card: #ffffff;
    --bg-hover: #eef2f8;
    --border: rgba(15, 23, 42, 0.09);
    --border-strong: rgba(15, 23, 42, 0.18);
    --fg: #0f172a;
    --fg-muted: #526077;
    --fg-subtle: #7c899e;
    --accent: #2563eb;
    --accent-soft: rgba(37, 99, 235, 0.10);
    --green: #0d9488;
    --green-soft: rgba(13, 148, 136, 0.10);
    --amber: #d97706;
    --amber-soft: rgba(217, 119, 6, 0.11);
    --red: #e11d48;
    --red-soft: rgba(225, 29, 72, 0.10);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--fg);
    font-family: var(--font-sans);
    font-size: 13px;
    line-height: 1.45;
    -webkit-font-smoothing: antialiased;
  }
  .wrap {
    max-width: 1460px;
    margin: 0 auto;
    padding: 16px 20px 36px;
  }
  .topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 16px;
  }
  .title-box {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .title-box h1 {
    margin: 0;
    font-size: 16px;
    font-weight: 650;
    letter-spacing: -0.01em;
  }
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 0 8px;
    height: 21px;
    line-height: 1;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 500;
    white-space: nowrap;
    flex-shrink: 0;
    border: 1px solid var(--border);
    background: var(--bg-elev);
    color: var(--fg-muted);
  }
  .badge.ok {
    background: var(--green-soft);
    color: var(--green);
    border-color: rgba(45, 212, 191, 0.25);
  }
  .badge.accent {
    background: var(--accent-soft);
    color: var(--accent);
    border-color: rgba(79, 140, 255, 0.25);
  }
  .badge.warn {
    background: var(--amber-soft);
    color: var(--amber);
    border-color: rgba(245, 158, 11, 0.25);
  }
  .badge.danger {
    background: var(--red-soft);
    color: var(--red);
    border-color: rgba(244, 63, 94, 0.25);
  }
  .status-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 19px;
    padding: 0 7px;
    border-radius: 999px;
    font-size: 10.5px;
    font-weight: 600;
    line-height: 1;
    white-space: nowrap;
    flex: 0 0 auto;
    border: 1px solid var(--border);
    background: var(--bg-elev);
    color: var(--fg-muted);
  }
  .status-pill.ok {
    background: var(--green-soft);
    color: var(--green);
    border-color: rgba(45, 212, 191, 0.28);
  }
  .status-pill .s-dot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: currentColor;
    flex: 0 0 5px;
  }
  .controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .seg {
    display: inline-flex;
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 2px;
  }
  .seg button {
    border: 0;
    background: transparent;
    color: var(--fg-muted);
    padding: 4px 10px;
    font-size: 12px;
    font-family: inherit;
    border-radius: 6px;
    cursor: pointer;
    white-space: nowrap;
    flex-shrink: 0;
    transition: all 0.12s;
  }
  .seg button:hover { color: var(--fg); }
  .seg button.active {
    background: var(--accent);
    color: #fff;
    font-weight: 500;
  }
  .btn {
    border: 1px solid var(--border);
    background: var(--bg-elev);
    color: var(--fg);
    padding: 5px 11px;
    border-radius: 8px;
    font-size: 12px;
    font-family: inherit;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
    flex-shrink: 0;
    transition: background 0.12s, border-color 0.12s;
  }
  .btn:hover {
    background: var(--bg-hover);
    border-color: var(--border-strong);
  }
  .btn:disabled { opacity: 0.55; cursor: default; }

  /* Summary strip */
  .kpi-strip {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .kpi {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 11px 14px;
  }
  .kpi .lbl {
    color: var(--fg-muted);
    font-size: 11.5px;
    margin-bottom: 4px;
  }
  .kpi .val {
    font-size: 19px;
    font-weight: 700;
    font-family: var(--font-mono);
    letter-spacing: -0.02em;
  }
  .kpi .sub {
    color: var(--fg-subtle);
    font-size: 11px;
    margin-top: 3px;
    font-family: var(--font-mono);
  }

  /* Account cards grid */
  .section-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 14px 0 9px;
    gap: 8px;
  }
  .section-hdr h2 {
    margin: 0;
    font-size: 13.5px;
    font-weight: 600;
    color: var(--fg);
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .acct-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }
  .acct-card {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 13px 15px;
    cursor: pointer;
    transition: border-color 0.14s, transform 0.12s, box-shadow 0.14s;
    position: relative;
    overflow: hidden;
    min-width: 0;
  }
  .acct-card::before {
    content: "";
    position: absolute;
    left: 0; top: 0; bottom: 0;
    width: 3.5px;
    background: var(--acct-color, var(--accent));
  }
  .acct-card:hover {
    border-color: var(--border-strong);
  }
  .acct-card.selected {
    border-color: var(--acct-color, var(--accent));
    box-shadow: 0 0 0 1px var(--acct-color, var(--accent));
  }
  .acct-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 10px;
  }
  .acct-head-left {
    flex: 1 1 0%;
    min-width: 0;
  }
  .acct-name {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .acct-name-text {
    font-weight: 650;
    font-size: 14px;
    line-height: 1.3;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    min-width: 0;
    flex: 0 1 auto;
  }
  .acct-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--acct-color, var(--accent));
    box-shadow: 0 0 0 2.5px rgba(128, 128, 128, 0.14);
    flex: 0 0 8px;
  }
  .acct-meta {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 4px;
    min-width: 0;
    font-size: 11px;
    color: var(--fg-muted);
    font-family: var(--font-mono);
  }
  .acct-email {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    min-width: 0;
  }
  .port-chip {
    flex: 0 0 auto;
    white-space: nowrap;
    padding: 0 5px;
    height: 17px;
    line-height: 1;
    display: inline-flex;
    align-items: center;
    border-radius: 4px;
    background: var(--bg-elev);
    border: 1px solid var(--border);
    font-size: 10.5px;
    color: var(--fg-muted);
  }
  .acct-head-right {
    flex: 0 0 auto;
    text-align: right;
    white-space: nowrap;
    font-family: var(--font-mono);
  }
  .quota-box {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 7px 9px 8px;
    margin-bottom: 10px;
  }
  .quota-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 6px;
    padding-bottom: 5px;
    border-bottom: 1px solid var(--border);
  }
  .quota-hdr-lbl {
    font-size: 10.5px;
    font-weight: 600;
    color: var(--fg-muted);
    letter-spacing: 0.02em;
  }
  .tier-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 18px;
    padding: 0 7px;
    border-radius: 999px;
    font-family: var(--font-mono);
    font-size: 10.5px;
    font-weight: 700;
    line-height: 1;
    letter-spacing: 0.03em;
    white-space: nowrap;
    flex: 0 0 auto;
    border: 1px solid var(--border);
    color: var(--fg-muted);
    background: var(--bg-card);
  }
  /* Pro -> Yellow (黄色) */
  .tier-badge.tier-pro {
    color: #fde047;
    background: rgba(250, 204, 21, 0.16);
    border-color: rgba(250, 204, 21, 0.55);
  }
  /* Ultra 5x -> Gold (金色) */
  .tier-badge.tier-ultra_5x {
    color: #fbbf24;
    background: linear-gradient(135deg, rgba(217, 119, 6, 0.24), rgba(245, 158, 11, 0.34));
    border-color: rgba(245, 158, 11, 0.76);
    box-shadow: inset 0 0 6px rgba(245, 158, 11, 0.20);
  }
  /* Ultra 20x -> Gold-Red (金红色) */
  .tier-badge.tier-ultra_20x {
    color: #ff9a76;
    background: linear-gradient(135deg, rgba(245, 158, 11, 0.30) 0%, rgba(239, 68, 68, 0.36) 55%, rgba(225, 29, 72, 0.36) 100%);
    border-color: rgba(249, 115, 22, 0.82);
    box-shadow: 0 0 10px rgba(239, 68, 68, 0.20), inset 0 0 6px rgba(245, 158, 11, 0.22);
  }
  html[data-theme="light"] .tier-badge.tier-pro {
    color: #a16207;
    background: rgba(250, 204, 21, 0.26);
    border-color: rgba(202, 138, 4, 0.55);
  }
  html[data-theme="light"] .tier-badge.tier-ultra_5x {
    color: #92400e;
    background: linear-gradient(135deg, rgba(251, 191, 36, 0.28), rgba(245, 158, 11, 0.36));
    border-color: rgba(217, 119, 6, 0.65);
  }
  html[data-theme="light"] .tier-badge.tier-ultra_20x {
    color: #c2410c;
    background: linear-gradient(135deg, rgba(251, 191, 36, 0.28) 0%, rgba(244, 63, 94, 0.24) 100%);
    border-color: rgba(234, 88, 12, 0.68);
  }
  @media (prefers-color-scheme: light) {
    html[data-theme="auto"] .tier-badge.tier-pro {
      color: #a16207;
      background: rgba(250, 204, 21, 0.26);
      border-color: rgba(202, 138, 4, 0.55);
    }
    html[data-theme="auto"] .tier-badge.tier-ultra_5x {
      color: #92400e;
      background: linear-gradient(135deg, rgba(251, 191, 36, 0.28), rgba(245, 158, 11, 0.36));
      border-color: rgba(217, 119, 6, 0.65);
    }
    html[data-theme="auto"] .tier-badge.tier-ultra_20x {
      color: #c2410c;
      background: linear-gradient(135deg, rgba(251, 191, 36, 0.28) 0%, rgba(244, 63, 94, 0.24) 100%);
      border-color: rgba(234, 88, 12, 0.68);
    }
  }
  .quota-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }
  .q-item .q-head {
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: var(--fg-muted);
    margin-bottom: 4px;
  }
  .q-item .q-pct {
    font-family: var(--font-mono);
    font-weight: 650;
    color: var(--fg);
  }
  .pbar {
    height: 5px;
    background: rgba(128,128,128,0.16);
    border-radius: 999px;
    overflow: hidden;
  }
  .pbar > i {
    display: block;
    height: 100%;
    border-radius: 999px;
  }
  .q-reset {
    font-size: 10px;
    color: var(--fg-subtle);
    margin-top: 3px;
    font-family: var(--font-mono);
  }
  .acct-metrics {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
    padding-top: 6px;
    border-top: 1px dashed var(--border);
  }
  .am-cell .am-k {
    font-size: 10.5px;
    color: var(--fg-subtle);
  }
  .am-cell .am-v {
    font-family: var(--font-mono);
    font-size: 13px;
    font-weight: 650;
    margin-top: 1px;
  }
  .am-cell .am-s {
    font-family: var(--font-mono);
    font-size: 10px;
    color: var(--fg-muted);
  }
  .spark-box {
    margin-top: 8px;
    padding-top: 6px;
    border-top: 1px dashed var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .spark-lbl {
    font-size: 10.5px;
    color: var(--fg-subtle);
    white-space: nowrap;
  }

  /* Two-column charts */
  .charts-grid {
    display: grid;
    grid-template-columns: 1.2fr 1fr;
    gap: 12px;
    margin-bottom: 18px;
  }
  @media (max-width: 980px) {
    .charts-grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 640px) {
    .wrap { padding: 12px 12px 28px; }
    .acct-grid { grid-template-columns: minmax(0, 1fr); gap: 10px; }
    .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    .acct-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    .section-hdr { flex-direction: column; align-items: flex-start; }
    .mperf-row { grid-template-columns: minmax(110px, 1.2fr) 54px 1fr 68px; }
  }
  .panel {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 13px 15px;
  }
  .panel-title {
    font-size: 12.5px;
    font-weight: 600;
    margin-bottom: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    color: var(--fg);
  }
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 11px;
    color: var(--fg-muted);
  }
  .legend span {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .legend i {
    width: 8px;
    height: 8px;
    border-radius: 2px;
    display: inline-block;
  }

  /* Model perf bars */
  .mperf-list {
    display: flex;
    flex-direction: column;
    gap: 7px;
    max-height: 235px;
    overflow-y: auto;
  }
  .mperf-row {
    display: grid;
    grid-template-columns: minmax(135px, 1.3fr) 70px 1fr 78px;
    align-items: center;
    gap: 8px;
    font-size: 11.5px;
    padding: 4px 6px;
    border-radius: 6px;
    background: var(--bg-elev);
  }
  .mperf-name {
    font-family: var(--font-mono);
    font-size: 11px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .mperf-bars {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .mini-bar {
    height: 5px;
    border-radius: 3px;
    background: rgba(128,128,128,0.14);
    overflow: hidden;
  }
  .mini-bar > b {
    display: block;
    height: 100%;
    border-radius: 3px;
  }

  /* Sessions table */
  .filter-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    margin-bottom: 10px;
  }
  .input {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    color: var(--fg);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12px;
    font-family: inherit;
    min-width: 220px;
  }
  .input:focus {
    outline: none;
    border-color: var(--accent);
  }
  select.input {
    min-width: 140px;
    cursor: pointer;
  }
  .tbl-wrap {
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--bg-card);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }
  th {
    text-align: left;
    padding: 9px 10px;
    background: var(--bg-elev);
    color: var(--fg-muted);
    font-weight: 600;
    font-size: 11px;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    user-select: none;
  }
  th.sortable { cursor: pointer; }
  th.sortable:hover { color: var(--fg); }
  th.num, td.num {
    text-align: right;
    font-family: var(--font-mono);
  }
  td {
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
    vertical-align: middle;
  }
  tr.sess-row { cursor: pointer; transition: background 0.1s; }
  tr.sess-row:hover { background: var(--bg-hover); }
  tr.sess-row.expanded { background: var(--accent-soft); }
  .sess-title {
    font-weight: 550;
    color: var(--fg);
    max-width: 340px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .sess-sub {
    font-size: 10.5px;
    color: var(--fg-subtle);
    display: flex;
    gap: 6px;
    align-items: center;
    margin-top: 2px;
  }
  .acct-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 7px;
    border-radius: 999px;
    font-size: 11px;
    background: var(--bg-elev);
    border: 1px solid var(--border);
    white-space: nowrap;
  }
  .ttft-good { color: var(--green); }
  .ttft-mid { color: var(--amber); }
  .ttft-slow { color: var(--red); }

  /* Request drilldown */
  tr.drill-row td {
    background: var(--bg);
    padding: 10px 14px;
  }
  .drill-box {
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
    background: var(--bg-elev);
  }
  .drill-hdr {
    padding: 6px 10px;
    font-size: 11px;
    color: var(--fg-muted);
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
  }
  .drill-scroll {
    max-height: 280px;
    overflow-y: auto;
  }
  .drill-scroll table th {
    background: var(--bg-card);
    padding: 6px 8px;
    font-size: 10.5px;
  }
  .drill-scroll table td {
    padding: 5px 8px;
    font-size: 11px;
  }
  .empty {
    padding: 28px;
    text-align: center;
    color: var(--fg-muted);
  }
  .toast {
    position: fixed;
    bottom: 16px;
    right: 18px;
    background: var(--bg-elev);
    border: 1px solid var(--border-strong);
    color: var(--fg);
    padding: 8px 14px;
    border-radius: 8px;
    font-size: 12px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.35);
    z-index: 9999;
    display: none;
  }
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="title-box">
      <h1>⚡ 流量明细</h1>
      <span class="badge ok" id="syncBadge">纯本地只读 · 0 联网</span>
      <span class="badge" id="generatedAtBadge">--</span>
    </div>
    <div class="controls">
      <div class="seg" id="rangeSeg">
        <button data-range="1">今日</button>
        <button data-range="7" class="active">近 7 天</button>
        <button data-range="30">近 30 天</button>
        <button data-range="0">全部</button>
      </div>
      <select class="input" id="providerSelect" aria-label="数据来源"><option value="">全部来源</option></select>
      <div class="seg" id="scopeSeg">
        <button data-scope="active" class="active">在用实例</button>
        <button data-scope="all">含历史实例</button>
      </div>
      <button class="btn" id="privacyBtn" title="切换账号与会话标题隐私打码或完整显示">🔒 隐私已打码</button>
      <button class="btn" id="refreshBtn" title="增量扫描本地会话库">🔄 增量刷新</button>
      <button class="btn" id="exportBtn" title="导出单文件离线 HTML">💾 导出 HTML</button>
    </div>
  </div>

  <div class="kpi-strip" id="kpiStrip"></div>

  <div class="section-hdr">
    <h2>
      <span>来源与账号</span>
      <span class="badge accent" id="acctFilterHint" style="display:none;cursor:pointer">已筛选单账号 · 点击清除 ✕</span>
    </h2>
    <span style="font-size:11px;color:var(--fg-subtle)">点击任意账号卡片可单独过滤下方图表与会话列表</span>
  </div>
  <div class="acct-grid" id="acctGrid"></div>

  <div class="charts-grid">
    <div class="panel">
      <div class="panel-title">
        <span>📅 每日 Token 流量趋势</span>
        <div class="legend" id="dailyLegend"></div>
      </div>
      <div id="dailyChartBox" style="height:220px;width:100%;"></div>
    </div>
    <div class="panel">
      <div class="panel-title">
        <span>模型用量与速度</span>
        <span style="font-size:10.5px;color:var(--fg-subtle)">绿=TTFT · 蓝=tok/s</span>
      </div>
      <div class="mperf-list" id="modelPerfBox"></div>
    </div>
  </div>

  <div class="section-hdr">
    <h2>💬 单会话消耗、TTFT 首字延迟与流式速度明细 <span class="badge" id="sessCountBadge">0 个会话</span></h2>
  </div>
  <div class="filter-bar">
    <input type="text" class="input" id="searchInput" placeholder="搜索会话标题 / 项目名 / 模型 / 会话 ID..." />
    <select class="input" id="modelSelect">
      <option value="">全部模型</option>
    </select>
    <select class="input" id="sortSelect">
      <option value="last_ts">按最近活跃排序</option>
      <option value="total_tokens">按总 Token 消耗排序</option>
      <option value="cost_usd">按等价 API 成本排序</option>
      <option value="p50_ttft_ms">按首字延迟 (TTFT 从高到低)</option>
      <option value="tok_per_s">按吐字速度 (tok/s 从高到低)</option>
      <option value="req_count">按请求轮次排序</option>
    </select>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead>
        <tr>
          <th>会话标题 / 所属项目</th>
          <th>归属账号</th>
          <th>主力模型</th>
          <th class="num">请求数</th>
          <th class="num">总 Token (缓存率)</th>
          <th class="num">思考 / 输出</th>
          <th class="num">等价成本</th>
          <th class="num">P50 / 均 TTFT</th>
          <th class="num">均耗时</th>
          <th class="num">流式速度</th>
          <th class="num">最后活跃</th>
        </tr>
      </thead>
      <tbody id="sessTbody"></tbody>
    </table>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
window.__INITIAL_DATA__ = __INITIAL_DATA_PLACEHOLDER__;

(function() {
  const ACCT_COLORS = ["#4f8cff", "#2dd4bf", "#f59e0b", "#a78bfa", "#fb7185", "#38bdf8", "#34d399", "#f472b6", "#60a5fa"];
  let rawData = window.__INITIAL_DATA__ || null;
  let savedMask = true;
  try {
    const v = localStorage.getItem("t3_agy_mask_privacy");
    if (v === "0") savedMask = false;
  } catch (_) {}

  let state = {
    rangeDays: 7,
    scope: "active", // "active" | "all"
    maskPrivacy: savedMask,
    selectedAccount: null,
    search: "",
    modelFilter: "",
    sortBy: "last_ts",
    expandedSessionId: null,
    drillCache: {}
  };

  function maskAccountText(raw) {
    const s = String(raw == null ? "" : raw).trim();
    if (!s || !state.maskPrivacy) return s;
    const atIdx = s.indexOf("@");
    if (atIdx > 0) {
      const local = s.slice(0, atIdx);
      const domain = s.slice(atIdx + 1);
      const head = local.slice(0, Math.min(3, local.length));
      return head + "****@" + domain;
    }
    if (s.length > 7) {
      return s.slice(0, 3) + "****" + s.slice(-4);
    }
    return s.slice(0, Math.min(3, s.length)) + "****";
  }

  function cleanAcctName(name) {
    return String(name == null ? "" : name).replace(/^Antigravity\s*[·•\-]\s*/i, "");
  }

  function maskAcctName(name) {
    if (["GPT · 默认实例","GPT · 未关联"].includes(name)) return name;
    const clean = cleanAcctName(name).trim();
    if (!clean || !state.maskPrivacy) return clean;
    const chars = Array.from(clean);
    const keep = chars.length <= 3 ? 1 : 3;
    return chars.slice(0, keep).join("") + "***";
  }

  function maskTitleText(raw) {
    const s = String(raw == null ? "" : raw).trim();
    if (!s || !state.maskPrivacy) return s;
    const chars = Array.from(s);
    const hasCjk = /[\u4e00-\u9fff]/.test(s);
    if (hasCjk) {
      const keep = chars.length <= 2 ? 1 : 2;
      return chars.slice(0, keep).join("") + "****";
    }
    const keep = chars.length <= 3 ? 1 : 3;
    return chars.slice(0, keep).join("") + "****";
  }

  function maskConvId(cid) {
    const s = String(cid == null ? "" : cid);
    if (!s) return "";
    return state.maskPrivacy ? (s.slice(0, 3) + "****") : s.slice(0, 8);
  }

  function renderTierBadge(a) {
    const code = (a && a.tier_code) || "";
    const lbl = (a && a.tier_label) || "";
    if (!code || !lbl) return "";
    const icon = code === "ultra_20x" ? "🔥 " : (code === "ultra_5x" ? "✦ " : "★ ");
    return `<span class="tier-badge tier-${esc(code)}">${icon}${esc(lbl)}</span>`;
  }

  function syncPrivacyBtn() {
    const b = document.getElementById("privacyBtn");
    if (!b) return;
    b.textContent = state.maskPrivacy ? "🔒 隐私已打码" : "👁️ 显示完整";
  }

  // Detect theme from parent or query param
  const params = new URLSearchParams(location.search);
  const themeParam = params.get("theme");
  document.documentElement.setAttribute("data-theme", themeParam || "auto");

  function showToast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.style.display = "block";
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.style.display = "none"; }, 2600);
  }

  function fmtTok(n) {
    n = Number(n || 0);
    if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
    if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
    if (n >= 1e3) return (n / 1e3).toFixed(1) + "K";
    return String(Math.round(n));
  }
  function fmtMs(ms) {
    ms = Number(ms || 0);
    if (!ms) return "--";
    if (ms >= 1000) return (ms / 1000).toFixed(1) + "s";
    return Math.round(ms) + "ms";
  }
  function fmtUsd(v) {
    if (v == null) return "--";
    v = Number(v || 0);
    return "$" + (v >= 10 ? v.toFixed(2) : v.toFixed(3));
  }
  function fmtRelTime(tsSec) {
    if (!tsSec) return "--";
    const d = new Date(tsSec * 1000);
    const pad = x => String(x).padStart(2, "0");
    return `${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  function fmtCountdown(msEpoch) {
    if (!msEpoch) return "";
    const diff = msEpoch - Date.now();
    if (diff <= 0) return "即将重置";
    const h = Math.floor(diff / 3600000);
    const m = Math.floor((diff % 3600000) / 60000);
    if (h >= 24) return `${Math.floor(h/24)}天${h%24}h后重置`;
    return `${h}h${m}m后重置`;
  }
  function ttftClass(ms) {
    if (!ms) return "";
    if (ms <= 6000) return "ttft-good";
    if (ms <= 14000) return "ttft-mid";
    return "ttft-slow";
  }
  function median(arr) {
    if (!arr || !arr.length) return 0;
    const s = arr.slice().sort((a, b) => a - b);
    const mid = Math.floor(s.length / 2);
    return s.length % 2 ? s[mid] : Math.round((s[mid - 1] + s[mid]) / 2);
  }
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getBridge() {
    try {
      if (window.t3LocalUsage && typeof window.t3LocalUsage.query === "function") return window.t3LocalUsage;
      if (window.parent && window.parent !== window && window.parent.t3LocalUsage && typeof window.parent.t3LocalUsage.query === "function") {
        return window.parent.t3LocalUsage;
      }
    } catch (_) {}
    return null;
  }

  async function loadData(forceSync) {
    const btn = document.getElementById("refreshBtn");
    btn.disabled = true;
    btn.textContent = "⏳ 扫描中...";
    try {
      const bridge = getBridge();
      if (bridge) {
        rawData = await bridge.query({ action: "dashboard", sync: !!forceSync });
      } else if (location.protocol.startsWith("http")) {
        const res = await fetch(`/api/dashboard?sync=${forceSync ? 1 : 0}`);
        rawData = await res.json();
      } else if (rawData) {
        showToast("当前为离线静态快照，实时刷新请在 T3 面板或本地服务中打开");
      }
      state.drillCache = {};
      renderAll();
      if (forceSync && rawData && rawData.meta) {
        showToast(`增量同步完成（耗时 ${rawData.meta.sync_ms}ms，更新 ${rawData.meta.updated_convs} 个会话）`);
      }
    } catch (err) {
      showToast("读取失败: " + (err && err.message ? err.message : String(err)));
    } finally {
      btn.disabled = false;
      btn.textContent = "🔄 增量刷新";
    }
  }

  async function loadSessionRequests(convId) {
    if (state.drillCache[convId]) return state.drillCache[convId];
    if (rawData && rawData.recent_requests_by_conv && rawData.recent_requests_by_conv[convId]) {
      state.drillCache[convId] = rawData.recent_requests_by_conv[convId];
      return state.drillCache[convId];
    }
    const bridge = getBridge();
    if (bridge) {
      const r = await bridge.query({ action: "session_requests", conv_id: convId });
      state.drillCache[convId] = (r && r.requests) || [];
      return state.drillCache[convId];
    }
    if (location.protocol.startsWith("http")) {
      const res = await fetch(`/api/session?conv_id=${encodeURIComponent(convId)}`);
      const r = await res.json();
      state.drillCache[convId] = (r && r.requests) || [];
      return state.drillCache[convId];
    }
    return [];
  }

  async function exportStaticHtml() {
    try {
      const bridge = getBridge();
      if (bridge) {
        const r = await bridge.query({ action: "export_html" });
        showToast("已导出至: " + (r && r.path ? r.path : "agy_usage_dashboard.html"));
        return;
      }
      if (location.protocol.startsWith("http")) {
        const res = await fetch("/api/export", { method: "POST" });
        const r = await res.json();
        showToast("已导出至: " + (r && r.path ? r.path : "agy_usage_dashboard.html"));
        return;
      }
      showToast("当前已是导出的静态 HTML 文件");
    } catch (e) {
      showToast("导出失败: " + e);
    }
  }

  function getColorMap(accounts) {
    const m = {};
    accounts.forEach((a, idx) => {
      m[a.instance_id] = ACCT_COLORS[idx % ACCT_COLORS.length];
    });
    return m;
  }

  function renderSparkline(points, color) {
    if (!points || points.length < 2) {
      return `<span style="font-size:10px;color:var(--fg-subtle)">暂无历史采样</span>`;
    }
    const w = 155, h = 24;
    const minT = points[0][0], maxT = points[points.length - 1][0] || (minT + 1);
    const spanT = Math.max(1, maxT - minT);
    const coords = points.map(p => {
      const x = ((p[0] - minT) / spanT) * (w - 4) + 2;
      const y = h - 2 - (Math.max(0, Math.min(100, p[1])) / 100) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
      <polyline fill="none" stroke="${color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" points="${coords}" />
    </svg>`;
  }

  function renderAll() {
    if (!rawData) return;
    const meta = rawData.meta || {};
    document.getElementById("syncBadge").textContent =
      `纯本地只读 · 0 联网 · 同步 ${meta.sync_ms || 0}ms (${meta.total_requests || 0} 笔请求)`;
    document.getElementById("generatedAtBadge").textContent =
      `统计时间 ${meta.generated_at || "--"}`;

    const allAccounts = rawData.accounts || [];
    const colorMap = getColorMap(allAccounts);
    const activeIds = new Set(allAccounts.filter(a => a.is_active).map(a => a.instance_id));

    const nowSec = meta.now_ts || (Date.now() / 1000);
    const cutoffSec = state.rangeDays > 0 ? (nowSec - state.rangeDays * 86400) : 0;

    // Filter sessions by scope & time range
    const providerSelect = document.getElementById("providerSelect");
    const prior = providerSelect.value;
    const providers = [...new Set(allAccounts.map(a => a.provider || "Antigravity"))];
    providerSelect.replaceChildren(new Option("全部来源", ""), ...providers.map(p =>
      new Option(p === "Codex" ? "GPT · Codex" : p, p)));
    providerSelect.value = providers.includes(prior) ? prior : "";
    const visibleAccounts = allAccounts.filter(a => (state.scope === "all" || a.is_active) &&
      (!providerSelect.value || (a.provider || "Antigravity") === providerSelect.value));
    const visibleAcctIds = new Set(visibleAccounts.map(a => a.instance_id));

    // Aggregate per-account stats from sessions/daily_by_acct or pre-sliced buckets
    // Note: rawData.sessions has per-session range buckets or per-session requests summary!
    // Even better: rawData.sessions_by_range[String(state.rangeDays)] gives exact per-range stats!
    const rangeKey = String(state.rangeDays);
    const sessionsPool = ((rawData.ranges && rawData.ranges[rangeKey] && rawData.ranges[rangeKey].sessions) || [])
      .filter(s => visibleAcctIds.has(s.instance_id));
    const acctStatsMap = {};
    (((rawData.ranges && rawData.ranges[rangeKey] && rawData.ranges[rangeKey].accounts) || [])).forEach(a => {
      acctStatsMap[a.instance_id] = a;
    });

    // If selectedAccount is hidden by scope switch, clear it
    if (state.selectedAccount && !visibleAcctIds.has(state.selectedAccount)) {
      state.selectedAccount = null;
    }

    const hintEl = document.getElementById("acctFilterHint");
    if (state.selectedAccount) {
      const found = allAccounts.find(a => a.instance_id === state.selectedAccount);
      hintEl.style.display = "inline-flex";
      hintEl.textContent = `仅看账号: ${found ? maskAcctName(found.display_name) : maskAcctName(state.selectedAccount)} ✕`;
    } else {
      hintEl.style.display = "none";
    }

    // 1. Render KPI Strip (respecting selectedAccount if any)
    const targetAcctList = visibleAccounts.filter(a => !state.selectedAccount || a.instance_id === state.selectedAccount);
    let totReq = 0, totSess = 0, totIn = 0, totCache = 0, totOut = 0, totThink = 0, totCost = 0, totSaved = 0;
    let sumGenTok = 0, sumGenMs = 0, weightedTtft = 0, ttftCnt = 0, p50Ttfts = [];
    targetAcctList.forEach(a => {
      const st = acctStatsMap[a.instance_id] || {};
      totReq += st.req_count || 0;
      totSess += st.session_count || 0;
      totIn += st.input_tokens || 0;
      totCache += st.cache_read_tokens || 0;
      totOut += st.output_tokens || 0;
      totThink += st.thinking_tokens || 0;
      totCost += st.cost_usd || 0;
      totSaved += st.cache_saved_usd || 0;
      sumGenTok += st.stream_out_tokens || 0;
      sumGenMs += st.stream_gen_ms || 0;
      if (st.avg_ttft_ms && st.req_count) {
        weightedTtft += st.avg_ttft_ms * st.req_count;
        ttftCnt += st.req_count;
      }
      if (st.p50_ttft_ms) p50Ttfts.push(st.p50_ttft_ms);
    });
    const hasCost = targetAcctList.some(a => a.provider !== "Codex");
    const grandTok = totIn + totCache + totOut;
    const cacheRate = (totIn + totCache) > 0 ? ((totCache / (totIn + totCache)) * 100).toFixed(1) : "0.0";
    const avgTtft = ttftCnt > 0 ? Math.round(weightedTtft / ttftCnt) : 0;
    const medTtft = median(p50Ttfts);
    const avgTokS = sumGenMs > 100 ? (sumGenTok / (sumGenMs / 1000)).toFixed(1) : "--";

    document.getElementById("kpiStrip").innerHTML = `
      <div class="kpi">
        <div class="lbl">总 Token 吞吐</div>
        <div class="val">${fmtTok(grandTok)}</div>
        <div class="sub">输入 ${fmtTok(totIn)} · 缓存 ${fmtTok(totCache)}</div>
      </div>
      <div class="kpi">
        <div class="lbl">缓存命中率</div>
        <div class="val" style="color:var(--green)">${cacheRate}%</div>
        <div class="sub">${hasCost ? "AGY 缓存节省约 " + fmtUsd(totSaved) : "缓存已计入输入"}</div>
      </div>
      <div class="kpi">
        <div class="lbl">输出 &amp; 思考 Token</div>
        <div class="val">${fmtTok(totOut)}</div>
        <div class="sub">含思考 ${fmtTok(totThink)} (${totOut ? Math.round(totThink/totOut*100) : 0}%)</div>
      </div>
      <div class="kpi">
        <div class="lbl">首字延迟 (TTFT)</div>
        <div class="val ${ttftClass(medTtft)}">${fmtMs(medTtft)}</div>
        <div class="sub">P50 中位 · 均值 ${fmtMs(avgTtft)}</div>
      </div>
      <div class="kpi">
        <div class="lbl">真实流式速度</div>
        <div class="val" style="color:var(--accent)">${avgTokS} <span style="font-size:12px;font-weight:500">tok/s</span></div>
        <div class="sub">剔除首字等待后的纯生成速率</div>
      </div>
      <div class="kpi">
        <div class="lbl">等价价值 · 仅 Antigravity</div>
        <div class="val">${hasCost ? fmtUsd(totCost) : "--"}</div>
        <div class="sub">${totSess} 个会话 · ${totReq} 次请求</div>
      </div>
    `;

    // 2. Render Account Cards
    document.getElementById("acctGrid").innerHTML = visibleAccounts.map(a => {
      const col = colorMap[a.instance_id];
      const st = acctStatsMap[a.instance_id] || {};
      const aTok = (st.input_tokens || 0) + (st.cache_read_tokens || 0) + (st.output_tokens || 0);
      const aCachePct = ((st.input_tokens || 0) + (st.cache_read_tokens || 0)) > 0
        ? Math.round((st.cache_read_tokens / (st.input_tokens + st.cache_read_tokens)) * 100) : 0;
      const aTokS = (st.stream_gen_ms || 0) > 100
        ? (st.stream_out_tokens / (st.stream_gen_ms / 1000)).toFixed(1) + " t/s" : "--";
      const q = a.quota || {};
      const g5 = q.gemini_5h != null ? q.gemini_5h : null;
      const gw = q.gemini_weekly != null ? q.gemini_weekly : null;
      const g5Col = g5 == null ? "var(--fg-subtle)" : (g5 <= 15 ? "var(--red)" : (g5 <= 40 ? "var(--amber)" : "var(--green)"));
      const gwCol = gw == null ? "var(--fg-subtle)" : (gw <= 10 ? "var(--red)" : (gw <= 30 ? "var(--amber)" : "var(--accent)"));
      const selCls = state.selectedAccount === a.instance_id ? "selected" : "";

      const idLabel = a.provider === "Codex" ? (a.instance_id === "codex_unlinked" ? "Codex · 无唯一 T3 归属" : "Codex · T3 实例") : "Antigravity · " + maskAccountText(a.email || a.instance_id);
      const shortName = maskAcctName(a.display_name);
      const statusHtml = a.is_active
        ? `<span class="status-pill ok"><i class="s-dot"></i>在用</span>`
        : `<span class="status-pill">历史实例</span>`;
      const tierHtml = renderTierBadge(a);

      return `<div class="acct-card ${selCls}" style="--acct-color:${col}" data-acct="${esc(a.instance_id)}">
        <div class="acct-top" style="flex-direction:column;gap:5px">
          <div style="display:flex;justify-content:space-between;align-items:center;width:100%;gap:8px">
            <div class="acct-name" style="flex:1;min-width:0">
              <span class="acct-dot"></span>
              <span class="acct-name-text" title="${esc(shortName)}">${esc(shortName)}</span>
              ${statusHtml}
            </div>
            <div style="font-family:var(--font-mono);font-weight:700;font-size:14px;flex:none;white-space:nowrap">${fmtTok(aTok)}</div>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;width:100%;gap:8px">
            <div class="acct-meta" style="margin-top:0;flex:1;min-width:0">
              <span class="acct-email" title="${esc(idLabel)}">${esc(idLabel)}</span>
              ${a.proxy_port ? `<span class="port-chip">:${esc(a.proxy_port)}</span>` : ""}
            </div>
            <div style="font-family:var(--font-mono);font-size:10.5px;color:var(--fg-muted);flex:none;white-space:nowrap">${a.provider === "Codex" ? "--" : fmtUsd(st.cost_usd || 0)}</div>
          </div>
        </div>

        ${a.provider === "Codex" ? `<div class="quota-box">
          <div class="quota-hdr">Token 构成</div>
          <div class="quota-row">新输入 ${fmtTok(st.input_tokens)} · 缓存 ${fmtTok(st.cache_read_tokens)} · 输出 ${fmtTok(st.output_tokens)}</div>
        </div>` : `        <div class="quota-box">
          <div class="quota-hdr">
            <span class="quota-hdr-lbl">剩余额度</span>
            ${tierHtml || `<span style="font-size:10px;color:var(--fg-subtle)">未识别等级</span>`}
          </div>
          <div class="quota-row">
            <div class="q-item">
              <div class="q-head"><span>Gemini 5h</span><span class="q-pct" style="color:${g5Col}">${g5 != null ? g5 + "%" : "--"}</span></div>
              <div class="pbar"><i style="width:${g5 != null ? g5 : 0}%;background:${g5Col}"></i></div>
              <div class="q-reset">${g5 != null ? fmtCountdown(q.gemini_5h_reset) : "无本地采样"}</div>
            </div>
            <div class="q-item">
              <div class="q-head"><span>Gemini 周限</span><span class="q-pct" style="color:${gwCol}">${gw != null ? gw + "%" : "--"}</span></div>
              <div class="pbar"><i style="width:${gw != null ? gw : 0}%;background:${gwCol}"></i></div>
              <div class="q-reset">${gw != null ? fmtCountdown(q.gemini_weekly_reset) : (q.claude_5h != null ? `Claude 5h: ${q.claude_5h}%` : "无本地采样")}</div>
            </div>
          </div>
        </div>

`}
        <div class="acct-metrics">
          <div class="am-cell">
            <div class="am-k">会话 / 请求</div>
            <div class="am-v">${st.session_count || 0} <span style="font-weight:400;color:var(--fg-subtle)">/ ${st.req_count || 0}</span></div>
            <div class="am-s">缓存率 ${aCachePct}%</div>
          </div>
          <div class="am-cell">
            <div class="am-k">P50 首字 TTFT</div>
            <div class="am-v ${ttftClass(st.p50_ttft_ms)}">${fmtMs(st.p50_ttft_ms)}</div>
            <div class="am-s">均值 ${fmtMs(st.avg_ttft_ms)}</div>
          </div>
          <div class="am-cell">
            <div class="am-k">均单次耗时</div>
            <div class="am-v">${fmtMs(st.avg_latency_ms)}</div>
            <div class="am-s">P50 ${fmtMs(st.p50_latency_ms)}</div>
          </div>
          <div class="am-cell">
            <div class="am-k">真实吐字速度</div>
            <div class="am-v" style="color:var(--accent)">${aTokS}</div>
            <div class="am-s">输出 ${fmtTok(st.output_tokens || 0)}</div>
          </div>
        </div>

        <div class="spark-box">
          ${a.provider === "Codex" ? "日志未提供首字延迟、速度或费用" : `<span class="spark-lbl">Cockpit 7天 5h额度轨迹</span>
          ${renderSparkline(a.quota_sparkline || [], col)}`}
        </div>
      </div>`;
    }).join("");

    document.querySelectorAll(".acct-card").forEach(card => {
      card.addEventListener("click", () => {
        const id = card.getAttribute("data-acct");
        state.selectedAccount = (state.selectedAccount === id) ? null : id;
        renderAll();
      });
    });

    // 3. Render Daily Stacked Bar Chart (SVG)
    renderDailyChart(rawData.daily || [], targetAcctList, colorMap);

    // 4. Render Model Performance Comparison
    const modelsData = ((rawData.ranges && rawData.ranges[rangeKey] && rawData.ranges[rangeKey].models) || [])
      .filter(m => targetAcctList.some(a => m.by_acct?.[a.instance_id]));
    renderModelPerf(modelsData, targetAcctList);

    // Populate model filter dropdown
    const modelSel = document.getElementById("modelSelect");
    const prevModel = state.modelFilter;
    const distinctModels = Array.from(new Set(sessionsPool.flatMap(s => s.models || [s.primary_model]).filter(Boolean))).sort();
    if (!distinctModels.includes(prevModel)) state.modelFilter = "";
    modelSel.innerHTML = `<option value="">全部模型 (${distinctModels.length})</option>` +
      distinctModels.map(m => `<option value="${esc(m)}" ${m === prevModel ? "selected" : ""}>${esc(m)}</option>`).join("");

    // 5. Render Sessions Table
    let filteredSessions = sessionsPool.filter(s => {
      if (state.selectedAccount && s.instance_id !== state.selectedAccount) return false;
      if (state.modelFilter && !(s.models || [s.primary_model]).includes(state.modelFilter)) return false;
      if (state.search) {
        const q = state.search.toLowerCase();
        const hay = `${s.title || ""} ${s.project || ""} ${s.primary_model || ""} ${s.conv_id || ""} ${s.thread_id || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sk = state.sortBy;
    filteredSessions.sort((a, b) => (Number(b[sk] || 0) - Number(a[sk] || 0)));

    document.getElementById("sessCountBadge").textContent = `${filteredSessions.length} 个会话`;
    const acctNameMap = {};
    allAccounts.forEach(a => { acctNameMap[a.instance_id] = maskAcctName(a.display_name); });

    const displaySessions = filteredSessions.slice(0, 150);
    if (!displaySessions.length) {
      document.getElementById("sessTbody").innerHTML = `<tr><td colspan="11" class="empty">当前筛选条件下暂无会话记录</td></tr>`;
      return;
    }

    document.getElementById("sessTbody").innerHTML = displaySessions.map(s => {
      const col = colorMap[s.instance_id] || "#4f8cff";
      const tot = (s.input_tokens || 0) + (s.cache_read_tokens || 0) + (s.output_tokens || 0);
      const cPct = ((s.input_tokens || 0) + (s.cache_read_tokens || 0)) > 0
        ? Math.round((s.cache_read_tokens / (s.input_tokens + s.cache_read_tokens)) * 100) : 0;
      const tokS = s.tok_per_s ? s.tok_per_s.toFixed(1) + " t/s" : "--";
      const isExp = state.expandedSessionId === s.conv_id;
      const rawTitle = s.title || ("会话 " + s.conv_id.slice(0, 8));
      const dispTitle = maskTitleText(rawTitle);
      const dispProj = s.project ? maskTitleText(s.project) : "";
      const dispCid = maskConvId(s.conv_id);
      const dispAcct = acctNameMap[s.instance_id] || maskAcctName(s.instance_id);
      return `<tr class="sess-row ${isExp ? "expanded" : ""}" data-conv="${esc(s.conv_id)}">
        <td>
          <div class="sess-title" title="${esc(dispTitle)}">${isExp ? "▾ " : "▸ "}${esc(dispTitle)}</div>
          <div class="sess-sub">
            ${dispProj ? `<span>📁 ${esc(dispProj)}</span>` : ""}
            ${s.is_subagent ? `<span class="badge accent" style="padding:0 5px;font-size:10px">子代理</span>` : ""}
            <span style="font-family:var(--font-mono)">#${esc(dispCid)}</span>
          </div>
        </td>
        <td><span class="acct-pill"><i class="acct-dot" style="background:${col}"></i>${esc(dispAcct)}</span></td>
        <td style="font-family:var(--font-mono);font-size:11px">${esc((s.models || [s.primary_model]).join(" · "))}</td>
        <td class="num">${s.req_count}</td>
        <td class="num">
          <div>${fmtTok(tot)}</div>
          <div style="font-size:10px;color:var(--green)">缓存 ${cPct}%</div>
        </td>
        <td class="num">
          <div>${fmtTok(s.output_tokens)}</div>
          <div style="font-size:10px;color:var(--fg-subtle)">思 ${fmtTok(s.thinking_tokens)}</div>
        </td>
        <td class="num">${fmtUsd(s.cost_usd)}</td>
        <td class="num">
          <div class="${ttftClass(s.p50_ttft_ms)}">${fmtMs(s.p50_ttft_ms)}</div>
          <div style="font-size:10px;color:var(--fg-subtle)">均 ${fmtMs(s.avg_ttft_ms)}</div>
        </td>
        <td class="num">${fmtMs(s.avg_latency_ms)}</td>
        <td class="num" style="color:var(--accent);font-weight:600">${tokS}</td>
        <td class="num" style="color:var(--fg-muted);font-size:11px">${fmtRelTime(s.last_ts)}</td>
      </tr>
      ${isExp ? `<tr class="drill-row"><td colspan="11"><div id="drill-${esc(s.conv_id)}" class="drill-box"><div class="drill-hdr"><span>加载逐笔请求流水中...</span></div></div></td></tr>` : ""}`;
    }).join("");

    document.querySelectorAll("tr.sess-row").forEach(tr => {
      tr.addEventListener("click", async () => {
        const cid = tr.getAttribute("data-conv");
        if (state.expandedSessionId === cid) {
          state.expandedSessionId = null;
          renderAll();
        } else {
          state.expandedSessionId = cid;
          renderAll();
          const reqs = await loadSessionRequests(cid);
          renderDrilldown(cid, reqs);
        }
      });
    });

    if (state.expandedSessionId) {
      loadSessionRequests(state.expandedSessionId).then(reqs => renderDrilldown(state.expandedSessionId, reqs));
    }
  }

  function renderDrilldown(cid, reqs) {
    const box = document.getElementById("drill-" + cid);
    if (!box) return;
    if (!reqs || !reqs.length) {
      box.innerHTML = `<div class="drill-hdr"><span>该会话暂无详细逐笔记录（或需在实时模式下点击展开）</span></div>`;
      return;
    }
    box.innerHTML = `
      <div class="drill-hdr">
        <span>📋 底层会话 <code>#${esc(maskConvId(cid))}</code> 逐次 API 请求流水（最近 ${reqs.length} 笔，按步骤顺序）</span>
        <span>流式速度 = 输出Token / (总耗时 - 首字TTFT)</span>
      </div>
      <div class="drill-scroll">
        <table>
          <thead>
            <tr>
              <th>Step</th>
              <th>时间</th>
              <th>模型</th>
              <th class="num">新输入</th>
              <th class="num">缓存命中</th>
              <th class="num">思考</th>
              <th class="num">可见输出</th>
              <th class="num">首字 TTFT</th>
              <th class="num">总耗时</th>
              <th class="num">吐字速度</th>
              <th class="num">单次成本</th>
            </tr>
          </thead>
          <tbody>
            ${reqs.map(r => {
              const genS = Math.max(0, (r.latency_ms || 0) - (r.ttft_ms || 0)) / 1000;
              const tps = (genS >= 0.1 && r.output_tokens >= 10) ? (r.output_tokens / genS).toFixed(1) + " t/s" : "--";
              return `<tr>
                <td style="font-family:var(--font-mono)">#${r.step_idx}</td>
                <td style="font-family:var(--font-mono);color:var(--fg-muted)">${fmtRelTime(r.created_at)}</td>
                <td style="font-family:var(--font-mono)">${esc(r.model)}</td>
                <td class="num">${fmtTok(r.input_tokens)}</td>
                <td class="num" style="color:var(--green)">${fmtTok(r.cache_read_tokens)}</td>
                <td class="num" style="color:var(--fg-muted)">${fmtTok(r.thinking_tokens)}</td>
                <td class="num">${fmtTok(r.response_tokens)}</td>
                <td class="num ${ttftClass(r.ttft_ms)}">${fmtMs(r.ttft_ms)}</td>
                <td class="num">${fmtMs(r.latency_ms)}</td>
                <td class="num" style="color:var(--accent)">${tps}</td>
                <td class="num">${fmtUsd(r.cost_usd)}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderDailyChart(dailyRows, targetAccounts, colorMap) {
    const legendEl = document.getElementById("dailyLegend");
    const box = document.getElementById("dailyChartBox");
    legendEl.innerHTML = targetAccounts.map(a =>
      `<span><i style="background:${colorMap[a.instance_id]}"></i>${esc(maskAcctName(a.display_name))}</span>`
    ).join("");

    const acctSet = new Set(targetAccounts.map(a => a.instance_id));
    const maxDays = state.rangeDays > 0 ? Math.min(state.rangeDays, 30) : 21;
    const days = dailyRows.filter(d => targetAccounts.some(a => d.by_acct[a.instance_id])).slice(-maxDays);
    if (!days.length) {
      box.innerHTML = `<div class="empty">暂无按日数据</div>`;
      return;
    }

    const W = 640, H = 215, padL = 46, padR = 12, padT = 12, padB = 28;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    let maxVal = 1;
    days.forEach(d => {
      let s = 0;
      targetAccounts.forEach(a => { s += (d.by_acct && d.by_acct[a.instance_id]) || 0; });
      if (s > maxVal) maxVal = s;
    });

    const step = plotW / days.length;
    const barW = Math.max(6, Math.min(28, step * 0.62));
    let barsSvg = "";
    // Grid lines
    for (let i = 0; i <= 3; i++) {
      const y = padT + plotH - (i / 3) * plotH;
      const v = (i / 3) * maxVal;
      barsSvg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="currentColor" stroke-opacity="0.08" />`;
      barsSvg += `<text x="${padL - 6}" y="${y + 3.5}" text-anchor="end" font-size="10" fill="currentColor" fill-opacity="0.45" font-family="monospace">${fmtTok(v)}</text>`;
    }

    days.forEach((d, idx) => {
      const cx = padL + idx * step + step / 2;
      let yCursor = padT + plotH;
      let tipParts = [d.day];
      targetAccounts.forEach(a => {
        const val = (d.by_acct && d.by_acct[a.instance_id]) || 0;
        if (val <= 0) return;
        const bh = Math.max(1.5, (val / maxVal) * plotH);
        yCursor -= bh;
        barsSvg += `<rect x="${(cx - barW/2).toFixed(1)}" y="${yCursor.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${colorMap[a.instance_id]}" rx="2"><title>${esc(d.day)} · ${esc(maskAcctName(a.display_name))}: ${fmtTok(val)} tokens</title></rect>`;
      });
      if (days.length <= 14 || idx % Math.ceil(days.length / 10) === 0 || idx === days.length - 1) {
        barsSvg += `<text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="10" fill="currentColor" fill-opacity="0.5" font-family="monospace">${esc(d.day.slice(5))}</text>`;
      }
    });

    box.innerHTML = `<svg width="100%" height="100%" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${barsSvg}</svg>`;
  }

  function renderModelPerf(models, accounts) {
    const box = document.getElementById("modelPerfBox");
    if (!models || !models.length) {
      box.innerHTML = `<div class="empty">暂无模型性能样本</div>`;
      return;
    }
    const list = models.map(m => {
      const parts = accounts.map(a => m.by_acct[a.instance_id]).filter(Boolean);
      const tokens = parts.reduce((n, item) => n + (item.tokens || 0), 0);
      const req_count = parts.reduce((n, item) => n + item.req_count, 0);
      const perf = parts.length === 1 ? parts[0] : parts.length === Object.keys(m.by_acct).length ? m : {p50_ttft_ms:0,tok_per_s:0};
      return {...m, ...perf, tokens, req_count};
    }).filter(m => m.req_count > 0).sort((a, b) => b.req_count - a.req_count);

    const maxTtft = Math.max(1000, ...list.map(x => x.p50_ttft_ms || 0));
    const maxTps = Math.max(10, ...list.map(x => x.tok_per_s || 0));

    box.innerHTML = list.map(m => {
      const tPct = Math.min(100, ((m.p50_ttft_ms || 0) / maxTtft) * 100);
      const sPct = Math.min(100, ((m.tok_per_s || 0) / maxTps) * 100);
      const tpsTxt = m.tok_per_s ? m.tok_per_s.toFixed(1) + " t/s" : "--";
      return `<div class="mperf-row">
        <div class="mperf-name" title="${esc(m.model)}">${esc(m.model)}</div>
        <div style="font-family:var(--font-mono);font-size:10.5px;color:var(--fg-muted);text-align:right">${m.req_count} 次<br>${fmtTok(m.tokens)} tok</div>
        <div class="mperf-bars">
          <div class="mini-bar" title="P50 TTFT: ${fmtMs(m.p50_ttft_ms)}"><b style="width:${tPct}%;background:var(--green)"></b></div>
          <div class="mini-bar" title="流式速度: ${tpsTxt}"><b style="width:${sPct}%;background:var(--accent)"></b></div>
        </div>
        <div style="font-family:var(--font-mono);font-size:10.5px;text-align:right">
          <div class="${ttftClass(m.p50_ttft_ms)}">${fmtMs(m.p50_ttft_ms)}</div>
          <div style="color:var(--accent)">${tpsTxt}</div>
        </div>
      </div>`;
    }).join("");
  }

  // Wire UI controls
  document.querySelectorAll("#rangeSeg button").forEach(b => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#rangeSeg button").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      state.rangeDays = Number(b.getAttribute("data-range"));
      renderAll();
    });
  });
  document.getElementById("providerSelect").onchange = () => {
    state.selectedAccount = state.expandedSessionId = null;
    state.modelFilter = "";
    renderAll();
  };
  document.querySelectorAll("#scopeSeg button").forEach(b => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#scopeSeg button").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      state.scope = b.getAttribute("data-scope");
      renderAll();
    });
  });
  document.getElementById("acctFilterHint").addEventListener("click", () => {
    state.selectedAccount = null;
    renderAll();
  });
  document.getElementById("privacyBtn").addEventListener("click", () => {
    state.maskPrivacy = !state.maskPrivacy;
    try { localStorage.setItem("t3_agy_mask_privacy", state.maskPrivacy ? "1" : "0"); } catch (_) {}
    syncPrivacyBtn();
    renderAll();
  });
  syncPrivacyBtn();
  document.getElementById("refreshBtn").addEventListener("click", () => loadData(true));
  document.getElementById("exportBtn").addEventListener("click", () => exportStaticHtml());
  document.getElementById("searchInput").addEventListener("input", e => {
    state.search = e.target.value.trim();
    renderAll();
  });
  document.getElementById("modelSelect").addEventListener("change", e => {
    state.modelFilter = e.target.value;
    renderAll();
  });
  document.getElementById("sortSelect").addEventListener("change", e => {
    state.sortBy = e.target.value;
    renderAll();
  });

  if (rawData) {
    renderAll();
  } else {
    loadData(true);
  }
})();
</script>
</body>
</html>
"""


def render_dashboard_html(initial_data: dict | None = None) -> str:
    payload_js = json.dumps(initial_data, ensure_ascii=False) if initial_data is not None else "null"
    # Prevent accidental </script> termination inside JSON strings
    payload_js = payload_js.replace("</", "<\\/")
    return DASHBOARD_HTML_TEMPLATE.replace("__INITIAL_DATA_PLACEHOLDER__", payload_js)
