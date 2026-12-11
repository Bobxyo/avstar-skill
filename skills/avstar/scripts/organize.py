#!/usr/bin/env python3
"""
organize.py — CD2离线下载完成后清理整理文件
用法: python3 organize.py <演员名> <selected_json_path>

读取 selected JSON 获取番号列表，为每个番号子目录生成整理计划：

整理规则（v2）：
1. 番号文件夹重命名为仅保留番号（大写），不附加 字幕/画质/无码 等任何后缀
2. 视频文件命名为 <番号>.<后缀名>（单段）或 <番号>.part#.<后缀名>（多段）
3. 清理垃圾文件：仅保留主视频文件（单个或分片），其余 <500MB 或非视频文件全部删除

注意：此脚本生成整理计划，实际 CD2 调用（删除/重命名）由 Agent 执行。
"""

import json
import re
import sys
import os

# 视频文件扩展名
VIDEO_EXTS = {'.mp4', '.mkv', '.avi', '.wmv', '.ts', '.m2ts', '.mov'}

# 垃圾文件删除阈值：所有小于该体积（字节）的文件一律删除
MIN_KEEP_SIZE = 500 * 1024 * 1024  # 500MB

# 云盘前缀（重命名时从文件名中去除）
CLOUD_PREFIXES = [
    'gg5.co@',
    'hhd800.com@',
    'twojav.com@',
    'xcc.xyz@',
    'hdd800.com@',
]

SERIES_PATTERN = re.compile(r'([A-Z]+-\d+)', re.IGNORECASE)


def clean_filename(name: str) -> str:
    """Strip cloud prefixes from filename."""
    for pf in CLOUD_PREFIXES:
        if name.startswith(pf):
            return name[len(pf):]
    return name


def is_video(name: str) -> bool:
    """Check if a filename is a video file by extension."""
    _, ext = os.path.splitext(name)
    return ext.lower() in VIDEO_EXTS


def is_part_file(name: str) -> bool:
    """Check if a filename indicates a multi-part video (part1/part2/pt1/cd1...)."""
    base = os.path.splitext(name)[0]
    return bool(re.search(r'(?i)(part|pt|cd|disc)\s*[-_. ]?\d+', base))


def video_sort_key(name: str):
    """Sort video files: extract part number for ordering (0 for single files)."""
    base = os.path.splitext(name)[0]
    m = re.search(r'(?i)(?:part|pt|cd|disc)\s*[-_. ]?(\d+)', base)
    return int(m.group(1)) if m else 0


def plan_cleanup(actor: str, selected_path: str) -> list:
    """Generate cleanup plan per series directory."""
    with open(selected_path, 'r', encoding='utf-8') as f:
        selected = json.load(f)

    plan = []
    for code, info in sorted(selected.items()):
        code = code.upper()  # 番号一律大写

        item = {
            "code": code,
            "folder": code,           # 文件夹仅保留番号，无任何后缀
            "deletes": [              # 删除规则说明（Agent 实际扫描目录后按此执行）
                "所有非视频文件（.url/图片/压缩包/字幕/广告mp4等）",
                "所有体积 < 500MB 的文件（无论类型）",
            ],
            "renames": [],            # 实际重命名由 Agent 扫描后填写
            "target_filename": None,
        }

        # 目标视频名前缀：仅番号
        item["target_filename"] = code + ".<后缀名>"

        plan.append(item)

    return plan


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python3 organize.py <演员名> <selected_json>")
        sys.exit(1)

    actor = sys.argv[1]
    spath = sys.argv[2]
    plan = plan_cleanup(actor, spath)

    print(f"# 整理计划 for {actor}:")
    for p in plan:
        print(f"#   {p['code']} → 文件夹 '{p['folder']}'")
        print(f"#     视频命名 → {p['target_filename']}（多段为 .part1/.part2...）")
        print(f"#     删除 → {p['deletes']}")

    # 输出计划 JSON 供下游使用
    wd = os.environ.get('AVSTAR_WORKDIR')
    if not wd:
        wd = os.path.join(os.path.expanduser('~/.cache/avstar'), actor)
    os.makedirs(wd, exist_ok=True)
    out = os.path.join(wd, f'avstar_{actor}_cleanup.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"💾 整理计划 → {out}", file=sys.stderr)
    # 删除 selected_json 临时文件
    try:
        os.remove(spath)
        print(f"🗏 已清理临时文件: {spath}", file=sys.stderr)
    except OSError:
        pass