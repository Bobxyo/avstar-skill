---
name: cd2
description: >-
  管理 CloudDrive2 (CD2) gRPC 服务：浏览云盘目录、搜索/上传/下载文件、管理挂载点、传输任务、115 离线下载、AV 文件整理。当用户提到 CloudDrive2、CD2、cloudfs、CloudDrive、115 网盘文件操作、离线下载时使用。服务地址与 token 来自 `~/.config/cd2/config.json`（由仓库 install.sh 写入）。
---

# CD2 — CloudDrive2 gRPC API Skill

Use when the user asks to manage files on CloudDrive2, browse cloud storage directories, upload/download files, search files, manage mounts, transfer tasks, offline downloads, or any operation related to the user's CloudDrive2 gRPC service (address configured in `~/.config/cd2/config.json`). Also use when the user mentions "CloudDrive", "CD2", "cloudfs", or needs to list/browse/search/move/copy/delete files in their CloudDrive2 storage.

## Quick Reference

```bash
. ~/.config/avstar/env
cd2() { "$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" "$@"; }
```

## Token Info

配置不在本文件里，读 `~/.config/cd2/config.json`（或 `cd2 config` 打印）：

```bash
cd2 config            # {"server": "...", "token": "..."}
cd2 whoami            # token 名称 + 根目录 + 权限
```

优先级：命令行 `--server/--token` > 环境变量 `CD2_SERVER/CD2_TOKEN` > 配置文件。

> **路径相对 token 根目录**：token 的 `rootDir` 被服务器映射成 `/`。想看真实挂载路径，`cd2 whoami` 的 `rootDir` 字段就是。

## Permissions (created for your own token)

创建 token 时按下表勾选，缺权限的 RPC 会直接返回 permission denied：

| Permission | Value |
|---|---|
| allow_list | ✅ |
| allow_search | ✅ |
| allow_list_local | ✅ |
| allow_create_folder | ✅ |
| allow_create_file | ✅ |
| allow_write | ✅ |
| allow_read | ✅ |
| allow_rename | ✅ |
| allow_move | ✅ |
| allow_copy | ✅ |
| allow_delete | ✅ |
| allow_delete_permanently | ✅ |
| allow_add_offline_download | ✅ |
| allow_list_offline_downloads | ✅ |
| allow_modify_offline_downloads | ✅ |
| allow_view_properties | ✅ |
| allow_get_space_info | ✅ |
| allow_get_mounts | ✅ |
| allow_get_transfer_tasks | ✅ |
| allow_get_cloud_apis | ✅ |

## Connected Cloud Backends

用 `cd2 GetMounts` 查看你自己的挂载点（示例：115open 挂在 `/115`，网络盘挂在 `/Alist`）。

## Core Usage Pattern

**Paths are relative to the token root.** The token's `rootDir` is exposed as `/`. Never prepend the root directory yourself.

**AV 工作目录**: avstar skill 的作品库目录由 `$AV_ROOT` 指定（默认 `/Stars`，相对 token 根目录），统一形如 `$AV_ROOT/<演员名>/<番号>*`。普通云盘文件浏览仍在根 `/` 下进行。

### List directory contents
```bash
cd2 GetSubFiles /                    # list root
cd2 GetSubFiles "/三上悠亜"           # list subdirectory
cd2 --pretty GetSubFiles /           # pretty-printed JSON
cd2 GetSubFiles / 2>&1 | python3 -c "import sys,json; [print(f['name']) for d in json.loads(sys.stdin.read()) for f in d.get('subFiles',[])]"
```

### Search files (server-streaming, returns results incrementally)
```bash
cd2 GetSearchResults --path / --searchFor "keyword"
```

### Get file/folder metadata
> ⚠️ `GetMetaData` 在当前服务端上对目录/文件会报 `INTERNAL: Unknown image format`（服务端缩略图生成限制），不可用。
> 改用它获取统计摘要：
```bash
cd2 help GetFileDetailProperties   # see fields
cd2 GetFileDetailProperties "/path/to/file"   # 返回 totalFileCount/totalFolderCount/totalSize/originalPath
```
示例：
```bash
cd2 GetFileDetailProperties "/Stars/三宮つばき"
# {"totalFileCount":"90","totalFolderCount":"82","totalSize":"509458283233","originalPath":"/Stars/三宮つばき"}
```

