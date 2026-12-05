"""Bind local source and browser observations to reviewed Remorswarm inputs."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


class BindingError(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BindingError("duplicate binding key")
        result[key] = value
    return result


def binding(file, identity, keys, optional=frozenset()):
    if file.stat().st_size > 8 * 1024 * 1024:
        raise BindingError("binding exceeds 8 MiB")
    data = json.loads(file.read_bytes(), object_pairs_hook=unique_object)
    if type(data) is not dict or not keys <= data.keys() <= keys | optional:
        raise BindingError("invalid binding fields")
    for key in keys - {"code_paths"}:
        pattern = r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}" if key == identity else r"[0-9a-f]{64}"
        if not isinstance(data[key], str) or not re.fullmatch(pattern, data[key]):
            raise BindingError("invalid binding identifier or digest")
    return data


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def safe_file(root, name):
    denied = {"", ".", "..", ".git", ".ux-loop", "node_modules", ".venv", "venv", "__pycache__"}
    if not isinstance(name, str) or len(name) > 2000 or not re.fullmatch(r"[A-Za-z0-9_./+-]+", name):
        raise BindingError("invalid scoped file")
    path = root
    for part in name.split("/"):
        path = path / part
        if part in denied or path.is_symlink():
            raise BindingError("unsafe scoped path")
    return path


def stat_key(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def scoped_names(names, minimum, maximum):
    if not isinstance(names, list) or not minimum <= len(names) <= maximum or not all(isinstance(p, str) for p in names):
        raise BindingError("invalid reviewed file list")
    result = set(names)
    if len(result) != len(names):
        raise BindingError("duplicate reviewed path")
    return result


def source_state(file, root, landing, intro):
    data = binding(file, "replay_id", {"replay_id", "code_revision", "code_paths"}, {"read_paths"})
    writes = scoped_names(data["code_paths"], 1, 500)
    reads = scoped_names(data.get("read_paths", []), 0, 4096)
    scope = writes | reads
    if writes & reads or any(head and head not in scope for head in (landing, intro)):
        raise BindingError("overlapping paths or route head outside reviewed scope")
    # Stack/source signals scan package metadata and supported source files. Do not
    # attach those signals to a narrower revision that cannot identify their bytes.
    src = safe_file(root, "src")
    package = safe_file(root, "package.json")
    if package.exists() and "package.json" not in scope:
        raise BindingError("audited package metadata outside reviewed scope")
    dirs = []
    if src.is_dir():
        for directory, children, files in os.walk(src, followlinks=False, onerror=raise_error):
            folder = Path(directory)
            dirs.append((folder.relative_to(root).as_posix(), stat_key(folder.stat())))
            if any((folder / child).is_symlink() for child in children + files):
                raise BindingError("symlink in source audit tree")
            for name in files:
                path = folder / name
                if path.suffix in {".js", ".jsx", ".ts", ".tsx", ".css"} or "skeleton" in name.lower():
                    if path.relative_to(root).as_posix() not in scope:
                        raise BindingError("audited source outside reviewed scope")
    story_dir = safe_file(root, ".storybook")
    if story_dir.is_dir():
        dirs.append((".storybook", stat_key(story_dir.stat())))
    # Matches uxloop.io.digest(code_snapshot(...)), including CRLF and missing
    # files (null), without retaining or copying a second source tree.
    write_hash = hashlib.sha256(b"{")
    audit_hash = hashlib.sha256(b"{") if reads else None
    first_write = True
    stamps = []
    for index, name in enumerate(sorted(scope)):
        path = safe_file(root, name)
        value = None
        if path.exists():
            before = stat_key(path.stat())
            if not path.is_file() or before[2] > 2 * 1024 * 1024:
                raise BindingError("invalid scoped file type or size")
            value = path.read_bytes().decode("utf-8")
            if before != stat_key(path.stat()):
                raise BindingError("source changed during collection")
            stamps.append((name, before))
        key = canonical(name) + b":"
        encoded = canonical(value)
        if name in writes:
            if not first_write:
                write_hash.update(b",")
            write_hash.update(key)
            write_hash.update(encoded)
            first_write = False
        if audit_hash is not None:
            if index:
                audit_hash.update(b",")
            audit_hash.update(key)
            audit_hash.update(encoded)
    write_hash.update(b"}")
    if write_hash.hexdigest() != data["code_revision"]:
        raise BindingError("scoped revision differs from reviewed binding")
    fingerprint = hashlib.sha256(canonical([sorted(dirs), stamps, landing, intro])).hexdigest()
    capture = {"replay_id": data["replay_id"], "code_revision": write_hash.hexdigest(), "fingerprint": fingerprint}
    if audit_hash is not None:
        audit_hash.update(b"}")
        capture["audit_revision"] = audit_hash.hexdigest()
        capture["audit_scope_sha256"] = hashlib.sha256(canonical(sorted(scope))).hexdigest()
    return capture


def raise_error(exc):
    raise exc


def probe(file):
    context = binding(file, "run_id", {"run_id", "scenario_digest", "code_revision"})
    template = Path(__file__).resolve().parents[1] / "assets/templates/visual-qa-probe.js"
    script = template.read_text(encoding="utf-8").strip().removesuffix(";")
    return ("(() => {\nconst observed =\n" + script + ";\n"
            "const {protocol, origin, pathname} = document.location;\n"
            "if (!(protocol === 'https:' || protocol === 'http:')) throw Error('HTTP(S) document required');\n"
            "return {...observed, capture: {..." + json.dumps(context) + ", origin, pathname, "
            "collected_at: new Date().toISOString()}};\n})()")


def main(args):
    if len(args) == 2 and args[0] == "probe":
        print(probe(Path(args[1])))
        return
    if len(args) not in (5, 6) or args[0] not in {"begin", "finish"}:
        raise BindingError("expected probe RUN_FILE or a source-audit invocation")
    state = source_state(Path(args[1]), Path(args[2]).resolve(), args[3], args[4])
    if args[0] == "finish":
        if len(args) != 6 or state != json.loads(Path(args[5]).read_bytes()):
            raise BindingError("source or binding changed during audit")
        del state["fingerprint"]
        state["collected_at"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(state))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except BindingError as exc:
        sys.exit(f"Loop binding rejected: {exc}")
    except (ValueError, OSError, RecursionError, RuntimeError):
        sys.exit("Loop binding rejected: unreadable or invalid collection input")
