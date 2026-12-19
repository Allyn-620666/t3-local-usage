# T3 Local Usage · 流量明细

[English](README.en.md) · [快速开始](#快速开始) · [接入 T3](#接入-t3) · [贡献指南](CONTRIBUTING.md) · [MIT](LICENSE)

**哪段会话消耗了最多 Token？切换模型后，首字要等多久？** 流量明细从本机日志生成交互看板，支持 Antigravity 和 GPT/Codex。你可以按来源、实例和时间查看用量，再展开会话核对每次请求。

只需 Python 3.10 或更高版本，使用标准库。无需 API Key、代理转发或在线配额查询。独立看板可直接使用，T3 桌面集成可以按需安装。

## 快速开始

下载仓库 ZIP 并解压，或用 Git 克隆项目。在包含 `agy_local_usage.py` 的目录运行以下命令。

```bash
python agy_local_usage.py --serve --open
```

浏览器会打开 [本机看板](http://127.0.0.1:18791)。Windows 也可以双击 [启动脚本](scripts/start_local_dashboard_win.bat)。按 **Ctrl+C** 停止服务。若系统使用 `python3`，请相应替换命令中的 `python`。

| 想做什么 | 操作 |
| --- | --- |
| 找出本周用量最高的会话 | 选「近 7 天」，点实例卡片，再按总 Token 排序 |
| 看某个模型的消耗 | 在模型区查看请求数和 Token。会话区筛选会保留使用过该模型的整段会话 |
| 追查响应慢的原因 | 展开 Antigravity 会话，对照首字延迟和总耗时。两者都不是网络 Ping |
| 查看已停用的实例 | 选择「含历史实例」 |
| 查看终端摘要 | `python agy_local_usage.py` |
| 生成离线快照 | `python agy_local_usage.py --export-html` |

## 数据如何统计

| | Antigravity | GPT · Codex |
| --- | --- | --- |
| 数据来源 | T3 的 ACP 会话数据库和本地日志 | Codex 当前及归档的 rollout 日志，包括 T3 以外的会话 |
| 归属 | 按 T3 实例目录识别 | 按原生会话 ID 匹配 T3 实例。没有唯一匹配时归入「未关联」 |
| Token | 输入、缓存、输出、思考 | 输入、缓存、输出、推理 |
| 性能 | 有时间戳时显示首字延迟、耗时和估算输出速度 | 缺少可靠时间戳时显示 `--` |
| 费用及配额 | 内置参考单价估算费用，可选读取 Cockpit 本地配额历史 | 不估算费用或配额 |

- **实例和账号**。同一个实例可能先后登录多个账号。当前绑定无法证明历史请求使用了哪个账号。
- **避免重复计数**。Codex 优先读取逐次记录，同一文件没有这类记录时才回退到旧版用量事件。缓存命中属于输入，推理属于输出，两项都不会再加一次。
- **时间和费用**。「今日」从 UTC+8 零点开始，近 7 天和 30 天按滚动窗口统计。费用仅供对照，未知模型可能使用默认单价，不能用于对账。
- **数据缺失**。没有可用日志时看板可能为空。先确认数据目录，完成一次请求后再刷新。上游日志格式变化也可能影响解析。

## 接入 T3

### MCP 服务

在支持 stdio 的客户端添加服务。将示例路径改为本机脚本的绝对路径。

```json
{
  "mcpServers": {
    "agy-local-usage": {
      "command": "python",
      "args": ["/absolute/path/to/t3-local-usage/mcp_server.py"]
    }
  }
}
```

调用 `show_agy_usage_dashboard` 查看摘要。支持 MCP Apps 的客户端还可展示交互界面。调用 `get_agy_session_requests` 时使用看板返回的 `conv_id`，保留可能存在的 `codex:` 前缀。

### 桌面面板（实验性）

**这一步会修改 T3 安装目录中的 `app.asar`。** 已在 Windows 的 T3 Code Beta 0.1.16 安装包副本上测试。其他版本和平台尚未验证。先保存工作并完全退出 T3，保留项目目录和原版备份。

```bash
python patch_t3_panel.py --dry-run-test
python patch_t3_panel.py --apply
```

重开 T3，按 **Alt+U**，或点击右侧的「流量明细」。拖动按钮可保存位置，右键复位。升级后可能需要重新测试并安装。要还原，请退出 T3 后运行 `python patch_t3_panel.py --restore`。

## 本地数据与隐私

扫描器只读源日志，另写增量缓存。独立服务仅监听本机回环地址。界面默认对部分标识打码，终端摘要可能显示完整信息。

**打码只改变显示。** HTML 快照、JSON、缓存和 MCP 界面数据可能含完整账号、会话标题、项目名及请求明细。不要公开这些文件。MCP 工具结果可能进入客户端或模型上下文。若只希望自己查看，使用独立看板。

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `T3_USERDATA_DIR` | `~/.t3/userdata` | T3 实例和会话映射 |
| `CODEX_HOME` | `~/.codex` | Codex 日志根目录 |
| `COCKPIT_TOOLS_DIR` | `~/.cockpit_tools` | 可选配额历史 |
| `T3_AGY_CACHE_DIR` | `~/.t3-agy-local-usage` | 缓存及默认导出目录 |
| `T3_APP_ASAR` | 自动查找 | 仅桌面补丁需要 |

这是独立社区项目，与 T3 Code、OpenAI、Google 和 Cockpit Tools 无官方隶属关系。欢迎用[合成数据提交测试和新来源适配](CONTRIBUTING.md)。
