# 部署到阿里云 2核2G

> **状态：已部署上线（2026-10-12）**
> 访问地址 `http://116.62.243.122:8090/`（需在阿里云安全组放行 8090）
> 接口文档 `http://116.62.243.122:8090/docs`
> 验收结果：20 项全部通过（`deploy/verify_online.sh`）
>
> 本文档保留完整步骤，便于日后重建或迁移到新机器。

按顺序执行，每步都给了可直接粘贴的命令。

## 与校园平台共存（同机2G）

这台机器（`116.62.243.122`）**同时跑着两个有真实流量的应用**：

| 服务 | 端口 | 内存 |
|---|---|---|
| 校园综合服务平台 | 80 | uvicorn 134M + celery 58M |
| 在线简历系统 | 8080 | uvicorn 46M |
| **医疗安全问答系统** | **8090** | 约 500-700M |

**因此医疗系统挂 8090，不能用 80**（已被校园平台 `server_name _` 占用）。
详细实况见同目录 `服务器实况.md`。

原手册（校园平台 `docs/部署手册.md` 第113 行那张内存表）**漏算了 Redis 和
campus-worker**，实际占用比账上多 100-150M：

| 系统 | 组件 | 常驻内存 |
|---|---|---|
| 校园平台 | Ubuntu 系统 | ~250M |
| | MySQL 8.0（已调优 128M 池） | ~158M |
| | uvicorn + LangChain | ~134M |
| | campus-worker（Celery 并发 4） | ~58M |
| | Redis（maxmemory 128M / allkeys-lru） | ~7M |
| 在线简历 | uvicorn | ~46M |
| | Nginx | ~16M |
| | **小计** | **约 0.7G** |
| 医疗问答 | FastAPI + LangChain | ~350M |
| | torch CPU 常驻 | 400-500M |
| | 嵌入模型 bge-small | ~150M |
| | Chroma 检索 | ~80M |
| | **小计** | **约 0.7-0.9G** |

**结论：能共存，靠 4G swap 兜底余量。**

> 实测 `available` 约 790MiB。Linux 的 `free` 只显示 81Mi「free」，
> 但那是被文件缓存占着的、随时可回收——**判断够不够用要看 `available`，不要看 `free`**。

### 第 0 步：已完成的内存回收

swap 已从 2G 扩到 **4G**（磁盘 31G 可用，不额外花钱）。这是**零风险**的一档：
不重启任何服务。

**没有采用的两档及原因：**
- `celery --concurrency 4→2`：省 100-150M，但 campus-worker 是校园平台
  简历解析链路的消费者，改动影响在用功能 → 不动
- `MySQL buffer_pool 128M→64M`：省 64M，代价是 MySQL 重启 5-10 秒业务中断
  → 留作后续余量不足时的备选

> 另有 `fwupd` 占 140M，在 ECS 上是 `static` 且无可更新设备，属纯浪费，
> 但属系统服务未纳入本次范围。需要时 `systemctl stop fwupd && systemctl mask fwupd` 可安全释放。

---

## 踩过的坑（全部实测，非推测）

### 1. torch 的 CPU 版在国内三个源都装不上 ★ 最耗时的一个坑

| 源 | 结果 |
|---|---|
| `download.pytorch.org/whl/cpu`（官方 CPU 源） | **国内不通**。pip 挂 7 分钟零字节，`ss` 看不到任何 TCP 连接，看起来像"还在下载"，只在超时后才报错 |
| 阿里云 / 清华的 pypi 源 | **只有 CUDA 版**。`pip install torch` 会拉 `nvidia-cublas`（单个 423MB）等一堆 CUDA 包 |
| `mirrors.aliyun.com/pytorch-wheels/cpu/` | 目录式镜像，pip **不能当index 用**（报 `from versions: none`），但**直链下载可用，实测 21MB/s** |

**可用解法**（已写进 `deploy.sh`，自动匹配 Python 版本 tag）：

```bash
# Ubuntu 22.04 = cp310；其他版本改cpXY
pip install --no-cache-dir \
  'https://mirrors.aliyun.com/pytorch-wheels/cpu/torch-2.2.2%2Bcpu-cp310-cp310-linux_x86_64.whl'
```

**必须先装 torch 再装 requirements.txt**。否则 sentence-transformers 依赖 torch 时，
pip 会自动拉 CUDA 版并带上数 GB 的 nvidia 包。

装完要校验两件事：版本号含 `+cpu`，且 `site-packages` 里没有任何 `nvidia*` 目录。

### 2. numpy 必须钉住 <2

torch 2.2.2 是用 NumPy **1.xABI** 编译的，pip 默认装 numpy 2.2.6 →
导入时报 `Failed to initialize NumPy: _ARRAY_API not found`。

它表现为 **UserWarning，很容易被忽略**，但向量↔numpy 互操作会失败。
`requirements.txt` 已加 `numpy<2` 钉死。

### 3. shell 拼接多行写.env 会吞掉整行

原本用 shell 的 `$'\n'` 拼 Key 再 `sed -i '/^LLM_API_KEY=/d'` 删占位行——
换行在某些环境下失效，Key 变量整体丢失，**脚本报告"已填入"但 `.env` 里根本没那一行**。