### Create folder
```bash
cd2 CreateFolder /ParentFolder NewSubFolder
# or
cd2 CreateFolder --parentPath / --folderName "New Folder"
```

### Rename file
```bash
cd2 RenameFile "/old/path/name" "new_name"
```

### Move file(s)
```bash
cd2 MoveFile "/source/path" "/dest/path"
# Multiple files: comma-separated
cd2 MoveFile "/a,/b,/c" "/dest/"
```

### Copy file(s)
```bash
cd2 CopyFile "/source/path" "/dest/path"
```

### Delete file (destructive — requires confirmation)
```bash
cd2 DeleteFile "/path/to/delete" --dangerous-skip-confirm
# or set env: CD2_CONFIRM=1 cd2 DeleteFile "/path"
```

### Delete many files (batch)
`DeleteFiles` takes a **repeated** `path` field. Pass one path per argument is
not supported — use a newline-separated value or a JSON array:
```bash
CD2_CONFIRM=1 cd2 DeleteFiles --path "/Stars/A/a.txt
/Stars/A/b.txt"
# or
cd2 --json '{"path":["/Stars/A/a.txt","/Stars/A/b.txt"]}' DeleteFiles
```
Verify the request shape before sending anything:
```bash
python3 scripts/test_path_guard.py   # offline, no RPCs, covers the split-string trap
```

### Get download URL
```bash
cd2 GetDownloadUrlPath "/path/to/file"
```

### Get space info
```bash
cd2 GetSpaceInfo /
```

### Offline downloads
```bash
cd2 AddOfflineFiles --urls "https://example.com/file.mp4" --toFolder /Downloads
cd2 ListOfflineFilesByPath /Downloads
```

### Transfer tasks
```bash
cd2 help GetTransferTasks
```

### File search
```bash
cd2 GetSearchResults / --searchFor "filename pattern"
```

## Builtin Commands

```bash
cd2 config                          # show current config
cd2 config set server 1.2.3.4:9798  # change server
cd2 config set token NEW_TOKEN      # change token
cd2 config reset                    # restore defaults

cd2 list-rpcs                       # list all 226 RPCs
cd2 list-rpcs GetSub                # filter by prefix
cd2 list-rpcs Mount                 # mount-related

cd2 help                            # usage summary
cd2 help GetSubFiles                # RPC signature + fields
cd2 whoami                          # token info (alias for GetApiTokenInfo)

cd2 selftest                        # connectivity test
```

## Streaming RPCs (12 total)

| RPC | Type | Use Case |
|---|---|---|
| `GetSubFiles` | server | List directory (paginated stream) |
| `LocalGetSubFiles` | server | Local filesystem listing |
| `GetSearchResults` | server | Content/filename search |
| `PushMessage` | server | Real-time push notifications |
| `PushTaskChange` | server | Task status change events |
| `RemoteUploadChannel` | server | Remote upload protocol |
| `APILogin*QRCode` ×5 | server | QR-code login flows |
| `WriteToFileStream` | client | Stream upload |

For streaming RPCs, use `--max-stream N` to limit results (default: all).

## Format Options

```bash
cd2 --format json ...       # default, compact JSON
cd2 --pretty ...            # pretty-printed JSON
cd2 --raw ...               # protobuf text format
cd2 --yaml ...              # YAML output
cd2 --lines ...             # flat key:value lines
```

## Safety

> **DANGER — repeated path fields split strings into characters.**
> `MultiFileRequest.path` (used by `DeleteFiles`, `DeleteFilesPermanently`) is
> `repeated string`. Hand-building it with a plain Python string —
> `p.MultiFileRequest(path="/Stars/天川そら/MESU87C")` — makes protobuf iterate the
> string, so the server receives 19 entries: `/`, `S`, `t`, `a`, … and `/`
> resolves to the **mount root**. A `DeleteFiles` on that deletes the entire
> folder tree under the token root (this actually wiped an entire library,
> ~700 star folders, twice — recovered only from the 115 recycle bin).
> Rules:
> 1. Prefer `cd2 DeleteFile "<abs path>"` (singular) — one path, one call.
> 2. For batches, use `--path "a\nb"` or `--json '{"path":[...]}'`; never pass a
>    bare string to a repeated field.
> 3. Never write ad-hoc `clouddrive_pb2` requests for destructive RPCs; go
>    through the CLI, or run `scripts/test_path_guard.py` against your request
>    object first.
> 4. The CLI enforces `PATH_GUARD`: destructive calls whose path is `/`, empty,
>    or shorter than 3 chars (i.e. looks split) are refused with exit code 2.
> 5. 115 deletions go to the recycle bin, not permanently — but only if you
>    notice. Verify counts (`GetSpaceInfo`) before and after a bulk delete.

