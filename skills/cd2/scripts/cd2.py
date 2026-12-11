#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cd2 — CloudDrive2 gRPC API command-line client.

A thin, ergonomic wrapper over every RPC of the CloudDriveFileSrv gRPC service
(proto version 1.0.11, 226 RPCs). Designed for use by AI agents and humans:

  * Paths are RELATIVE TO THE TOKEN'S ROOT DIRECTORY. A token with rootDir
    "/115/Software/Video/Stars" exposes that folder as "/". You never prepend
    the rootDir yourself — CD2 server does it for API tokens. Pass "/" to list
    the token root, "/<subdir>" for children. Absolute-looking paths starting
    with the token's own rootDir are accepted and normalized.

  * JSON by default (compact, agent-friendly); --raw prints protobuf text
    format; --yaml prints YAML; --table prints a human table when supported.

  * gRPC errors are caught and reported as a stable JSON envelope; the process
    exits non-zero on error so scripts can branch on it.

  * Connection defaults come from env vars (CD2_SERVER / CD2_TOKEN), which can
    be persisted via `cd2 config` (writes ~/.config/cd2/config.json). There is
    no built-in server/token: run the repo's setup wizard first.

Usage:
    cd2 [--server ADDR] [--token TOKEN] [--format FORMAT] <rpc> [params...]
    cd2 help [<rpc>]
    cd2 list-rpcs [prefix]

