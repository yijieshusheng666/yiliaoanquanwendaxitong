"""证据级引用溯源与原文定位（专业模式）。

模块划分：
- parser.py   原文解析：TXT（行号 + 字符偏移）、PDF（页码 + 坐标 + 规范化偏移）
- store.py    SQLite 三表：medical_documents / document_chunks / chunk_locations
- resolver.py 证据定位补全、引用构建与校验、证据详情解析
- schemas.py  对外统一证据数据结构（Pydantic）
"""
