"""Local JSON storage and version history. Only the instance holding the app lock writes."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import tempfile


LIMIT = 60
STAMP = "%Y%m%d-%H%M%S-%f"
VERSION = re.compile(r"notes-[0-9]{8}-[0-9]{6}-[0-9]{6}\.json")
ORIGINAL = "migration-original.json"


def parse_tags(values):
    """Accept editor text or a stored list, preserving first spelling and order."""
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list) or not all(isinstance(t, str) for t in values):
        raise ValueError("便签标签无效")
    unique = {}
    for value in values:
        for part in re.split(r"[,，、;；\r\n]+", value):
            tag = part.strip()
            if tag:
                tag.encode("utf-8")
                unique.setdefault(tag.casefold(), tag)
    return list(unique.values())


def classified(note, category, tags):
    if not isinstance(category, str):
        raise ValueError("便签分类无效")
    category = " ".join(category.splitlines()).strip()
    category.encode("utf-8")
    result = note.copy()
    result.pop("category", None)
    result.pop("tags", None)
    if category:
        result["category"] = category
    labels = parse_tags(tags)
    if labels:
        result["tags"] = labels
    return result


def decode(raw):
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("notes"), list) or not data["notes"]:
        raise ValueError("便签列表无效")
    for index, note in enumerate(data["notes"]):
        if not isinstance(note, dict) or not all(isinstance(note.get(k), str) for k in ("title", "body")):
            raise ValueError("便签内容无效")
        # Reject unpaired escaped surrogates that cannot be displayed or saved as UTF-8.
        note["title"].encode("utf-8")
        note["body"].encode("utf-8")
        offset = note.get("offset", 0)
        note["offset"] = offset if isinstance(offset, (int, float)) and 0 <= offset <= 1 else 0
        if "category" in note or "tags" in note:
            data["notes"][index] = classified(note, note.get("category", ""), note.get("tags", []))
    notes = data["notes"]
    i = data.get("selected", 0)
    selected = notes[i if type(i) is int and 0 <= i < len(notes) else 0]
    # Stable grouping also accepts older backups without the optional flag.
    if any(note.get("pinned") is True for note in notes):
        notes.sort(key=lambda note: note.get("pinned") is not True)
    return notes, next(idx for idx, note in enumerate(notes) if note is selected)


def write_atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(temp.name)
    try:
        with temp:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def versions(folder):
    if not folder.exists():
        return []
    return sorted((p for p in folder.iterdir()
                   if VERSION.fullmatch(p.name) and not p.is_symlink() and p.is_file()), reverse=True)


def available(folder):
    files = versions(folder)
    original = folder / ORIGINAL
    if original.is_file() and not original.is_symlink():
        files.append(original)
    return files


def snapshot(data: Path, folder: Path, *, force=False, now=None):
    try:
        raw = data.read_bytes()
    except FileNotFoundError:
        return None
    decode(raw)
    now = now or datetime.now()
    previous = versions(folder)
    if previous and not force:
        if previous[0].name.startswith(now.strftime("notes-%Y%m%d-%H")):
            return None
        if previous[0].read_bytes() == raw:
            return None
    while True:
        dest = folder / ("notes-" + now.strftime(STAMP) + ".json")
        if not dest.exists() and not dest.is_symlink():
            break
        now += timedelta(microseconds=1)
    write_atomic(dest, raw)
    # Keep the newly created version even if the system clock has moved backwards.
    for older in previous[LIMIT - 1:]:
        older.unlink(missing_ok=True)
    return dest


def restore(data: Path, folder: Path, source: Path):
    if (source.parent.resolve() != folder.resolve() or source.is_symlink() or
            not (VERSION.fullmatch(source.name) or source.name == ORIGINAL)):
        raise ValueError("请从本机备份目录选择便签岛的备份文件。")
    # Retention may rotate the selected version out while saving the pre-restore copy.
    raw = source.read_bytes()
    parsed = decode(raw)
    if data.exists():
        current = data.read_bytes()
        try:
            decode(current)
        except ValueError:
            # Quarantine is deliberately outside normal version retention.
            damaged = folder / ("damaged-" + datetime.now().strftime(STAMP) + ".json")
            if damaged.exists() or damaged.is_symlink():
                raise FileExistsError(damaged)
            write_atomic(damaged, current)
        else:
            snapshot(data, folder, force=True)
    write_atomic(data, raw)
    return parsed
