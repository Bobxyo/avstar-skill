#!/usr/bin/env python3
"""
dedup_select.py — 番号去重 & 高分版本精选
用法: python3 dedup_select.py <magnets_json_path>

输出: <workdir>/avstar_<演员名>_selected.json (精选)
      <workdir>/avstar_<演员名>_urls.txt  (纯磁力链接，供 CD2 批量导入)
环境: AVSTAR_WORKDIR=<path> 可覆盖工作目录，默认 ~/.cache/avstar/<演员名>
"""

import json
import re
import sys
import os
from collections import defaultdict

SERIES_PATTERN = re.compile(r'([A-Z]+-\d+)')


def score_version(m: dict) -> int:
    """Score a magnet entry; higher = better choice."""
    title = m.get('title', '')
    score = 0

    # Chinese subtitles king
    if '中文字幕' in title:
        score += 100

    # Quality tier
    if re.search(r'\[FHDC?\]', title) or '+++' in title and '[FHD]' in title:
        score += 50
    elif '[HD]' in title or '+++' in title and '[HD]' in title:
        score += 30
    elif 'HD' in title:
        score += 20

    # 4K / 8KVR
    if '[4K]' in title or '[8KVR]' in title:
        score += 20

    # Trusted uploader
    if '+++' in title:
        score += 5

    # UN / UNC leaked
    if '[UN]' in title or 'UNC' in title:
        score += 10

    # Penalize low-quality versions
    if 'Reducing Mosaic' in title or '破壊版' in title:
        score -= 50

    # Size bonus
    size_str = m.get('size', '')
    try:
        if 'GiB' in size_str:
            val = float(size_str.replace(' GiB', ''))
            if val >= 5:
                score += 10
            elif val >= 3:
                score += 5
    except ValueError:
        pass

    return score


def dedup(magnets_path: str) -> dict:
    # 推导演员名：文件名形如 avstar_<演员名>_magnets.json 或 <演员名>_magnets.json
    base = os.path.basename(magnets_path)
    stem = base[:-len('_magnets.json')] if base.endswith('_magnets.json') else os.path.splitext(base)[0]
    actor = stem[len('avstar_'):] if stem.startswith('avstar_') else stem

    with open(magnets_path, 'r', encoding='utf-8') as f:
        all_magnets = json.load(f)

    print(f"📊 共 {len(all_magnets)} 条磁力待去重", file=sys.stderr)

    # Group by series code
    groups = defaultdict(list)
    for m in all_magnets:
        match = SERIES_PATTERN.search(m.get('title', ''))
        if match:
            code = match.group(1)
            groups[code].append(m)

    # Pick best per series
    best = {}
    skipped = 0
    for code, versions in groups.items():
        if len(versions) == 1:
            best[code] = versions[0]
        else:
            # sort by score desc, pick top
            versions.sort(key=score_version, reverse=True)
            best[code] = versions[0]
            # count "score" for clarity
            skipped += len(versions) - 1

    print(f"📌 {len(groups)} 个唯一番号，剔除 {skipped} 个劣质版本", file=sys.stderr)
    print(f"✅ 精选 {len(best)} 个", file=sys.stderr)

    for code in sorted(best):
        m = best[code]
        sc = score_version(m)
        has_cn = '✅中字' if '中文字幕' in m.get('title', '') else '  --'
        print(f"  {code} | 得分{sc:3d} | {has_cn} | {m.get('size','?'):>8s} | {m.get('title','')[:60]}", file=sys.stderr)

    # Save selected JSON
    wd = os.environ.get('AVSTAR_WORKDIR')
    if wd:
        wd = os.path.join(wd, f'avstar_{actor}')   # 与 scrape_sukebei.py 的 workdir() 布局一致
    else:
        wd = os.path.join(os.path.expanduser('~/.cache/avstar'), f'avstar_{actor}')
    os.makedirs(wd, exist_ok=True)
    selected_path = os.path.join(wd, f'avstar_{actor}_selected.json')
    urls_path = os.path.join(wd, f'avstar_{actor}_urls.txt')

    selected = {code: m for code, m in best.items()}
    with open(selected_path, 'w', encoding='utf-8') as f:
        json.dump(selected, f, ensure_ascii=False, indent=2)

    # Also write URLs
    with open(urls_path, 'w', encoding='utf-8') as f:
        for code in sorted(best):
            f.write(best[code]['magnet_url'] + '\n')

    print(f"💾 精选结果 → {selected_path}", file=sys.stderr)
    print(f"💾 磁力列表 → {urls_path} ({len(best)} 行)", file=sys.stderr)
    # 仅当输入 magnets 与输出同目录（即 workdir 内的临时文件）时才删除
    if os.path.dirname(os.path.abspath(magnets_path)) == os.path.abspath(wd):
        try:
            os.remove(magnets_path)
            print(f"🗄️ 已清理临时文件: {magnets_path}", file=sys.stderr)
        except OSError:
            pass
    return best


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python3 dedup_select.py <magnets_json_path>")
        sys.exit(1)
    dedup(sys.argv[1])