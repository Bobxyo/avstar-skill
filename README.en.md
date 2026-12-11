# AVStar Skill

An AI-agent skill that does **scrape → dedupe/rank → 115 offline download → auto-organize** end to end. Say `avstar <actress>` and it runs the whole pipeline.

> ⚠️ Adult-oriented technical project. Use only for content you are entitled to access, and comply with local law and your cloud provider's terms.

```
avstar <actress>
   ├─ 1. scrape    sukebei.nyaa.si → magnets JSON
   ├─ 2. rank      extract IDs (DASS-927) → score versions → prefer CN subs / FHD
   ├─ 3. download  CloudDrive2 CreateFolder + AddOfflineFiles → 115 offline
   ├─ 4. wait      poll ListOfflineFilesByPath, report progress
   └─ 5. tidy      drop ads/small files → folder = ID → video = <ID>[.partN].<ext>
```

Resulting library:

```
/Stars/actress/
├── DASS-927/DASS-927.mkv
└── SSIS-001/{SSIS-001.part1.mkv, SSIS-001.part2.mkv}
```

## Requirements

| Item | Requirement |
|---|---|
| OS | macOS / Linux (WSL on Windows) |
| Python | ≥ 3.9 (`install.sh` creates a `.venv`) |
| **CloudDrive2** | running with gRPC exposed (default port `19798`), [site](https://www.clouddrive2.com/) or Docker |
| **115 account** | mounted in CD2; offline downloads consume 115's own quota, so a paid 115 account is effectively required |
| Network | reachable `sukebei.nyaa.si` + your CD2 (proxy likely needed from mainland China) |
| Agent (optional) | anything that reads `SKILL.md`: pi, Claude Code, … The scripts also run standalone |

Python deps: `grpcio`, `protobuf`, `PyYAML`, `requests`, `beautifulsoup4`.

## Quick start

```bash
git clone https://github.com/Bobxyo/avstar-skill.git
cd avstar-skill
./install.sh          # deps → link skills → wizard → self-test
```

Then tell your agent: **`avstar <actress>`**

## Configuration wizard (~10 min, one time)

`./install.sh` asks 4 values that all come from **your own** CD2 instance.

### 1. Run CloudDrive2 and mount 115

```bash
docker run -d --name clouddrive --restart unless-stopped \
  -p 19798:19798 -p 19797:19797 \
  -v /your/data:/CloudNAS \
  cloudnas/clouddrive2-unstable
```

Open `http://<ip>:19797` → add cloud storage → **115** (QR/cookie login) → note the mount path (e.g. `/115`).

### 2. Create an API token

CD2 → **Settings → API / Token → New**:

- **rootDir**: narrow scope you are OK with the agent touching, e.g. `/115/Software/Video`
- **permissions**: `allow_list`, `allow_list_local`, `allow_search`, `allow_view_properties`, `allow_create_folder`, `allow_create_file`, `allow_write`, `allow_add_offline_download`, `allow_list_offline_downloads`, `allow_modify_offline_downloads`, `allow_rename`, `allow_move`, `allow_delete`, `allow_get_mounts`, `allow_get_space_info`, `allow_get_transfer_tasks`, `allow_get_cloud_apis`

Copy the generated token string.

### 3. Run the installer

| Prompt | Example | Notes |
|---|---|---|
| CD2 gRPC address | `192.168.1.50:19798` | LAN IP + gRPC port; `127.0.0.1:19798` if local |
| CD2 API token | `a1b2c3d4-…` | hidden input |
| Library dir | `/Stars` | **relative to the token rootDir** |
| Local scratch dir | `~/.cache/avstar` | intermediate JSON |

The wizard probes CD2 first and only writes config on success:

| File | Content |
|---|---|
| `~/.config/cd2/config.json` | `{server, token}`, mode `600` |
| `~/.config/avstar/env` | `AVSTAR_SKILL_DIR` `CD2_SKILL_DIR` `CD2_PY` `AV_ROOT` `AVSTAR_WORKDIR` |

Unattended:

```bash
./install.sh --server 127.0.0.1:19798 --token <TOKEN> --root /Stars --yes
```

### 4. Self-test

```bash
. ~/.config/avstar/env
"$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" selftest   # connectivity + token perms + mounts
"$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" whoami     # token name / rootDir
```

## Usage

With an agent (recommended): `avstar <actress>`.

Without one:

```bash
. ~/.config/avstar/env
cd2() { "$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" "$@"; }
A=<actress>
"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/scrape_sukebei.py" "$A"
"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/dedup_select.py" "$AVSTAR_WORKDIR/avstar_$A/${A}_magnets.json"
cd2 CreateFolder "$AV_ROOT" "$A"
while read -r u; do cd2 AddOfflineFiles --urls "$u" --toFolder "$AV_ROOT/$A"; done \
    < "$AVSTAR_WORKDIR/avstar_$A/avstar_${A}_urls.txt"
sleep 300 && cd2 --pretty ListOfflineFilesByPath "$AV_ROOT/$A"
"$CD2_PY" "$AVSTAR_SKILL_DIR/scripts/organize.py" "$A" "$AVSTAR_WORKDIR/avstar_$A/avstar_${A}_selected.json"
```

Step 5 cleanup/renames are executed by the agent through `cd2 DeleteFile` / `cd2 RenameFile`; `organize.py` only produces the plan.

## Customizing

| What | Where |
|---|---|
| Ranking weights | `skills/avstar/scripts/dedup_select.py` → `score_version()` |
| Small-file threshold (500MB) | `skills/avstar/scripts/organize.py` → `MIN_KEEP_SIZE` |
| Cloud prefixes to strip | `skills/avstar/scripts/organize.py` → `CLOUD_PREFIXES` |
| Search site/keyword | `skills/avstar/scripts/scrape_sukebei.py` → `BASE_URL` |
| Wait time (5 min) | `skills/avstar/SKILL.md` → Step 4 |
| Library dir | `AV_ROOT` in `~/.config/avstar/env` |

## Layout

```
avstar-skill/
├── install.sh              # deps + link skills + wizard + self-test
├── requirements.txt
├── scripts/setup.py        # config wizard (runnable alone)
└── skills/
    ├── avstar/{SKILL.md, scripts/}
    └── cd2/{SKILL.md, scripts/, references/}
```

Skills are linked into `~/.pi/agent/skills` or `~/.claude/skills` (auto-detected). Override: `./install.sh --skills-dir DIR --copy`.

## Safety

- **The token is a password.** Stored `600` at `~/.config/cd2/config.json`; never commit it.
- **Keep rootDir narrow** — every path is relative to it.
- **Deletion is irreversible.** Keep the 115 recycle bin enabled; for the first run, stop after step 4 and inspect before letting the agent tidy.
- **`DeleteFiles` protobuf footgun**: `MultiFileRequest.path` is `repeated string`; a bare Python string splits into characters and `/` becomes the mount root — it has wiped whole libraries. The CLI enforces a path guard; never bypass `cd2.py`. Regression test: `python3 skills/cd2/scripts/test_path_guard.py`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `cannot reach/authenticate CD2 ... UNAVAILABLE` | CD2 down / port not mapped / wrong IP — `nc -vz IP 19798` |
| `PERMISSION_DENIED` | missing token permission — re-check the table above, re-copy token |
| Offline task accepted but nothing in 115 | quota exhausted / non-member account / magnet has no seeders |
| 0 magnets scraped | use the Japanese original name; or sukebei needs a proxy |
| Main video vanished after tidy | it was < 500MB → lower `MIN_KEEP_SIZE`; restore from 115 recycle bin |

## Reporting issues

Run the diagnostics first (token / IP are masked), then paste the output into an [issue](https://github.com/Bobxyo/avstar-skill/issues/new?template=bug_report.yml):

```bash
./scripts/collect-diagnostics.sh
```

New issues are auto-triaged (labeled `permission` / `offline-quota` / `network` / `scrape` / `organize`) with a matching hint comment.

---

## License

MIT — see [LICENSE](LICENSE). Personal research use only; you are responsible for compliance.