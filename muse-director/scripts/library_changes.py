"""只读核对本地样片和已收录内容。标准输出为 JSON，不改动素材或登记表。"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


REGISTRY = Path(__file__).resolve().parents[1] / "references" / "sources.json"
EXTENSIONS = {".txt", ".md", ".pdf", ".docx", ".srt", ".vtt", ".mp4", ".mkv", ".webm",
              ".mov", ".m4v", ".avi", ".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".gif"}


def files_under(folder):
    """只看文档与画面。目录联接、隐藏项和导出的总目录不参与比较。"""
    for item in sorted(folder.iterdir()):
        if item.name.startswith((".", "~$")) or item.name == "文案汇总.md":
            continue
        if item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction()):
            continue
        if item.is_dir():
            yield from files_under(item)
        elif item.suffix.lower() in EXTENSIONS and item.is_file():
            yield item


def identity(name):
    """优先用作品 ID 归并主目录下同一作品的文案、视频和整组图片。"""
    prefix = re.match(r"^(\d+)[_ -]+", name)
    number = f"{int(prefix[1]):02d}" if prefix else ""
    suffix = re.search(r"(?:^|[_ -])(\d{12,})$", name)
    return (suffix[1] if suffix else name), number


def digest(paths, root):
    """按文件内容比较，忽略时间戳。保留组内相对位置，便于发现图号互换。"""
    parts = []
    for path in paths:
        relative = path.relative_to(root)
        role = "/".join(relative.parts[1:]) if len(relative.parts) > 1 else path.suffix.lower()
        start = path.stat()
        with path.open("rb") as stream:
            value = hashlib.file_digest(stream, "sha256").hexdigest()
        end = path.stat()
        if (start.st_size, start.st_mtime_ns) != (end.st_size, end.st_mtime_ns):
            raise ValueError(f"文件仍在写入，请稍后重查 {path.name}")
        parts.append((role, value))
    data = json.dumps(sorted(parts), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def compare(root, known):
    """仅报告待查看的作品。缺失和编号冲突都保留原登记。"""
    groups = {}
    numbers = {row["number"]: key for key, row in known.items() if row["number"]}
    for path in files_under(root):
        rel = path.relative_to(root)
        key, number = identity(rel.parts[0] if len(rel.parts) > 1 else path.stem)
        groups.setdefault((key, number), []).append(path)

    conflicts = set()
    by_id = {}
    for key, number in groups:
        if number and numbers.setdefault(number, key) != key:
            conflicts.update((key, numbers[number]))
        if by_id.setdefault(key, number) != number:
            conflicts.add(key)

    changes = []
    for (key, number), paths in groups.items():
        entry = {"number": number, "digest": digest(paths, root)}
        previous = known.get(key)
        if key in conflicts:
            state = "编号冲突"
        elif not previous:
            state = "新增"
        elif number != previous["number"]:
            state = "编号变化"
        elif entry != previous:
            state = "内容变化"
        else:
            continue
        changes.append({
            "state": state, "record": {key: entry},
            "files": [str(p.relative_to(root)) for p in paths],
        })
    missing = [key for key in known if key not in by_id]
    return {"checked": len(groups), "changes": changes, "missing": missing}


def check_index(known):
    """离线检查发布包中的编号、复拍入口、详解与抽帧，不依赖原素材目录。"""
    refs = REGISTRY.parent
    skill_root = refs.parent
    samples = (refs / "samples.md").read_text(encoding="utf-8-sig")
    table = (refs / "replicate.md").read_text(encoding="utf-8-sig")
    for key, row in known.items():
        if not isinstance(row, dict) or not isinstance(row.get("number"), str):
            raise ValueError(f"sources.json 记录格式错误: {key}")
        digest_val = row.get("digest", "")
        if not isinstance(digest_val, str) or not re.fullmatch(r"[0-9a-f]{64}", digest_val):
            raise ValueError(f"sources.json 的摘要不是合法 SHA-256: {key}")
    numbers = re.findall(r"^\| (\d{2,}) [^|\n]+\|", samples, re.M)
    if not numbers or len(numbers) != len(set(numbers)):
        raise ValueError("samples.md 未找到样片编号或存在重复编号")
    listed = [row["number"] for row in known.values() if row["number"]]
    if sorted(listed) != sorted(numbers):
        raise ValueError(f"sources.json 编号不一致，缺少 {sorted(set(numbers) - set(listed))}，"
                         f"多出 {sorted(set(listed) - set(numbers))}，重复 {len(listed) - len(set(listed))} 条")
    rows = [line for line in table.splitlines() if line.startswith("| [")]
    if [row.split()[1].removeprefix("[") for row in rows] != numbers:
        raise ValueError("replicate.md 的样片编号或顺序与 samples.md 不一致")

    frames = set()
    for number, row in zip(numbers, rows):
        fields = row.strip("|").split("|")
        link = re.search(r"\]\(([\w-]+\.md)#take(\d+)\)", fields[0])
        if len(fields) != 5 or not fields[-1].strip() or not link or link[2] != number:
            raise ValueError(f"复拍表第 {number} 条的列、真实镜头感或详解链接有误")
        chapter = (refs / link[1]).read_text(encoding="utf-8-sig")
        anchor = f'<a id="take{number}"></a>'
        if chapter.count(anchor) != 1:
            raise ValueError(f"{link[1]} 的 {anchor} 缺失或重复")
        part = chapter.split(anchor)[1].split('<a id="take')[0]
        if not re.match(rf"^#+ {number}\s", part.strip()) or "```text" not in part:
            raise ValueError(f"第 {number} 条详解标题或提示词缺失")
        if "图文" in fields[1]:
            continue
        filename = f"{number}.jpg"
        path = f"frames/{filename}"
        if f"]({path})" not in fields[1] or f"]({path})" not in part:
            raise ValueError(f"第 {number} 条的抽帧链接不一致")
        frames.add(filename)
    found = {f.name for f in (refs / "frames").glob("*.jpg") if f.is_file() and f.stat().st_size}
    if found != frames:
        raise ValueError(f"抽帧缺失或为空 {sorted(frames - found)}，多出 {sorted(found - frames)}")
    skill_md = (skill_root / "SKILL.md").read_text(encoding="utf-8-sig")
    linked_mds = set(re.findall(r"references/([\w-]+\.md)", skill_md))
    actual_mds = {p.name for p in refs.glob("*.md")}
    if linked_mds != actual_mds:
        raise ValueError(
            f"SKILL.md 与 references/*.md 不一致：未从 SKILL.md 直达 {sorted(actual_mds - linked_mds)}，"
            f"缺失文件 {sorted(linked_mds - actual_mds)}"
        )
    articles = sum(1 for row in known.values() if not row["number"])
    return {
        "cases": len(numbers),
        "videos": len(frames),
        "galleries": len(numbers) - len(frames),
        "articles": articles,
        "ref_docs": len(actual_mds),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("folder", nargs="?", help="待核对的本地样片目录")
    group.add_argument("--check-index", action="store_true",
                       help="离线核对技能内部编号、链接、锚点、抽帧与 SKILL.md 路由覆盖")
    args = parser.parse_args()
    try:
        registry = json.loads(REGISTRY.read_text(encoding="utf-8-sig"))
        if args.check_index:
            report = check_index(registry)
        else:
            report = compare(Path(args.folder).resolve(strict=True), registry)
        print(json.dumps(report, ensure_ascii=True, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(f"未完成核对，已保留原登记。{exc}")
