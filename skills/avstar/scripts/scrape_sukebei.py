#!/usr/bin/env python3
"""
scrape_sukebei.py — 从 sukebei.nyaa.si 搜索指定演员的全部磁力链接
用法: python3 scrape_sukebei.py "<演员名>"

输出: ~/avstar_<演员名>_magnets.json
"""

import requests
from bs4 import BeautifulSoup
import re
import json
import sys
import os
import time
import tempfile
from urllib.parse import quote


def workdir(actor_name: str) -> str:
    """ABSOLUTE work dir for per-actor artifacts.
    Uses $AVSTAR_WORKDIR if set, else a temp dir under the system cache.
    NEVER writes into the user's home root."""
    d = os.environ.get('AVSTAR_WORKDIR')
    if d:
        d = os.path.join(d, f'avstar_{actor_name}')
    else:
        d = os.path.join(os.path.expanduser('~/.cache/avstar'), f'avstar_{actor_name}')
    os.makedirs(d, exist_ok=True)
    return d

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

BASE_URL = "https://sukebei.nyaa.si/?f=0&c=0_0&q="


def save_magnets(actor_name: str, all_magnets: list) -> str:
    wd = workdir(actor_name)
    outpath = os.path.join(wd, f"{actor_name}_magnets.json")
    with open(outpath, 'w', encoding='utf-8') as f:
        json.dump(all_magnets, f, ensure_ascii=False, indent=2)
    print(f"💾 已保存到 {outpath}", file=sys.stderr)
    return outpath


def scrape(actor_name: str) -> dict:
    """Scrape all pages for given actor, return raw magnet data.

    Network failures on a page are retried up to MAX_PAGE_ATTEMPTS times with
    backoff; if the page still fails, keep whatever was scraped so far instead
    of discarding everything.
    """
    encoded = quote(actor_name)
    all_magnets = []
    MAX_PAGE_ATTEMPTS = 5

    for page_num in range(1, 50):  # safety limit
        url = f"{BASE_URL}{encoded}" if page_num == 1 else f"{BASE_URL}{encoded}&p={page_num}"
        print(f"📡 抓取第 {page_num} 页...", file=sys.stderr)
        resp = None
        for attempt in range(MAX_PAGE_ATTEMPTS):
            try:
                resp = requests.get(url, headers=HEADERS, timeout=30)
                break
            except requests.RequestException as e:
                print(f"  ⚠️ 网络错误 (attempt {attempt+1}/{MAX_PAGE_ATTEMPTS}): {e}", file=sys.stderr)
                time.sleep(5 * (attempt + 1))
        if resp is None:
            print(f"  ❌ 第 {page_num} 页最终失败，保留已抓取的 {len(all_magnets)} 条", file=sys.stderr)
            break

        if resp.status_code != 200:
            print(f"  状态码 {resp.status_code}，停止", file=sys.stderr)
            break

        if "no results" in resp.text.lower():
            print("  无更多结果", file=sys.stderr)
            break

        soup = BeautifulSoup(resp.text, 'html.parser')
        rows = soup.select('table.torrent-list tr')
        found = 0

        for row in rows:
            magnet_link = row.select_one('a[href^="magnet:"]')
            if not magnet_link:
                continue
            found += 1
            magnet_url = magnet_link.get('href', '')

            # Title
            title_link = row.select_one('td[colspan="2"] a[href^="/view/"]')
            if not title_link:
                title_link = row.select_one('a[href^="/view/"]')
            title = title_link.get('title', title_link.get_text(strip=True)) if title_link else ''

            # Size
            size = 'Unknown'
            for td in row.select('td.text-center'):
                txt = td.get_text(strip=True)
                if 'GiB' in txt or 'MiB' in txt or 'KiB' in txt:
                    size = txt
                    break

            # Info hash
            hash_match = re.search(r'btih:([a-fA-F0-9]+)', magnet_url)
            info_hash = hash_match.group(1) if hash_match else ''

            # Magnet name
            dn_match = re.search(r'dn=([^&]+)', magnet_url)
            magnet_name = requests.utils.unquote(dn_match.group(1)) if dn_match else ''

            all_magnets.append({
                "title": title,
                "magnet_url": magnet_url,
                "info_hash": info_hash,
                "size": size,
                "magnet_name": magnet_name,
            })

        print(f"  找到 {found} 条磁力", file=sys.stderr)
        if found == 0:
            break

    print(f"\n✅ 共抓取 {len(all_magnets)} 条磁力链接", file=sys.stderr)

    save_magnets(actor_name, all_magnets)

    return all_magnets


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python3 scrape_sukebei.py \"演员名\"", file=sys.stderr)
        sys.exit(1)
    actor = sys.argv[1]
    scrape(actor)