已改用 `deploy/sync_llm_env.py` 逐行处理，且在 `deploy.sh` 里加了**硬校验**：
`ONLINE_MODE` 不为 True 就直接退出部署。因为 `ONLINE_MODE = bool(LLM_API_KEY)`
（`app/config.py:74`），Key 缺失时会静默退化成 `app/core/offline.py` 的固定模板——
**不报错、健康检查照样过**，是最容易误判成"部署成功"的情况。

### 4. 本机的端口与配置布局和通用模板不一样

- 80 已被校园平台占用（`server_name _`），8080 是在线简历 → 医疗挂 **8090**
- 配置在 `conf.d/` 而非 `sites-available/`；通用模板里那句
  `rm -f /etc/nginx/sites-enabled/default` **在这台机器上会破坏现有配置**，已删除

### 5. Chroma 遥测噪音刷屏

`chromadb 0.5.23` 与新版 posthog 签名不兼容，日志刷
`Failed to send telemetry event: capture() takes 1 positional argument but 3 were given`。
无害但会淹没真正的错误。已在 systemd 里加 `ANONYMIZED_TELEMETRY=FALSE` 关闭。

---

## 空间账

| 内容 | 体积 | 说明 |
|---|---|---|
| 项目原始体积 | 1.5G | 含 1.1G 重排模型 + 147M node_modules |
| **上传包** | **69M** | 裁剪后，仅原始体积的 4.6% |
| 服务器磁盘总计 | ~8G | 系统 3G + venv 2.5G + 项目 160M + swap 2G |

裁掉的四样：
- `models/bge-reranker-base`（1.1G）—— `config.py:57` 默认 `RERANK_ENABLED=0`，缺失时透明降级
- `frontend/node_modules`（147M）—— 用已构建好的 `dist`，服务器不需要 Node
- `pytorch_model.bin`（92M）—— 与 `model.safetensors` 二选一
- `index/.tmp_chroma_v1`（23M）—— Chroma 构建临时目录，与正式目录内容重复

**没被裁掉的**：`models/bge-small-zh-v1.5`（92M）必须带。`.env` 里若写 HuggingFace
名 `BAAI/bge-small-zh-v1.5`，服务器会去外网下载，而国内连不上 HF。

---

## 第 1 步：服务器首次准备

**本机**执行（新开一个终端窗口，`<IP>` 换成你的服务器公网 IP）：

```bash
scp "D:/求职/医疗安全问答系统/deploy/prep_server.sh" root@<IP>:/tmp/
ssh root@<IP> "bash /tmp/prep_server.sh"
```

这一步做三件不能省的事：
1. **换阿里云镜像源** —— 不换，后面 `pip install` 必然 `ReadTimeoutError`
2. **装 python3-nginx** —— `python3-venv` 必须单独装，Ubuntu 拆出去了
3. **加 2G swap** —— 2G 内存不装依赖时会被 OOM Killer 杀掉，只留一句 `Killed`

同时去阿里云控制台**安全组放行 22 和 80**。8000 不要放行。

---

## 第 2 步：本地打包

本机执行：

```bash
cd "D:/求职/医疗安全问答系统"
python scripts/pack_for_deploy.py
```

输出示例：

```
原始内容合计: 104.9MB
打包产物:69.2MB  ->  deploy/medsafe-20261012-110520.tar.gz
```

> 如果提示 `frontend/dist 不存在`，先 `cd frontend && npm run build`。

---

## 第 3 步：上传并解压

本机执行（注意 `<IP>` 替换）：

```bash
scp "D:/求职/医疗安全问答系统/deploy/medsafe-20261012-110520.tar.gz" root@<IP>:/tmp/
```

服务器上执行：

```bash
mkdir -p /opt/medsafe
tar -xzf /tmp/medsafe-*.tar.gz -C /opt/medsafe
cd /opt/medsafe && ls
```

应该看到：`app  data  deploy  frontend  index  models  requirements.txt  run.py  scripts  tests`

---

## 第 4 步：填 API Key

**最容易卡住的一步。** 模板里的 Key 是占位符，不填的话问答会退化成固定模板（`app/core/offline.py`），不报错但答得很机械。

服务器上执行（`sk-` 开头那行换成你本地 `.env` 里的真实值）：

```bash
cd /opt/medsafe
sed -i 's|^LLM_API_KEY=.*|LLM_API_KEY=sk-你的真实Key|' .env.production.example
cp .env.production.example .env
grep '^LLM_API_KEY=' .env | cut -c1-20
```

确认输出是 `LLM_API_KEY=sk-xxxx...` 而不是占位符文本。

> 顺手核对一下别把密钥贴到聊天记录或截图里。

---

## 第 5 步：部署

服务器上执行（用 `nohup`，否则 Web Terminal 断连会把进程一起杀掉）：

```bash
cd /opt/medsafe
nohup bash deploy/deploy.sh > /tmp/deploy.log 2>&1 &
tail -f /tmp/deploy.log
```

