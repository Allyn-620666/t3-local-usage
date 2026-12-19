# Contributing · 参与贡献

Run `python -m unittest discover -s tests -v` from the repository root with Python 3.10+. No dependencies or live accounts are required.

For a new log source, isolate parsing in a separate module, document the local paths and units, and include synthetic examples of missing fields and repeated events. Keep unsupported metrics unavailable. Explain how you identify a session and avoid counting duplicates.

请使用合成数据复现问题。报告中注明操作系统、Python 版本、来源、预期和实际行为。请勿附上真实日志、数据库、HTML 导出、账号、访问令牌或包含私人内容的截图。

Use synthetic fixtures only. Keep real logs, databases, HTML exports, account details, tokens and private screenshots out of issues and pull requests.
