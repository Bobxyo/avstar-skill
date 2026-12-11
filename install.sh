#!/usr/bin/env bash
# AVStar skill installer: python deps + copy/link skills + config wizard + selftest
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR=""; MODE="link"
usage() { sed -n '2,4p' "$0"; echo "usage: ./install.sh [--skills-dir DIR] [--copy] [setup.py args...]"; }

ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --skills-dir) SKILLS_DIR="$2"; shift 2 ;;
    --copy) MODE="copy"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done

command -v python3 >/dev/null || { echo "需要 python3 (>=3.9)"; exit 1; }

echo "==> 1/4 安装 Python 依赖到 .venv"
python3 -m venv "$REPO/.venv"
"$REPO/.venv/bin/pip" -q install --upgrade pip
"$REPO/.venv/bin/pip" -q install -r "$REPO/requirements.txt"

if [[ -z "$SKILLS_DIR" ]]; then
  for d in "$HOME/.pi/agent/skills" "$HOME/.claude/skills" "$HOME/.agents/skills"; do
    [[ -d "$d" ]] && SKILLS_DIR="$d" && break
  done
  SKILLS_DIR="${SKILLS_DIR:-$HOME/.pi/agent/skills}"
fi
mkdir -p "$SKILLS_DIR"
echo "==> 2/4 安装 skills 到 $SKILLS_DIR ($MODE)"
for s in avstar cd2; do
  if [[ -e "$SKILLS_DIR/$s" && ! -L "$SKILLS_DIR/$s" ]]; then
    mv "$SKILLS_DIR/$s" "$SKILLS_DIR/$s.bak-$(date +%Y%m%d%H%M%S)"
    echo "    已有目录已备份: $s -> $s.bak-*"
  fi
  rm -rf "${SKILLS_DIR:?}/$s"
  if [[ "$MODE" == link ]]; then ln -s "$REPO/skills/$s" "$SKILLS_DIR/$s"
  else cp -R "$REPO/skills/$s" "$SKILLS_DIR/$s"; fi
done

echo "==> 3/4 配置向导"
"$REPO/.venv/bin/python" "$REPO/scripts/setup.py" --repo "$REPO" --skills-dir "$SKILLS_DIR" "${ARGS[@]+"${ARGS[@]}"}"

echo "==> 4/4 自检"
set +e
"$REPO/.venv/bin/python" "$REPO/skills/cd2/scripts/cd2.py" selftest
"$REPO/.venv/bin/python" "$REPO/skills/cd2/scripts/test_path_guard.py" >/dev/null && echo "path guard OK"
set -e
echo "完成。在 agent 里说：avstar <演员名字>"