Destructive RPCs (Delete, Remove, Shutdown, etc.) require confirmation in interactive terminals. Override with:
- `--dangerous-skip-confirm` flag
- `CD2_CONFIRM=1` environment variable

Full list of destructive RPCs available via `DESTRUCTIVE_RPCS` in cd2.py (~60 operations).

## Error Handling

All errors output a JSON envelope to stderr:
```json
{
  "rpc": "DeleteFile",
  "error": "PERMISSION_DENIED",
  "message": "permission denied"
}
```

Exit codes: 0=success, 1=runtime error, 2=usage/validation error, 130=keyboard interrupt.

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `CD2_SERVER` | (from config) | Server address |
| `CD2_TOKEN` | (from config) | Auth token |
| `CD2_CONFIG` | `~/.config/cd2/config.json` | Config file path |
| `CD2_CONFIRM` | unset | Skip destructive confirmations |
| `CD2_DEBUG` | unset | Show traceback on errors |

## Advanced Operations

### Get file detail properties
```bash
cd2 help GetFileDetailProperties
cd2 GetFileDetailProperties "/path/to/file"
```

### Get cloud memberships
```bash
cd2 GetCloudMemberships "/path/to/file"
```

### Force expire directory cache
```bash
cd2 ForceExpireDirCache "/path"
```

### Set folder disk cache
```bash
cd2 SetFolderDiskCache --path "/path" --enabled true --max-file-size 0
```

### List disk cache folders
```bash
cd2 ListDiskCacheFolders
```

### Remote upload
```bash
cd2 help StartRemoteUpload
cd2 help RemoteUploadChannel
```

### System info
```bash
cd2 GetSystemInfo   # no auth needed
```

### Cloud APIs management
```bash
cd2 GetAllCloudApis
cd2 help GetCloudAPIConfig
cd2 help SetCloudAPIConfig
cd2 help RemoveCloudAPI
```

### Mount point management
```bash
cd2 help MountPointRequest
cd2 help Mount
cd2 help Unmount
cd2 help RemoveMountPoint
```

### Backup management
```bash
cd2 help GetBackupList
cd2 help BackupGetStatus
cd2 help BackupAdd
cd2 help BackupRemove
```

### WebDAV management
```bash
cd2 help GetDavUser
cd2 help SetDavUser
cd2 help RemoveDavUser
```

### Token management
```bash
cd2 help CreateToken
cd2 help GetTokens
cd2 help GetApiTokenInfo
cd2 help RemoveToken
```

### Session management
```bash
cd2 help GetSessions
cd2 help RevokeSession
cd2 help RevokeOtherSessions
```

### 2FA management
```bash
cd2 help Check2FAStatus
cd2 help Setup2FA
cd2 help Enable2FA
cd2 help Disable2FA
cd2 help GetRecoveryCodes
cd2 help RegenerateRecoveryCodes
```

### Account settings
```bash
cd2 help ChangePassword
cd2 help ChangeEmail
```

### Prefetch hints
```bash
cd2 help PrefetchFileRanges
cd2 help CancelFilePrefetch
cd2 help GetActivePrefetchHints
cd2 help CloseFileReader
```

### Service management
```bash
cd2 help RestartService
cd2 help ShutdownService
cd2 help UpdateSystem
cd2 help PurgeFileBufferDiskCache
```

## Proto Reference

Full proto file: `scripts/clouddrive.proto`
Generated Python stubs: `scripts/clouddrive_pb2.py`, `scripts/clouddrive_pb2_grpc.py`
Developer guide: `references/CD2_gRPC_API_Guide.md` (English), `references/CD2_gRPC_API_Guide_zh-CN.md` (中文)

## When NOT to Use This Skill

- For downloading actual file content via HTTP: use curl/wget with the URL from `GetDownloadUrlPath`
- For mounting/unmounting local filesystem operations: use system tools
- For non-CloudDrive2 storage systems