Run `cd2 list-rpcs` to see every available RPC, or `cd2 help <rpc>` for the
signature of any one RPC. The full developer guide ships in
references/CD2_gRPC_API_Guide.md.
"""
from __future__ import annotations

import json
import os
import sys
import datetime
import argparse
import traceback
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Make the generated stubs importable regardless of CWD.
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import grpc
from google.protobuf import empty_pb2, json_format, struct_pb2  # noqa: E401
import clouddrive_pb2 as pb        # noqa: E401
import clouddrive_pb2_grpc as pbg  # noqa: E401

# ---------------------------------------------------------------------------
# Defaults / config
# ---------------------------------------------------------------------------
DEFAULT_SERVER = os.environ.get("CD2_SERVER", "")
DEFAULT_TOKEN = os.environ.get("CD2_TOKEN", "")
CONFIG_FILE = os.environ.get(
    "CD2_CONFIG",
    os.path.expanduser("~/.config/cd2/config.json"))

# Re-export on the module for `cd2 config` writes.
BUILTIN_DEFAULT_SERVER = ""
BUILTIN_DEFAULT_TOKEN = ""


def load_config() -> Dict[str, Any]:
    cfg = {"server": DEFAULT_SERVER, "token": DEFAULT_TOKEN}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    # env vars always win
    if os.environ.get("CD2_SERVER"):
        cfg["server"] = os.environ["CD2_SERVER"]
    if os.environ.get("CD2_TOKEN"):
        cfg["token"] = os.environ["CD2_TOKEN"]
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# gRPC client
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, server: str, token: Optional[str] = None,
                 timeout: Optional[float] = None):
        self.server = server
        self.token = token
        self.timeout = timeout
        self.channel = grpc.insecure_channel(server)
        self.stub = pbg.CloudDriveFileSrvStub(self.channel)

    def meta(self) -> List[Tuple[str, str]]:
        return [("authorization", f"Bearer {self.token}")] if self.token else []

    def close(self):
        try:
            self.channel.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# protobuf <-> JSON
# ---------------------------------------------------------------------------
def msg_to_dict(msg) -> Dict[str, Any]:
    """protobuf message -> JSON-serializable dict.

    By default only *present* (explicitly-set) fields are emitted — proto3
    fields with no presence that are zero-valued are omitted, which gives the
    most token-efficient output for an agent. Pass always_print=True to a
    custom wrapper if you need full schema dump.
    """
    kw = dict(preserving_proto_field_name=True, use_integers_for_enums=True)
    try:
        return json_format.MessageToDict(msg,
                always_print_fields_with_no_presence=False, **kw)
    except TypeError:
        return json_format.MessageToDict(msg,
                including_default_value_fields=False, **kw)  # type: ignore[arg-type]


def msg_to_json(msg, pretty: bool = False) -> str:
    return json.dumps(msg_to_dict(msg), ensure_ascii=False,
                      indent=2 if pretty else None, default=str)


def set_field(msg, name: str, value: Any):
    """Set a scalar / message / repeated field by reflection, being tolerant."""
    fd = msg.DESCRIPTOR.fields_by_name.get(name)
    if fd is None:
        raise KeyError(f"message {type(msg).__name__} has no field {name!r}")
    # repeated
    if fd.is_repeated:
        if value is None:
            return
        if isinstance(value, (list, tuple)):
            for v in value:
                _assign_one(msg, name, fd, v)
        else:
            _assign_one(msg, name, fd, value)
        return
    if value is None:
        return
    _assign_one(msg, name, fd, value, set_mode=True)


def _assign_one(msg, name, fd, value, set_mode=False):
    if fd.message_type is not None and not _is_map(fd):
        # sub-message: accept dict or message
        sub = getattr(msg, name)
        if isinstance(value, dict):
            for k, v in value.items():
                set_field(sub, k, v)
        elif isinstance(value, (list, tuple)):
            # repeated message type (non-map)
            sub.add()  # type: ignore
            last = sub[-1] if hasattr(sub, "__getitem__") else None
            return
        elif hasattr(value, "DESCRIPTOR"):
            sub.CopyFrom(value)
        else:
            raise TypeError(f"field {name!r} expects message/dict, got {type(value).__name__}")
        return
    if _is_map(fd):
        sub = getattr(msg, name)
        if isinstance(value, dict):
            for k, v in value.items():
                # keys may be int or string per proto map key type
                try:
                    sub[k] = v
                except Exception:
                    sub[str(k)] = v
        return
    if fd.is_repeated:
        # NOTE: never setattr() a repeated field with a str — protobuf would
        # iterate the string and split it into single characters, turning a
        # path like "/Stars/x" into ["/", "S", "t", ...] and "/" resolves to
        # the mount ROOT (this once deleted a whole cloud folder tree).
        container = getattr(msg, name)
        if isinstance(value, (list, tuple, set)):
            parts = list(value)
        elif isinstance(value, str) and "\n" in value:
            parts = [ln for ln in value.splitlines() if ln.strip()]
        else:
            parts = [value]
        for part in parts:
            if fd.type in (fd.TYPE_STRING, fd.TYPE_BYTES) and isinstance(part, str) and "\n" in part:
                for ln in part.splitlines():
                    if ln.strip():
                        container.append(ln.strip())
            else:
                container.append(_coerce_scalar(fd, part))
        return
    # scalar / enum
    setattr(msg, name, _coerce_scalar(fd, value))


def _is_map(fd):
    return (fd.message_type is not None and
            fd.message_type.GetOptions().map_entry is not None)


# ---------------------------------------------------------------------------
# Path sanity guard — see "DANGEROUS repeated path fields" in SKILL.md.
# A hand-built request such as MultiFileRequest(path="/Stars/a/b.txt") splits
# the string into 1-char entries, and "/" is a valid path = the mount root, so
# a delete wipes everything under the token root instead of one file.
# ---------------------------------------------------------------------------
PATH_FIELDS = {"path", "paths", "theFilePath", "theFilePaths", "destPath",
               "parentPath", "toFolder", "sharedLinkPath", "folderPath"}
ROOTY_PATHS = {"/", "", "."}


def guard_paths(rpc: str, msg) -> Optional[str]:
    """Return an error string if the request carries an unsafe path value."""
    destructive = rpc in DESTRUCTIVE_RPCS
    for fd in msg.DESCRIPTOR.fields:
        if fd.name not in PATH_FIELDS:
            continue
        container = getattr(msg, fd.name)
        values = list(container) if fd.is_repeated else [container]
        for v in values:
            if not isinstance(v, str):
                continue
            if fd.is_repeated and (len(v) <= 2 or not v.startswith("/")):
                # A repeated path field holding a 1-char / non-absolute entry is
                # the signature of the split-string bug — refuse for every
                # RPC, destructive or not (a batch read that accidentally
                # targets the root is still a sign the request was built wrong).
                return (f"refusing {rpc}: {fd.name}={v!r} looks like a "
                        "truncated/split path (repeated string fields must be "
                        "passed as a JSON array via --json, or one absolute "
                        "path per argument)")
            if not destructive:
                # read-only RPCs legitimately target the mount root (e.g.
                # GetSpaceInfo /, GetSubFiles /) — never refuse those.
                continue
            if v in ROOTY_PATHS:
                return (f"refusing {rpc}: {fd.name}={v!r} is the mount root — "
                        "a destructive call on it would delete everything "
                        "under the token root")
    return None



def _coerce_scalar(fd, value):
    t = fd.type
    if t == fd.TYPE_ENUM:
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                # named enum value
                ev = fd.enum_type.values_by_name.get(value)
                if ev is None:
                    # try case-insensitive
                    for nm, ev2 in fd.enum_type.values_by_name.items():
                        if nm.lower() == value.lower():
                            return ev2.number
                return ev.number if ev else int(value)
            return ev.number
        return int(value)
    if t in (fd.TYPE_INT32, fd.TYPE_INT64, fd.TYPE_UINT32, fd.TYPE_UINT64,
             fd.TYPE_SINT32, fd.TYPE_SINT64, fd.TYPE_FIXED32, fd.TYPE_FIXED64,
             fd.TYPE_SFIXED32, fd.TYPE_SFIXED64):
        return int(value)
    if t in (fd.TYPE_FLOAT, fd.TYPE_DOUBLE):
        return float(value)
    if t == fd.TYPE_BOOL:
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if t == fd.TYPE_STRING:
        return str(value)
    if t == fd.TYPE_BYTES:
        if isinstance(value, str):
            # accept utf-8 text or hex (0x...)
            if value.startswith("0x"):
                return bytes.fromhex(value[2:])
            return value.encode("utf-8")
        return bytes(value)
    return value


def build_message(msg_class, params: List[str], json_blob: Optional[str] = None):
    """Build a protobuf message from CLI params (--field value pairs) and/or JSON blob."""
    msg = msg_class()
    if json_blob:
        data = json.loads(json_blob)
        json_format.ParseDict(data, msg,
                              ignore_unknown_fields=False)
    i = 0
    while i < len(params):
        tok = params[i]
        if tok.startswith("--"):
            name = tok[2:]
            if "=" in name:
                name, val = name.split("=", 1)
                set_field(msg, name, val)
                i += 1
                continue
            if i + 1 >= len(params) or params[i + 1].startswith("--"):
                # boolean flag, set true
                set_field(msg, name, True)
                i += 1
                continue
            set_field(msg, name, params[i + 1])
            i += 2
        else:
            # positional: assign to next scalar/repeated by order
            set_field(msg, _positional_name(msg, i), tok)
            i += 1
    return msg


# ---------------------------------------------------------------------------
# RPC registry: derived from the proto descriptors at runtime.
# Each entry: name -> (request_msg_class, response_kind, streaming_kind,
#                 positional_param_hints)
# response_kind: "unary" | "stream"
# streaming_kind: "none" | "server" | "client" | "bidi"
# ---------------------------------------------------------------------------
def _build_registry() -> Dict[str, Dict[str, Any]]:
    reg: Dict[str, Dict[str, Any]] = {}
    # The grpc stub has no static method list; introspect the proto FileDescriptor
    # for the service. This pulls every rpc with its streaming mode and req/res.
    fd = pb.DESCRIPTOR
    svc = fd.services_by_name.get("CloudDriveFileSrv")
    if svc is None:
        raise RuntimeError("CloudDriveFileSrv not found in proto")
    for method in svc.methods:
        req_name = method.input_type.full_name.split(".", 1)[-1]
        # only messages in our package
        req_cls = getattr(pb, req_name, None)
        # google.protobuf.Empty is special
        if method.input_type.full_name == "google.protobuf.Empty":
            req_cls = empty_pb2.Empty
        else:
            req_cls = getattr(pb, req_name, None)
        client_stream = method.client_streaming
        server_stream = method.server_streaming
        if client_stream and server_stream:
            sk = "bidi"
        elif client_stream:
            sk = "client"
        elif server_stream:
            sk = "server"
        else:
            sk = "none"
        reg[method.name] = {
            "req": req_cls,
            "client_stream": client_stream,
            "server_stream": server_stream,
            "stream_kind": sk,
            "resp": method.output_type.full_name,
        }
    return reg


REGISTRY = _build_registry()


def _positional_name(msg, pos_index: int) -> str:
    """Pick a reasonable positional field for a CLI token at the given index."""
    fd = msg.DESCRIPTOR
    # Prefer low-numbered scalar fields, in field-number order, skipping nested
    # message-only sub-messages (those need --field.k=v syntax).
    cands = []
    for f in fd.fields:
        # skip repeated + message unless it's a map string-string we can append to
        if f.is_repeated and not _is_map(f):
            continue
        if f.message_type is not None and not _is_map(f):
            continue
        cands.append(f.name)
    if cands:
        return cands[pos_index % len(cands)]
    # fall back to whatever first field
    return list(fd.fields_by_name.keys())[0]



# ---------------------------------------------------------------------------
# Human-friendly aliases for common RPC parameter names, so users can write
# `cd2 GetSubFiles /path` instead of `cd2 GetSubFiles --path /path`.
# Built dynamically per-RPC from request field order (see _positional_name).
# We also expose a few authoritative aliases that override order.
PARAM_ALIASES = {
    "GetSubFiles": ["path"],
    "GetSearchResults": ["path", "searchFor"],
    "FindFileByPath": ["parentPath", "path"],
    "CreateFolder": ["parentPath", "folderName"],
    "CreateEncryptedFolder": ["parentPath", "folderName", "password", "savePassword"],
    "CreateFile": ["parentPath", "fileName"],
    "RenameFile": ["theFilePath", "newName"],
    "DeleteFile": ["path"],
    "DeleteFiles": ["path"],
    "GetSpaceInfo": ["path"],
    "GetMetaData": ["path"],
    "GetOriginalPath": ["path"],
    "GetDownloadUrlPath": ["path"],
    "GetFileDetailProperties": ["path"],
    "GetCloudMemberships": ["path"],
    "AddOfflineFiles": ["urls", "toFolder"],
    "AddSharedLink": ["sharedLinkUrl", "sharedPassword", "toFolder"],
    "MoveFile": ["theFilePaths", "destPath"],
    "CopyFile": ["theFilePaths", "destPath"],
    "UnlockEncryptedFile": ["path", "password", "permanentUnlock"],
    "ListOfflineFilesByPath": ["path"],
    "ForceExpireDirCache": ["path"],
    "RemoveFolderDiskCache": ["path"],
    "UnlockEncryptedFile": ["path", "password", "permanentUnlock"],
    "MountPointRequest": ["MountPoint"],
    "Mount": ["MountPoint"],
    "Unmount": ["MountPoint"],
    "RemoveMountPoint": ["MountPoint"],
    "WhoAmI": [],
    "RemoveCloudAPI": ["cloudName", "userName", "permanentRemove"],
    "GetCloudAPIConfig": ["cloudName", "userName"],
    "SetCloudAPIConfig": ["cloudName", "userName"],
    "CloudAPIRequest": ["cloudName"],
    "SetDirCacheTime": ["path"],
    "SetFolderDiskCache": ["path"],
    "RemoveToken": ["value"],
    "RemoveDavUser": ["value"],
    "GetDavUser": ["value"],
    "GetApiTokenInfo": ["value"],
    "BackupGetStatus": ["value"],
    "BackupRemove": ["value"],
    "BackupRestartWalkingThrough": ["value"],
    "CheckoutCode": [],
    "StartRemoteUpload": ["file_path", "file_size"],
    "PrefetchFileRanges": ["path"],
    "CancelFilePrefetch": ["path"],
    "ChangePassword": ["oldPassword", "newPassword", "totpCode"],
    "ChangeEmail": ["newEmail", "password", "changeCode", "totpCode"],
    "KickoutDevice": ["deviceId"],
    "DeviceRequest": ["deviceId"],
    "RevokeSession": ["session_id"],
}


def build_positional(msg, rpc: str, positionals: List[str]):
    """Apply leading positional args using PARAM_ALIASES if available,
    else fall back to per-message order."""
    hints = PARAM_ALIASES.get(rpc)
    if hints:
        for idx, val in enumerate(positionals):
            if idx < len(hints):
                name = hints[idx]
                # repeated fields (e.g. theFilePaths) accept a single token here
                if name == "theFilePaths":
                    cur = getattr(msg, name)
                    # split on commas for batch delete/move/copy
                    for part in val.split(","):
                        cur.append(part.strip())
                else:
                    set_field(msg, name, val)
            else:
                set_field(msg, _positional_name(msg, idx), val)
    else:
        for idx, val in enumerate(positionals):
            set_field(msg, _positional_name(msg, idx), val)


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------
def fmt_output(obj, fmt: str, rpc: str = "") -> str:
    if obj is None:
        return ""
    if fmt == "raw":
        return str(obj)
    if fmt == "yaml":
        import io, yaml  # noqa
        return yaml.safe_dump(obj, allow_unicode=True, sort_keys=False)
    if fmt == "lines":
        # turn a list of dicts into simple lines
        if isinstance(obj, list):
            return "\n".join(str(x) for x in obj)
        return "\n".join(f"{k}: {v}" for k, v in _flatten(obj).items())
    # default json with top-level pretty for table-y RPCs handled in callers
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def _flatten(d, prefix=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict) and not v:
                out[prefix + k] = ""
            elif isinstance(v, list):
                out[prefix + k] = ", ".join(map(str, v))
            elif isinstance(v, dict):
                out.update(_flatten(v, prefix + k + "."))
            else:
                out[prefix + k] = v
    return out


def emit_error(code: str, message: str, details: Any = None, rpc: str = ""):
    payload = {"error": code, "message": message, "rpc": rpc}
    if details:
        payload["details"] = details
    sys.stderr.write(json.dumps(payload, ensure_ascii=False, indent=2,
                                default=str) + "\n")




# ---------------------------------------------------------------------------
# RPC dispatch
# ---------------------------------------------------------------------------
def split_args(argv: List[str]) -> Tuple[List[str], Dict[str, Any], Optional[str], Optional[str]]:
    """Split argv into positionals, named flags (--field value), and optional --json blob.

    Special flags: --server, --token, --format/--fmt, --json=, --raw, --yaml,
    --lines, --pretty, --timeout, --max-stream (limit server-stream reads),
    --dangerous-skip-confirm.
    """
    positionals: List[str] = []
    named: Dict[str, Any] = {}
    json_blob: Optional[str] = None
    fmt = "json"
    opts: Dict[str, Any] = {}
    ignored_opts = {"server", "token", "format", "fmt", "timeout",
                    "max-stream", "dangerous-skip-confirm"}
    i = 0
    # Options that always consume the next argv token as their value.
    TAKES_VALUE = {"server", "token", "format", "fmt", "timeout",
                    "max-stream", "max_stream", "json"}
    # Options that are pure boolean toggles (never consume a value).
    BOOLEAN = {"raw", "yaml", "lines", "pretty",
               "dangerous-skip-confirm", "dangerous_skip_confirm"}
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:]
            if "=" in key:
                key, val = key.split("=", 1)
            elif key in TAKES_VALUE:
                # always consume next token (even if it looks like a flag)
                if i + 1 < len(argv):
                    val = argv[i + 1]
                    i += 1
                else:
                    val = True
            elif key in BOOLEAN:
                val = True
            elif i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                # generic proto field that takes a value
                val = argv[i + 1]
                i += 1
            else:
                val = True  # bare boolean flag → set_field True by caller
            if key == "server":
                opts["server"] = val; i += 1; continue
            if key == "token":
                opts["token"] = val; i += 1; continue
            if key in ("format", "fmt"):
                fmt = val; i += 1; continue
            if key == "raw":
                fmt = "raw"; i += 1; continue
            if key == "yaml":
                fmt = "yaml"; i += 1; continue
            if key == "lines":
                fmt = "lines"; i += 1; continue
            if key == "pretty":
                fmt = "json"  # already pretty; flag handled implicitly
                opts["pretty"] = True; i += 1; continue
            if key == "json":
                # if value passed, treat as json blob; else read stdin
                if val is True:
                    json_blob = sys.stdin.read()
                else:
                    json_blob = val
                i += 1; continue
            if key == "timeout":
                opts["timeout"] = float(val); i += 1; continue
            if key == "max-stream":
                opts["max_stream"] = int(val) if val is not True else None
                i += 1; continue
            if key == "dangerous-skip-confirm":
                opts["skip_confirm"] = True; i += 1; continue
            # otherwise it's a proto field
            named[key.replace("-", "_")] = val
            i += 1; continue
        positionals.append(a)
        i += 1
    return positionals, named, json_blob, fmt, opts


def call_rpc(client: Client, rpc: str, positionals: List[str],
             named: Dict[str, Any], json_blob: Optional[str],
             stream_limit: Optional[int], fmt: str, pretty: bool):
    if rpc not in REGISTRY:
        emit_error("UNKNOWN_RPC", f"no such RPC {rpc!r}; use `cd2 list-rpcs`", rpc=rpc); return 2
    spec = REGISTRY[rpc]
    req_cls = spec["req"]
    if req_cls is None:
        emit_error("ARG", f"request message for {rpc} not found", rpc=rpc); return 1
    # build request
    msg = req_cls()
    if json_blob:
        try:
            json_format.ParseDict(json.loads(json_blob), msg,
                                  ignore_unknown_fields=False)
        except Exception as e:
            emit_error("JSON", str(e), rpc=rpc); return 1
    # positional application
    try:
        build_positional(msg, rpc, positionals)
    except Exception as e:
        emit_error("ARG", f"positional apply failed: {e}", rpc=rpc); raise
    # named --field value
    for k, v in named.items():
        try:
            set_field(msg, k, v)
        except Exception as e:
            emit_error("ARG", f"field {k!r}: {e}", rpc=rpc); raise

    bad = guard_paths(rpc, msg)
    if bad:
        emit_error("PATH_GUARD", bad, rpc=rpc)
        return 2

    method = getattr(client.stub, rpc)

    # client streaming — for WriteToFileStream / RemoteUploadChannel etc. we
    # generally expect callers to use richer scripts; we best-effort emit a
    # single-chunk generator from stdin or named params.
    if spec["client_stream"]:
        def gen():
            yield msg
        try:
            resp = method(gen(), metadata=client.meta(),
                          timeout=client.timeout)
            print(msg_to_json(resp, pretty=pretty))
        except grpc.RpcError as e:
            _handle_grpc_error(e, rpc)
            sys.exit(1)
        return

    if spec["server_stream"]:
        try:
            collected = []
            n = 0
            if rpc == "PushMessage" or rpc == "PushTaskChange":
                # infinite stream: honor max_stream or default to 1 message
                limit = stream_limit or 1
            else:
                limit = stream_limit  # None means all
            for reply in method(msg, metadata=client.meta(),
                                timeout=client.timeout):
                if fmt == "raw":
                    collected.append(str(reply))
                else:
                    collected.append(msg_to_dict(reply))
                n += 1
                if limit is not None and n >= limit:
                    break
            if fmt == "raw":
                print("\n---\n".join(collected) if collected else "")
            elif fmt in ("lines", "yaml"):
                print(fmt_output(collected, fmt, rpc))
            else:
                print(json.dumps(collected, ensure_ascii=False,
                                 indent=2 if pretty else None, default=str))
        except grpc.RpcError as e:
            _handle_grpc_error(e, rpc); sys.exit(1)
        return

    # unary
    try:
        resp = method(msg, metadata=client.meta(), timeout=client.timeout)
    except grpc.RpcError as e:
        _handle_grpc_error(e, rpc); sys.exit(1)
    if fmt == "raw":
        print(str(resp))
    elif fmt in ("lines", "yaml"):
        print(fmt_output(msg_to_dict(resp), fmt, rpc))
    else:
        print(msg_to_json(resp, pretty=pretty))


def _handle_grpc_error(e, rpc: str):
    code = e.code() if hasattr(e, "code") else "UNKNOWN"
    details = e.details() if hasattr(e, "details") else ""
    name = code.name if hasattr(code, "name") else str(code)
    extra = ""
    dbg_fn = getattr(e, "debug_error_string", None)
    if callable(dbg_fn):
        try:
            dbg = dbg_fn() or ""
        except Exception:
            dbg = ""
    elif isinstance(dbg_fn, str):
        dbg = dbg_fn
    else:
        dbg = ""
    if dbg:
        # drop noisy grpc internal framing; keep short
        dbg = " ".join(dbg.split())[:400]
        extra = dbg
    payload = {"rpc": rpc, "error": name, "message": details}
    if extra:
        payload["debug"] = extra
    sys.stderr.write(json.dumps(payload, ensure_ascii=False,
                                 indent=2, default=str) + "\n")


# ---------------------------------------------------------------------------
# Built-in convenience commands
# ---------------------------------------------------------------------------
DESTRUCTIVE_RPCS = {
    "DeleteFile", "DeleteFiles", "DeleteFilePermanently", "DeleteFilesPermanently",
    "RemoveMountPoint", "Unmount", "RemoveCloudAPI", "RemoveToken",
    "RemoveDavUser", "BackupRemove", "RemoveWebhookConfig",
    "RemoveCompletedCopyTasks", "RemoveAllCopyTasks", "RemoveCopyTasks",
    "RestartService", "ShutdownService", "PurgeFileBufferDiskCache",
    "ForceExpireDirCache", "VacuumDirCache", "KickoutDevice",
    "RevokeSession", "RevokeOtherSessions", "Disable2FA", "UnbindDevice",
    "ResetAccount", "ClearOfflineFiles", "RemoveFolderDiskCache",
    "CancelAllUploadFiles", "CancelUploadFiles", "CancelMergeTask",
    "CancelCopyTask", "RemoveOfflineFiles", "RestartOfflineTask",
    "UpdateSystem", "DownloadUpdate",
}


def cmd_config(positionals, named, json_blob, fmt, opts):
    cfg = load_config()
    if not positionals:
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return
    action = positionals[0]
    if action == "get":
        key = positionals[1] if len(positionals) > 1 else None
        print(json.dumps({key: cfg.get(key)} if key else cfg,
                         ensure_ascii=True, indent=2))
    elif action == "set":
        if len(positionals) < 3:
            emit_error("ARG", "usage: cd2 config set <key> <value>")
            sys.exit(2)
        cfg[positionals[1]] = positionals[2]
        save_config(cfg)
        print(json.dumps({positionals[1]: positionals[2]}, ensure_ascii=False))
    elif action == "unset":
        if len(positionals) < 2:
            emit_error("ARG", "usage: cd2 config unset <key>")
            sys.exit(2)
        cfg.pop(positionals[1], None)
        save_config(cfg)
        print(json.dumps("ok", ensure_ascii=False))
    elif action in ("reset", "defaults"):
        save_config({"server": BUILTIN_DEFAULT_SERVER,
                     "token": BUILTIN_DEFAULT_TOKEN})
        print(json.dumps({"server": BUILTIN_DEFAULT_SERVER,
                          "token": BUILTIN_DEFAULT_TOKEN}, ensure_ascii=False))
    else:
        emit_error("ARG", f"unknown config action {action!r}")
        sys.exit(2)


def cmd_list_rpcs(positionals, named, json_blob, fmt, opts):
    pattern = positionals[0] if positionals else None
    rows = []
    for name in sorted(REGISTRY):
        if pattern and pattern.lower() not in name.lower():
            continue
        spec = REGISTRY[name]
        rows.append({"rpc": name, "stream": spec["stream_kind"],
                     "request": spec["req"].__name__ if hasattr(spec["req"], "__name__")
                     else str(spec["req"]),
                     "response": spec["resp"]})
    print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))


def cmd_help(positionals, named, json_blob, fmt, opts):
    if not positionals:
        print(__doc__)
        print("\nTotal RPCs registered:", len(REGISTRY))
        print("Try: cd2 help GetSubFiles | cd2 list-rpcs | cd2 config")
        return
    rpc = positionals[0]
    if rpc not in REGISTRY:
        # also try exact Caso match searching aliases
        cands = [n for n in REGISTRY if n.lower() == rpc.lower()]
        if not cands:
            emit_error("UNKNOWN_RPC", f"no such RPC {rpc!r}")
            sys.exit(2)
        rpc = cands[0]
    spec = REGISTRY[rpc]
    req = spec["req"]
    field_table = []
    if hasattr(req, "DESCRIPTOR"):
        from google.protobuf.descriptor import FieldDescriptor as FD
        _types = {getattr(FD, n): n.replace("TYPE_", "") for n in dir(FD)
                  if n.startswith("TYPE_")}
        for f in req.DESCRIPTOR.fields:
            try:
                type_name = _types.get(f.type, str(f.type))
            except Exception:
                type_name = str(f.type)
            if f.message_type is not None:
                type_name = f"message/{f.message_type.name}"
            try:
                label = "REPEATED" if f.is_repeated else "OPTIONAL"
            except Exception:
                label = "?"
            field_table.append({
                "name": f.name, "number": f.number,
                "type": type_name, "label": label,
            })
    print(json.dumps({
        "rpc": rpc,
        "stream_kind": spec["stream_kind"],
        "client_stream": spec["client_stream"],
        "server_stream": spec["server_stream"],
        "request_message": req.__name__ if hasattr(req, "__name__") else str(req),
        "response_message": spec["resp"],
        "fields": field_table,
        "aliases": PARAM_ALIASES.get(rpc),
        "destructive": rpc in DESTRUCTIVE_RPCS,
    }, ensure_ascii=False, indent=2, default=str))


def cmd_selftest(positionals, named, json_blob, fmt, opts):
    """Sanity-check connectivity + token validity with a gentle probe."""
    cfg = load_config()
    server = opts.get("server") or cfg.get("server")
    if not server or not (opts.get("token") or cfg.get("token")):
        emit_error("CONFIG",
                   "no CD2 server/token configured; run ./install.sh "
                   "(or: cd2 config set server HOST:PORT && cd2 config set token TOKEN)")
        return 2
    token = opts.get("token") if opts.get("token") is not None else cfg["token"]
    print(f"# Connecting to {server} (token {token[:10]}…)")
    c = Client(server, token)
    try:
        info = c.stub.GetSystemInfo(empty_pb2.Empty())
        print("GetSystemInfo:", msg_to_json(info))
        # public token info probe
        ti = c.stub.GetApiTokenInfo(pb.StringValue(value=token))
        print("GetApiTokenInfo:", msg_to_json(ti))
        # gentle authorized probe: list cloud apis
        try:
            r = c.stub.GetAllCloudApis(empty_pb2.Empty(), metadata=c.meta())
            print("GetAllCloudApis count:", len(r.apis))
            for a in r.apis:
                print(f"  - {a.name} user={a.userName} readOnly={a.readOnly} path={a.path}")
        except grpc.RpcError as e:
            print("GetAllCloudApis:", e.code().name, e.details())
        print("selftest OK")
    except grpc.RpcError as e:
        code = e.code().name if hasattr(e, "code") else "RPCError"
        emit_error("CONNECT",
                   f"cannot reach/authenticate CD2 at {server}: {code}",
                   "CloudDrive2 未运行 / 端口未开放 / 地址或 token 不对")
        return 1
    finally:
        c.close()

def cmd_whoami(positionals, named, json_blob, fmt, opts):
    cfg = load_config()
    server = opts.get("server") or cfg.get("server")
    if not server or not (opts.get("token") or cfg.get("token")):
        emit_error("CONFIG",
                   "no CD2 server/token configured; run: ./install.sh "
                   "(or: cd2 config set server HOST:PORT && cd2 config set token TOKEN)")
        return 2
    token = opts.get("token") if opts.get("token") is not None else cfg["token"]
    c = Client(server, token)
    try:
        ti = c.stub.GetApiTokenInfo(pb.StringValue(value=token))
        print(msg_to_json(ti, pretty=True))
    except grpc.RpcError as e:
        _handle_grpc_error(e, "GetApiTokenInfo")
        sys.exit(1)
    finally:
        c.close()


BUILTIN_COMMANDS = {
    "config": cmd_config,
    "list-rpcs": cmd_list_rpcs,
    "help": cmd_help,
    "selftest": cmd_selftest,
    "whoami": cmd_whoami,
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help") or \
            (argv[0] == "help" and len(argv) == 1):
        print(__doc__)
        print("\nTotal RPCs registered:", len(REGISTRY))
        print("Builtin commands:",
              ", ".join(sorted(BUILTIN_COMMANDS)))
        print("Destructive RPCs count:", len(DESTRUCTIVE_RPCS))
        return 0
    positionals, named, json_blob, fmt, opts = split_args(argv)
    pretty = opts.get("pretty", False)
    if not positionals:
        print(__doc__)
        return 1
    cmd = positionals[0]
    rest = positionals[1:]
    if cmd in BUILTIN_COMMANDS:
        return BUILTIN_COMMANDS[cmd](rest, named, json_blob, fmt, opts) or 0
    # RPC dispatch path
    rpc = cmd
    if rpc not in REGISTRY:
        # Helpful: maybe typo; show nearest matches
        near = [n for n in REGISTRY
                if (n.lower().startswith(rpc.lower())
                    or rpc.lower() in n.lower())][:8]
        emit_error("UNKNOWN_RPC", f"no such RPC {rpc!r}", near, rpc=rpc)
        return 2
    # safety: confirm destructive RPCs unless explicitly forced.
    if (rpc in DESTRUCTIVE_RPCS and not opts.get("skip_confirm")
            and not os.environ.get("CD2_CONFIRM")):
        # interactive terminal → prompt; non-interactive → refuse
        if sys.stdin.isatty():
            try:
                ans = input(f"[cd2] {rpc} is destructive. Continue? [y/N] ")
            except KeyboardInterrupt:
                print("aborted", file=sys.stderr)
                return 130
            if ans.strip().lower() not in ("y", "yes"):
                print("aborted", file=sys.stderr)
                return 130
        else:
            emit_error("CONFIRM",
                       f"refuse to run destructive RPC {rpc!r} non-interactively; "
                       "set CD2_CONFIRM=1, run from a TTY, or pass --dangerous-skip-confirm",
                       rpc=rpc)
            return 2
    cfg = load_config()
    server = opts.get("server") or cfg.get("server")
    if not server or not (opts.get("token") or cfg.get("token")):
        emit_error("CONFIG",
                   "no CD2 server/token configured; run: ./install.sh "
                   "(or: cd2 config set server HOST:PORT && cd2 config set token TOKEN)")
        return 2
    token = opts.get("token") if opts.get("token") is not None else cfg.get("token")
    timeout = opts.get("timeout")
    max_stream = opts.get("max_stream")
    c = Client(server, token, timeout=timeout)
    try:
        call_rpc(c, rpc, rest, named, json_blob, max_stream, fmt, pretty)
    except SystemExit:
        raise
    except grpc.RpcError as e:
        _handle_grpc_error(e, rpc)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001 - surface as JSON error envelope
        emit_error("INTERNAL", f"{type(e).__name__}: {e}", rpc=rpc)
        if os.environ.get("CD2_DEBUG"):
            traceback.print_exc()
        return 1
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
