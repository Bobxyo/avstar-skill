---
name: avstar
version: 1.0.0
description: "AV女优番号全自动采集+离线下载+文件整理工作流。在 sukebei.nyaa.si 搜索演员，按番号去重，优先选高清/中文字幕版本，通过 CloudDrive2 建立文件夹并添加115离线下载，5分钟后检查下载状态并整理文件（删除广告、规范命名）。触发词：avstar、AV下载、女优番号下载、演员种子下载。使用方式：avstar <演员名字>。"
metadata:
  requires:
    bins: ["python3", "bash"]
    skills: ["cd2"]
    config: ["~/.config/avstar/env", "~/.config/cd2/config.json"]
---

# AVStar — AV女优番号全自动采集下载工作流

> 对指定女优执行：搜索抓取 → 番号去重选优 → CD2离线下载 → 等待完成 → 文件整理 五步全流程。

## 前置条件

1. 已运行仓库根目录的 `./install.sh`（安装依赖 + 写入配置）。
2. 每个 shell 会话先加载环境变量：

```bash
. ~/.config/avstar/env
AVSTAR="$AVSTAR_SKILL_DIR"; CD2PY="$CD2_PY"
cd2() { "$CD2PY" "$CD2_SKILL_DIR/scripts/cd2.py" "$@"; }
```

| 变量 | 含义 |
|---|---|
| `$AVSTAR` | 本 skill 目录 |
| `$CD2_SKILL_DIR` | cd2 skill 目录（`$CD2_SKILL_DIR/SKILL.md` 是 CD2 gRPC API 手册，遇到不熟悉的 RPC 先查它） |
| `$CD2PY` | 装了依赖的 python |
| `$AV_ROOT` | 作品库目录（相对 CD2 token 根目录，默认 `/Stars`） |
| `$AVSTAR_WORKDIR` | 本地临时文件目录（默认 `~/.cache/avstar`） |

## 工作流概览

```
{演员名字} ─► Step 1: sukebei.nyaa.si 全量搜索抓取磁力链接
                   │
                   ▼
              Step 2: 按番号去重，高分版本（中文字幕 + FHD/HD）优先
                   │
                   ▼
              Step 3: CD2 创建演员文件夹 + AddOfflineFiles 批量添加
                   │
                   ▼
              Step 4: 等待5分钟后检查下载状态
                   │
                   ▼
              Step 5: 清理整理 — 删广告文件、重命名，确认最终结果
```

## Step 1: 搜索抓取磁力链接

使用 `scripts/scrape_sukebei.py` 从 sukebei.nyaa.si 全量搜刮。

```bash
"$CD2PY" "$AVSTAR/scripts/scrape_sukebei.py" "<演员名字>"
```

脚本输出 JSON（保存到 `$AVSTAR_WORKDIR/avstar_<演员名>/<演员名>_magnets.json`），包含所有磁力链接、标题、大小、info_hash。

每次先确认网络可达（200），逐页爬取直到无结果，单页结果通常最多 75 条。

## Step 2: 番号去重 & 版本精选

使用 `scripts/dedup_select.py`（输入 magnets 路径即上一步打印的输出路径）：

```bash
"$CD2PY" "$AVSTAR/scripts/dedup_select.py" "$AVSTAR_WORKDIR/avstar_<演员名>/<演员名>_magnets.json"
```

**去重规则**：
- 正则 `([A-Z]+-\d+)` 提取番号（如 DASS-927、IPZZ-758）
- 同番号多版本按评分选择最优版

