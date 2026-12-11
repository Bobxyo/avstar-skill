#!/usr/bin/env python3
"""Offline regression tests for the repeated-path split bug (no RPCs sent).

Run: python3 test_path_guard.py
Exit 0 = all good, 1 = regression.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clouddrive_pb2 as pb
from cd2 import build_positional, guard_paths, set_field

fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


# 1. CLI positional must produce exactly one path element
m = pb.MultiFileRequest()
build_positional(m, "DeleteFiles", ["/Stars/三宮つばき/DASS-927/javsubs91.txt"])
check("positional yields one element", list(m.path) == ["/Stars/三宮つばき/DASS-927/javsubs91.txt"],
      f"got {len(m.path)} elements")
check("clean batch path passes guard", guard_paths("DeleteFiles", m) is None)

# 2. the historical footgun: constructing with a bare str splits into chars
split = pb.MultiFileRequest(path="/Stars/x/MESU87C")
check("protobuf still splits bare str (guard must catch it)", len(split.path) > 1,
      f"len={len(split.path)}")
check("guard rejects split request", guard_paths("DeleteFiles", split) is not None)

# 3. explicit mount-root delete is refused
root = pb.MultiFileRequest()
root.path.append("/")
check("guard rejects '/'", guard_paths("DeleteFiles", root) is not None)

# 4. truncated paths are refused for destructive RPCs
short = pb.MultiFileRequest()
short.path.append("S")
check("guard rejects 1-char path", guard_paths("DeleteFiles", short) is not None)

# 5. read RPCs are untouched
read = pb.ListSubFileRequest(path="/Stars")
check("read RPC path allowed", guard_paths("GetSubFiles", read) is None)

# 6. newline-separated batch via --path
nl = pb.MultiFileRequest()
set_field(nl, "path", "/Stars/A/a.txt\n/Stars/A/b.txt")
check("newline batch -> 2 elements", len(nl.path) == 2, f"got {len(nl.path)}")
check("newline batch passes guard", guard_paths("DeleteFiles", nl) is None)

# 7. repeated assignment never splits a single str
one = pb.MultiFileRequest()
set_field(one, "path", "/Stars/A/a.txt")
check("set_field keeps single path intact", list(one.path) == ["/Stars/A/a.txt"], f"got {list(one.path)}")

# 8. MoveFile comma list still splits into absolute paths
mv = pb.MoveFileRequest()
build_positional(mv, "MoveFile", ["/Stars/A/1.mkv,/Stars/A/2.mkv", "/Stars/B"])
check("MoveFile comma split", len(mv.theFilePaths) == 2 and mv.destPath == "/Stars/B")
check("MoveFile passes guard", guard_paths("MoveFile", mv) is None)

print(f"\n{8 - len(fails)}/8 passed")
sys.exit(1 if fails else 0)
