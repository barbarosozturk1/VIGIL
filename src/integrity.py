"""Snapshot regular files in a small lab directory and compare SHA-256 digests."""
import hashlib
import json
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class File:
    digest: str
    identity: tuple


def read_file(path, before):
    """Reject concurrent replacements rather than publishing a mixed snapshot."""
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            raise OSError("File replaced while opening")
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
        after = os.fstat(stream.fileno())
        if (opened.st_size, opened.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError("File changed while reading")
    return File(digest.hexdigest(), (after.st_dev, after.st_ino))


def scan(folder):
    """Skip links and special files. Fail the entire scan on a read error."""
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise ValueError("monitored/ must be a real directory.")
    files = {}

    def visit(directory):
        for path in sorted(directory.iterdir()):
            meta = path.lstat()
            if stat.S_ISDIR(meta.st_mode):
                visit(path)
            elif stat.S_ISREG(meta.st_mode):
                name = path.relative_to(folder.parent).as_posix()
                files[name] = read_file(path, meta)

    visit(folder)
    return files


def init(root, sample=False):
    folder, state = root / "monitored", root / "runtime"
    for directory in (folder, state):
        if directory.is_symlink():
            raise ValueError("Project directories cannot be symbolic links.")
        directory.mkdir(exist_ok=True, mode=0o700)
    baseline = state / "baseline.json"
    if baseline.exists() or baseline.is_symlink():
        raise ValueError("Baseline already exists. Refusing to overwrite it.")
    if sample:
        if any(folder.iterdir()):
            raise ValueError("--sample requires an empty monitored/ folder.")
        samples = {"config.json": '{"version": 1}', "notes.txt": "VIGIL lab",
                   "documents/report.txt": "Draft", "documents/example.txt": "Sample",
                   "document.txt": "ABC"}
        for name, body in samples.items():
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(body)
    trusted = {name: entry.digest for name, entry in scan(folder).items()}
    with baseline.open("x", encoding="utf-8") as stream:
        json.dump(trusted, stream, sort_keys=True, indent=2)
        stream.write("\n")
    return len(trusted)


def load(root):
    baseline = root / "runtime/baseline.json"
    if baseline.parent.is_symlink() or baseline.is_symlink():
        raise ValueError("Unsafe baseline path.")
    if not baseline.is_file():
        raise ValueError("Initialize the trusted baseline with python3 vigil.py init first.")
    values = json.loads(baseline.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or any(
        not name.startswith("monitored/") or ".." in Path(name).parts or
        not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
        for name, digest in values.items()
    ):
        raise ValueError("Invalid baseline. Inspect runtime/baseline.json.")
    return values


def verdict(trusted, name, entry):
    if entry is None:
        return "DELETED"
    if name not in trusted:
        return "UNTRACKED"
    return "VERIFIED" if entry.digest == trusted[name] else "ALERT"


def compare(trusted, current):
    return [(verdict(trusted, p, current.get(p)), p)
            for p in sorted(trusted.keys() | current.keys())]


def changes(old, new):
    """Compare consecutive complete scans. Only pair unambiguous local moves."""
    old_ids = Counter(f.identity for f in old.values())
    new_ids = Counter(f.identity for f in new.values())
    added, removed = new.keys() - old.keys(), old.keys() - new.keys()
    by_id = {new[p].identity: p for p in added}
    moved, modified = {}, set()
    for name in sorted(removed):
        identity = old[name].identity
        if (identity[1] and old_ids[identity] == new_ids[identity] == 1
                and identity in by_id):
            dest = by_id[identity]
            # A write and rename between scans has no reliable observed order.
            # Only an earlier observed write may contribute to the paired rule.
            moved[name] = dest
    for name in old.keys() & new.keys():
        if old[name].digest != new[name].digest:
            modified.add(name)
    for name in sorted(modified):
        yield "MODIFIED", name, ""
    for name, dest in moved.items():
        yield "MOVED", name, dest
    for name in sorted(added - set(moved.values())):
        yield "CREATED", name, ""
    for name in sorted(removed - moved.keys()):
        yield "DELETED", name, ""