**评分标准（越高越优先）**：
| 特征 | 加分 |
|------|------|
| 中文字幕 / 中文字中 | +100 |
| [FHDC] / [FHD] / ++++ [FHD | +50 |
| [HD] | +30 |
| [4K] / [8KVR] | +20 |
| [UN] / UNC（流出版） | +10 |
| +++（可信上传者） | +5 |
| ≥ 5 GiB | +10 |
| ≥ 3 GiB | +5 |
| Reducing Mosaic / 破壊版 | **-50** |

输出到 workdir 下的 `avstar_<演员名>_selected.json`（精选）和 `avstar_<演员名>_urls.txt`（纯磁力链接，供 CD2 导入）。

## Step 3: CD2 离线下载

> **注意**: 所有 CD2 路径都相对 **token 根目录**。作品统一写在 `$AV_ROOT` 下（默认 `/Stars`），所有路径都以 `$AV_ROOT/<演员名>` 开头，勿直接建在根目录 `/`。

```bash
# 创建演员文件夹（在作品库目录下）
cd2 CreateFolder "$AV_ROOT" "<演员名>"

# 批量添加离线任务
while read url; do
    cd2 AddOfflineFiles --urls "$url" --toFolder "$AV_ROOT/<演员名>"
done < "$AVSTAR_WORKDIR/avstar_<演员名>/avstar_<演员名>_urls.txt"
```

从 selected JSON 提取磁力 URL 列表逐一添加（RPC 不支持批量 URLs）。

## Step 4: 等待 & 检查下载状态

```bash
# 等待 5 分钟
sleep 300

# 检查
cd2 --pretty ListOfflineFilesByPath "$AV_ROOT/<演员名>"
```

解析输出：
- `status: 1` = 下载中
- `status: 2` = 已完成
- `percendDone` = 进度百分比

对于未完成的，告知用户当前进度和预估剩余时间（后续可轮询直到全部完成）。

## Step 5: 文件整理
```bash
export CD2_CONFIRM=1
# 1. 扫描子目录文件
cd2 GetSubFiles "$AV_ROOT/<演员名>"        # 列出子文件夹
cd2 GetSubFiles "$AV_ROOT/<演员名>/<番号>"  # 列出文件内部

# 2. 重命名番号文件夹 → 仅保留番号（大写），不附加 字幕/画质/无码 等任何后缀
#    示例：DASS-927 → DASS-927（不再加 _中文字幕 / _UNC）

# 3. 清理垃圾文件（两个维度并行）：
#    a. 所有非视频文件（.url / 论坛文宣目录 / 广告mp4 / 图片 / 压缩包 / 字幕等）一律删除
#    b. 所有小于 500MB 的文件（无论类型）一律删除
#    ── 最终每个番号目录只保留：主视频文件（单个或分片），其余全清
#    ⚠ 删除必须走 CLI 单文件接口：cd2 DeleteFile "<绝对路径>"
#      绝不可手写 clouddrive_pb2.MultiFileRequest(path="...")：path 是 repeated
#      字段，传字符串会被拆成单字符，'/' 即挂载根目录 → 整个演员库被删。
#      详见 cd2 skill 的 Safety/DANGER 与 scripts/test_path_guard.py

# 4. 重命名视频文件为规范名称：
#    - 单段：<番号>.<后缀名>（如 DASS-927.mkv），不含任何其他信息
#    - 多段：<番号>.part1.<后缀名>、<番号>.part2.<后缀名> ...
#    - 先去云盘前缀（gg5.co@、hhd800.com@、twojav.com@ 等）
#    - 保留原始后缀名（mp4/mkv/avi 等），不强制转成 .mp4
```
## Step 6: 清理临时文件
任务全部完成后，删除 workdir 下的所有临时文件（magnets/selected/urls/cleanup JSON 等），保持系统整洁。
```bash
rm -rf "$AVSTAR_WORKDIR/avstar_<演员名>"
```
## 最终确认
执行完成后，汇总列出所有处理完成的番号、画质、大小。

**整理后命名规范**：
- 文件夹：仅番号大写（如 `DASS-927`），无任何字幕/画质/无码后缀
- 单段视频：`<番号>.<后缀名>`（如 `DASS-927.mkv`）
- 多段视频：`<番号>.part1.<后缀名>`、`<番号>.part2.<后缀名>`...

## 错误处理

- 网络请求超时 → 重试（最多1次）
- CD2 离线任务添加失败 → 记录错误并继续下一个
- 部分未完成 → 标注并提示"等待更久或手动检查"
- 登录墙/反爬 → 不处理（sukebei 无墙）

## 文件结构

```
skills/avstar/
├── SKILL.md                  ← 当前文件
└── scripts/
    ├── scrape_sukebei.py     ← sukebei 爬虫（产出 magnets JSON）
    ├── dedup_select.py       ← 番号去重 + 版本评分（产出 selected JSON / urls.txt）
    └── organize.py           ← 生成整理计划（清理/改名清单，由 agent 执行 CD2 调用）
skills/cd2/                   ← 依赖 skill：CD2 gRPC 客户端 + 226 个 RPC 手册
```