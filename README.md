# AVStar Skill

给 AI Agent 用的**番号采集 → 去重选优 → 115 离线下载 → 自动整理**工作流。说一句 `avstar 三上悠亜`，剩下的它自己跑完。

> ⚠️ 面向成年人的技术项目。仅用于下载你有权访问的内容；请遵守你所在地区的法律与网盘服务条款。

```
avstar <演员名>
   │
   ├─ 1. 抓取   sukebei.nyaa.si 全量搜索 → 磁力链接 JSON
   ├─ 2. 选优   正则提番号 (DASS-927) → 同番号多版本打分 → 中文字幕/FHD 优先
   ├─ 3. 下载   CloudDrive2 CreateFolder + AddOfflineFiles → 115 离线
   ├─ 4. 等待   轮询 ListOfflineFilesByPath，报告进度
   └─ 5. 整理   删广告/小文件 → 文件夹改名「番号」→ 视频改名「番号.part1.mkv」
```

整理后的库长这样：

```
/Stars/三上悠亜/
├── DASS-927/
│   └── DASS-927.mkv
└── SSIS-001/
    ├── SSIS-001.part1.mkv
    └── SSIS-001.part2.mkv
```

---

## 环境要求

| 项目 | 要求 | 说明 |
|---|---|---|
| 系统 | macOS / Linux（Windows 用 WSL） | 纯 bash + python3 |
| Python | ≥ 3.9 | `install.sh` 会自动建 `.venv` |
| **CloudDrive2** | 已运行，gRPC 端口开放（默认 `19798`） | 下载动作全部走 CD2，[官网](https://www.clouddrive2.com/) / Docker 均可 |
| **115 网盘账号** | 已在 CD2 里挂载 | 离线下载用的是 115 自己的离线配额，非会员基本加不上任务 |
| 网络 | 能访问 `sukebei.nyaa.si` 与你的 CD2 | 大陆网络通常需要代理 |
| Agent（可选） | 能读 `SKILL.md` 的 agent：pi / Claude Code / 其他 | 不装 agent 也能手动跑 3 个脚本 |

依赖 Python 包：`grpcio`、`protobuf`、`PyYAML`、`requests`、`beautifulsoup4`（见 `requirements.txt`）。

---

## 快速开始

```bash
git clone https://github.com/Bobxyo/avstar-skill.git
cd avstar-skill
./install.sh          # 装依赖 → 链接 skills → 配置向导 → 自检
```

然后在 agent 里说：**`avstar 三上悠亜`**

---

## 配置向导（首次安装，约 10 分钟）

`./install.sh` 会问 4 个问题，全部来自你**自己的** CD2 实例。下面是把这 4 个值拿到手的完整步骤。

### 第 1 步：让 CloudDrive2 跑起来，并挂上 115

1. Docker 一行版（按官方文档替换镜像标签）：

```bash
docker run -d --name clouddrive --restart unless-stopped \
  -p 19798:19798 -p 19797:19797 \
  -v /your/data:/CloudNAS \
  cloudnas/clouddrive2-unstable
```

2. 打开 `http://<你的IP>:19797`，登录/初始化后 **添加云存储 → 115 网盘**（扫码或 cookie 登录）。
3. 等云盘挂载完成，记住它的**挂载路径**，例如 `/115`。这就是后面所有 CD2 路径的起点。

### 第 2 步：创建一个 API Token（给这个 skill 用）

CD2 里 **设置 → API / Token → 新建**：

| 字段 | 填什么 |
|---|---|
| 名称 | `avstar-agent`（随意） |
| 根目录 rootDir | 你想让 skill 能碰到的范围，例如 `/115/Software/Video`。**给窄一点更安全** |
| 权限 | 见下表，缺一项对应 RPC 就会 permission denied |

| 需要的权限 | 用途 |
|---|---|
| `allow_list`, `allow_list_local`, `allow_search`, `allow_view_properties` | 浏览/查目录 |
| `allow_create_folder`, `allow_create_file`, `allow_write` | 建演员文件夹 |
| `allow_add_offline_download`, `allow_list_offline_downloads`, `allow_modify_offline_downloads` | 添加/查看/取消离线任务 |
| `allow_rename`, `allow_move` | 整理改名 |
| `allow_delete` | 删广告/小文件（建议先用 `allow_delete`，别开 `allow_delete_permanently`） |
| `allow_get_mounts`, `allow_get_space_info`, `allow_get_transfer_tasks`, `allow_get_cloud_apis` | 状态查询 |

复制生成的 token 串（形如 `a1b2c3d4-0000-1111-2222-333344445555`）。

### 第 3 步：跑安装脚本，按提示填 4 个值

```bash
./install.sh
```

| 提示 | 示例 | 怎么填 |
|---|---|---|
| `CloudDrive2 gRPC 地址` | `192.168.1.50:19798` | CD2 所在机器的 IP + gRPC 端口；本机就是 `127.0.0.1:19798` |
| `CloudDrive2 API Token` | `a1b2c3d4-…` | 第 2 步复制的 token（输入时不回显） |
| `作品存放目录` | `/Stars` | **相对 token 根目录**的路径，作品库就建在这里 |
| `本地临时文件目录` | `~/.cache/avstar` | 爬取/去重的中间 JSON 存放处，跑完自动清理 |

脚本会**先连一次 CD2 验证**，通了才写配置：

```
→ 正在探测 CD2 服务…
  ✅ token 有效，名称=avstar-agent 根目录=/115/Software/Video
```

写入的东西：

| 文件 | 内容 |
|---|---|
| `~/.config/cd2/config.json` | `{server, token}`，权限 `600` |
| `~/.config/avstar/env` | `AVSTAR_SKILL_DIR` `CD2_SKILL_DIR` `CD2_PY` `AV_ROOT` `AVSTAR_WORKDIR` |

也支持无人值守：

```bash
./install.sh --server 127.0.0.1:19798 --token <TOKEN> --root /Stars --yes
```

### 第 4 步：自检

```bash
. ~/.config/avstar/env
"$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" selftest     # 连通性 + token 权限 + 已挂云盘
"$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" whoami       # token 名称 / 根目录
```

`selftest` 打印 `selftest OK` 且 `GetAllCloudApis count` ≥ 1 就齐了。

---

## 使用

**带 agent**（推荐）：

```
avstar 三上悠亜
```

Agent 会读 `skills/avstar/SKILL.md` 并按步骤执行，中途向你报告：抓到多少条磁力、选中多少番号、离线进度、整理结果。

**不带 agent**，手动跑三步：

```bash
. ~/.config/avstar/env
cd2() { "$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" "$@"; }
A=三上悠亜

"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/scrape_sukebei.py" "$A"          # 1. 抓磁力
"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/dedup_select.py" \
    "$AVSTAR_WORKDIR/avstar_$A/${A}_magnets.json"                     # 2. 去重选优
cd2 CreateFolder "$AV_ROOT" "$A"                                      # 3. 建目录
while read -r u; do cd2 AddOfflineFiles --urls "$u" --toFolder "$AV_ROOT/$A"; done \
    < "$AVSTAR_WORKDIR/avstar_$A/avstar_${A}_urls.txt"
sleep 300 && cd2 --pretty ListOfflineFilesByPath "$AV_ROOT/$A"        # 4. 查进度
"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/organize.py" "$A" \
    "$AVSTAR_WORKDIR/avstar_$A/avstar_${A}_selected.json"             # 5. 生成整理计划
```

第 5 步的清理/改名由 agent 逐文件调用 `cd2 DeleteFile` / `cd2 RenameFile` 执行（`organize.py` 只产出计划）。

---

## 原理

| 步骤 | 脚本 / 工具 | 输出 |
|---|---|---|
| 抓取 | `skills/avstar/scripts/scrape_sukebei.py` | `<演员名>_magnets.json`（含 info_hash、大小） |
| 选优 | `skills/avstar/scripts/dedup_select.py` | `*_selected.json` + `*_urls.txt` |
| 下载/整理 | `skills/cd2/scripts/cd2.py`（226 个 RPC 的 CLI 客户端） | 云盘上的文件夹 |
| 整理计划 | `skills/avstar/scripts/organize.py` | `*_cleanup.json`（删谁、改成什么名） |

**版本评分规则**（同番号取最高分）：

| 特征 | 分 |
|---|---|
| 中文字幕 | +100 |
| `[FHDC]` / `[FHD]` | +50 |
| `[HD]` | +30 |
| `[4K]` / `[8KVR]` | +20 |
| `[UN]` / `UNC`（流出） | +10 |
| `+++`（可信上传者） | +5 |
| ≥ 5 GiB / ≥ 3 GiB | +10 / +5 |
| `Reducing Mosaic` / `破壊版` | **-50** |

**整理规则**：文件夹只留大写番号、视频改名 `<番号>[.partN].<原后缀>`、非视频文件与 < 500MB 文件一律删除、去掉 `gg5.co@`、`hhd800.com@` 等云盘前缀。

---

## 自定义

| 想改什么 | 改哪里 |
|---|---|
| 评分权重（画质/字幕偏好） | `skills/avstar/scripts/dedup_select.py` → `score_version()` |
| 小文件删除阈值（默认 500MB） | `skills/avstar/scripts/organize.py` → `MIN_KEEP_SIZE` |
| 要去掉的云盘前缀 | `skills/avstar/scripts/organize.py` → `CLOUD_PREFIXES` |
| 搜索站点/关键词 | `skills/avstar/scripts/scrape_sukebei.py` → `BASE_URL` |
| 等待时长（默认 5 分钟） | `skills/avstar/SKILL.md` → Step 4 |
| 作品库目录 | `~/.config/avstar/env` 里的 `AV_ROOT` |

---

## 目录结构

```
avstar-skill/
├── install.sh              # 一键安装：依赖 + 链接 skills + 配置向导 + 自检
├── requirements.txt
├── scripts/setup.py        # 配置向导（也可单独跑）
└── skills/
    ├── avstar/
    │   ├── SKILL.md        # 工作流定义（agent 读这个）
    │   └── scripts/        # scrape_sukebei.py / dedup_select.py / organize.py
    └── cd2/
        ├── SKILL.md        # CD2 gRPC 使用手册 + 权限表 + DANGER 警告
        ├── scripts/        # cd2.py（CLI）+ proto/pb2 + 离线回归测试
        └── references/     # CD2 gRPC API 完整指南（中/英）
```

装到 `~/.pi/agent/skills/{avstar,cd2}`（或 `~/.claude/skills/…`，`install.sh` 自动探测）。
把 skill 装进别的目录：`./install.sh --skills-dir /path/to/skills --copy`。

---

## 安全须知

- **token 就是密码**。存在 `~/.config/cd2/config.json`（`600`），不要提交到 git。
- **token 根目录给窄一点**。skill 的所有路径都相对它，删错了也只影响那一块。
- **删除是不可逆的**：整理阶段会真的删文件。建议 115 网盘回收站保持开启；首次跑先用 `--dry-run` 思路——只跑到第 4 步检查结果，再放它整理。
- **`DeleteFiles` 的 protobuf 陷阱**：`MultiFileRequest.path` 是 `repeated string`，用裸字符串构造会被拆成单个字符，`/` 就成了挂载根目录 → 整个库被删。本项目已在 CLI 里加了路径守卫，别绕过 `cd2.py` 手写 protobuf 调用。回归测试：`python3 skills/cd2/scripts/test_path_guard.py`。

---

## 故障排查

| 现象 | 原因 / 修法 |
|---|---|
| `cannot reach/authenticate CD2 ... UNAVAILABLE` | CD2 没起 / gRPC 端口没映射 / IP 错。`nc -vz IP 19798` 试一下 |
| `PERMISSION_DENIED` | token 少勾了权限，回 CD2 设置补上再重新复制 token |
| `AddOfflineFiles` 成功但 115 里没任务 | 115 离线配额用尽 / 非会员 / 磁力无 seed |
| 抓取到 0 条磁力 | 演员名要用日文原名；或需要代理才能访问 sukebei |
| 整理后视频消失 | 主视频 < 500MB 被当成垃圾删了 → 调小 `MIN_KEEP_SIZE` 或用 115 回收站恢复 |
| 想确认 agent 读到了哪个路径 | `. ~/.config/avstar/env && echo "$AV_ROOT" "$AVSTAR_SKILL_DIR"` |

---

## 反馈问题

遇到问题先跑诊断（token / IP 自动打码），把输出贴到 [issue](https://github.com/Bobxyo/avstar-skill/issues/new?template=bug_report.yml)：

```bash
./scripts/collect-diagnostics.sh
```

issue 打开后会自动分诊（打 `permission` / `offline-quota` / `network` / `scrape` / `organize` 标签）并回复对应的排查方向。

---

## License

MIT，见 [LICENSE](LICENSE)。仅限个人研究用途，使用者自行承担合规责任。