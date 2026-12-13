"""Rank local dictionary entries that also occur in recent, delivered dictations."""
from collections import Counter
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess

from doubao_input.personal_corrections import MAX_HOTWORDS

HAN = re.compile(r"[\u3400-\u9fff]+")
LATIN = re.compile(r"[A-Za-z]{4,24}")
CUSTOM = re.compile(r"[a-zA-Z]+,[1-9][0-9]*=([A-Za-z]{4,24}|[\u3400-\u9fff]{2,12})")
# Learned Pinyin dictionaries also contain sentence fragments. Only consider
# longer Chinese phrases with a recognizable domain suffix.
SUFFIXES = ("表格", "引擎", "系统", "框架", "平台", "模型", "数据库", "编辑器", "浏览器", "输入法",
            "工作台", "文档", "插件", "软件", "助手", "云盘", "协议", "服务器", "工具", "客户端",
            "公司", "集团", "大学", "学院", "研究院", "实验室", "出版社", "博物馆", "医院")
FRAGMENT = re.compile(r"^(?:我|你|他|她|它|这个|那个|一个|帮|请|打开|安装|使用|进行|在|用|把|从|的)|[了的着过吗呢]")
TOKEN = re.compile(r"[A-Za-z0-9_@./:+%#=\-]+|[\u3400-\u9fff]+")


def _version(path):
    try:
        info = path.stat()
        if path.is_file() and 0 < info.st_size <= 16 * 1024 * 1024:
            return path, info.st_mtime_ns, info.st_size
    except OSError:
        pass
    return None


@lru_cache(maxsize=1)
def _dictionary(custom, binary):
    terms = set()
    if custom:
        try:
            with custom[0].open(encoding="utf-8") as lines:
                for line in lines:
                    match = CUSTOM.fullmatch(line.rstrip("\r\n"))
                    if match:
                        terms.add(match[1].lower())
        except (OSError, UnicodeError):
            pass
    if binary:
        try:
            result = subprocess.run(["libime_pinyindict", "-d", str(binary[0]), "/dev/stdout"],
                                    check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=1, encoding="utf-8")
            for line in result.stdout.splitlines():
                fields = line.split()
                if len(fields) >= 2 and 2 <= len(fields[0]) <= 12 and HAN.fullmatch(fields[0]):
                    terms.add(fields[0])
        except (OSError, subprocess.SubprocessError, UnicodeError):
            pass
    prefixes = Counter(word[:2] for word in terms if HAN.fullmatch(word))
    names = {word for word in terms if word.isascii() or (
        len(word) >= 4 and word.endswith(SUFFIXES) and not FRAGMENT.search(word))}
    return names, {prefix for prefix, count in prefixes.items() if count >= 5}


def _matches(text, dictionary):
    for token in TOKEN.findall(text):
        if LATIN.fullmatch(token):
            if token.lower() in dictionary and not token.islower():
                yield token
        elif HAN.fullmatch(token):
            start = 0
            while start <= len(token) - 4:
                for length in range(min(12, len(token) - start), 3, -1):
                    word = token[start:start + length]
                    if word in dictionary:
                        yield word
                        start += length
                        break
                else:
                    start += 1


def rank_hotwords(rows):
    """Rows are newest first. Count a spelling at most once per dictation."""
    if not rows:
        return []
    root = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    folder = Path(root) / "fcitx5/pinyin"
    dictionary, common_prefixes = _dictionary(_version(folder / "customphrase"), _version(folder / "user.dict"))
    if not dictionary:
        return []
    scores = Counter()
    prefixes = set()
    spellings = {}
    for position, (text,) in enumerate(rows):
        seen = set()
        for word in _matches(text, dictionary):
            key = word.lower()
            if key in seen:
                continue
            seen.add(key)
            spellings.setdefault(key, word)
            if HAN.fullmatch(word) and len(word) >= 5:
                # A product name may only exist as the prefix of several long entries.
                prefixes.add(word[:2])
            scores[key] += 1 / (position + 1)
    # Promote a short product prefix only with separate contextual evidence.
    for prefix in prefixes & common_prefixes:
        usage = re.compile(r"(?:在|用|打开|登录|安装)" + prefix + r"(?=工作|上|里|中|[，。！？\s]|$)")
        score = sum(1 / (i + 1) for i, (text,) in enumerate(rows) if usage.search(text))
        if score:
            scores[prefix] = score
            spellings[prefix] = prefix
    ranked = [word for word in spellings.values()
              if len(word) == 2 or word[:2] not in spellings]
    ranked.sort(key=lambda word: (-scores[word.lower()], -len(word), word))
    return ranked[:MAX_HOTWORDS]