装依赖那一步会跑几分钟，看到 `[deploy] 6/6` 后按 `Ctrl+C` 退出 `tail`（不影响后台任务）。

成功输出：

```
[deploy] 6/6 重启服务并健康检查
  健康检查: {"status":"ok",...,"env":"prod"}
  前端:      http://<服务器IP>/
  接口文档:  http://<服务器IP>/docs
```

---

## 第 6 步：验收

| # | 动作 | 通过标准 |
|---|---|---|
| 1 | `curl http://127.0.0.1:8000/api/health` | 返回 `{"status":"ok"}` |
| 2 | 浏览器开 `http://<IP>` | 页面渲染正常 |
| 3 | 开 `http://<IP>/docs` | Swagger 文档能打开 |
| 4 | 注册并登录 | 进首页（SQLite 可写） |
| 5 | 提问一个药品问题 | **逐字**出现答案，不是整段蹦出 |
| 6 | 看服务端日志 | `API 请求完成`，无 Chroma 重建 |

第 5 条最关键：整段蹦出说明 Nginx 缓冲了 SSE，检查 `nginx.conf` 里 `proxy_buffering off` 是否生效。

---

## 更新代码

**不要 `rm -rf /opt/medsafe`** —— `.env` 不在版本库里，会被一起删掉。

本机：

```bash
python scripts/pack_for_deploy.py
scp deploy/medsafe-最新.tar.gz root@<IP>:/tmp/
```

服务器：

```bash
tar -xzf /tmp/medsafe-最新.tar.gz -C /opt/medsafe   # 覆盖，.env 保留
cd /opt/medsafe && bash deploy/deploy.sh
```

---

## 排查

| 现象 | 真因 | 解决 |
|---|---|---|
| `pip install` 报 `Killed` | 内存不足被 OOM | 跑过 `prep_server.sh` 加 swap 了吗 |
| `ReadTimeoutError: files.pythonhosted.org` | 没换源 | 检查 `/etc/pip.conf` |
| 磁盘写满 | 装了 CUDA 版 torch | 见下方「瘦身」 |
| 首次访问超时几十分钟 | 索引在重建 | 查日志有没有「检测到向量索引缺失」，见下方 MANIFEST 说明 |
| SSE 整段蹦出 | Nginx 缓冲 | 确认 `proxy_buffering off` |
| 打开是 "Welcome to nginx!" | 默认站点没删 | `rm -f /etc/nginx/sites-enabled/default`（deploy.sh 已处理） |
| `ensurepip is not available` | 缺 python3-venv | `apt install -y python3-venv` |
| `Permission denied (publickey)`且不弹密码 | root 默认只收密钥 | 改 `sshd_config.d/00-` 文件，不是主文件 |

### MANIFEST 路径改写（deploy.sh 已自动处理）

`data/L3_index/build_manifest.json` 里 `path` 字段写的是构建机器的绝对路径
（本地是 `D:\medsafe_index\chroma_v1`）。换机器后该路径不存在，
`index_versioning.resolve_index_dir()` 会判定目录不完整而回退，
`index_is_ready()` 随之返回 False，**API 启动时触发全量索引重建**。

`deploy.sh` 第 3 步会自动把它改写成 `/opt/medsafe/index/chroma_v1`。
日志里出现 `改写索引路径` 是正常的。

### 进一步瘦身（磁盘吃紧时）

```bash
# 删构建缓存，通常能省 1-2G
rm -rf /root/.cache/pip /opt/medsafe/.venv/lib/python3*/site-packages/torch/test
apt autoremove -y && apt clean
df -h
```

日志轮转（避免日志涨满磁盘）：

```bash
journalctl --vacuum-size=50M
```

---

## 2G 内存下的取舍

| 项 | 状态 | 原因 |
|---|---|---|
| 重排（CrossEncoder） | **关闭** | 1.1G fp32 模型加载会 OOM。检索走「向量 + BM25」融合排序，功能完整，少一层精排 |
| uvicorn workers | **1** | Chroma client 与内存状态在进程内，多 worker 会重复加载嵌入模型 |
| 数据库 | SQLite | 够用，且省掉 MySQL 的 400M 磁盘与运维成本 |
| 索引构建 | 随包上传 | 2核2G 现场构建 101 份PDF 要几十分钟 |

如果以后要开重排，最低需要 4G 内存，且要把 `bge-reranker-base` 重新部署到服务器。

---

## 面试可讲的点

这套部署里有三个能拿出来讲的设计取舍：

1. **重排模型按需加载** —— `rerank.py` 用模块级全局变量做懒加载，且模型缺失时
   `return` 原顺序透明降级，不抛异常。所以部署时可以不带1.1G 权重，
   功能只降级不中断。
2. **嵌入模型必须离线** —— 本地放`models/bge-small-zh-v1.5` 而不是走 HuggingFace 名，
   因为国内连不上 HF。这是个很实际的工程约束。
3. **索引与代码分离 + MANIFEST 治理** —— 物理索引用版本目录管理，
   MANIFEST 记录语料指纹，指纹变了才重建，避免无谓的重复嵌入计算。