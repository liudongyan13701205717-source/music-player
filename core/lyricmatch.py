"""歌词匹配引擎（纯函数，无网络）：B站标题清洗 + 候选打分选优。

修复用户反馈「B 站的音乐它没有歌词，所以歌词都是错误的」的根因：
- B站视频标题带 【4K60帧】【动态歌词】(Live 2023) 等噪声，旧清洗只认 ASCII 括号
  且在首个连字符处盲切，把「周杰伦 - 夜曲」切成「周杰伦」；
- 网络歌词源直接取搜索第一首、零验证，错歌歌词被缓存并展示。

本模块只做纯字符串/列表运算，便于单元测试；网络交互留在 sources/bilibili.py。
"""
import difflib
import re

# B站/视频噪声标签词（出现在 【】「」『』[]()（） 内或作为尾部描述词时剥离）
_TAG_WORDS = (
    "4k", "60帧", "30帧", "mv", "live", "现场", "官方", "高清", "超清", "修复",
    "动态歌词", "歌词版", "歌词", "封面", "字幕", "完整版", "剪辑", "混剪",
    "合集", "纯音乐", "伴奏", "卡拉ok", "音频", "修复版", "版",
)
# 尾部描述词（连着歌名出现时剥掉，如「夜曲 Live 2023」「晴天 Remix」）
_TAIL_WORDS = (
    "remix", "mix", "cover", "karaoke", "instrumental", "acoustic",
    "official", "video", "audio", "lyric", "lyrics", "version", "feat",
    "featuring", "prod", "produced",
)
# 标签括号对（全角+半角）
_BRACKETS = "【】「」『』[]（）()<>《》〈〉"

_SPLIT_SEPS = re.compile(
    r"\s*[/、，,，]\s*|\s+(?:x|feat\.?|featuring|ft\.?)\s+|\s*&\s*",
    re.IGNORECASE,
)

_WS_RE = re.compile(r"[\s\u00a0\u3000]+")
# 标签整体：【...】「...」(...) 等（内容为噪声词或短装饰）
_TAG_RE = re.compile(r"[【「『\[(（<《〈][^【」』\])）>》〈]{0,24}[】」』\])）>》〈]")
# 「歌手 - 歌名」/「歌手: 歌名」分隔
_DASH_SPLIT_RE = re.compile(r"\s*[-—–]\s*")
_COLON_SPLIT_RE = re.compile(r"\s*[:：]\s*")
# 尾部 (feat. X) / (prod. X) 已被 _TAG_RE 覆盖；裸 feat 尾部：
_TAIL_FEAT_RE = re.compile(r"\s+(?:feat\.?|featuring|ft\.?)\s+.*$", re.IGNORECASE)
# 尾部 Live 年份 / 官方MV 等描述词串
_TAIL_DESC_RE = re.compile(
    r"\s*(?:(?:live|mv|版|remix|mix|cover|官方|高清|超清|修复|完整|剪辑|混剪|剪辑版|完整版|修复版|歌词版|动态歌词|纯音乐|伴奏)"
    r"(?:\s*(?:\d{2,4}|official|music|video|版|audio)?)*)+\s*$",
    re.IGNORECASE,
)


def _strip_outer_tags(text: str, always: bool = False) -> str:
    """循环剥掉首尾的标签括号块（always=True 或内容为噪声词/短装饰时整块去除）。"""
    changed = True
    while changed:
        changed = False
        for m in _TAG_RE.finditer(text):
            inner = m.group(0)[1:-1].strip().lower()
            if always or not inner or _is_tag_word(inner):
                text = text[: m.start()] + " " + text[m.end():]
                changed = True
                break
    return text


def _is_tag_word(inner_lower: str) -> bool:
    if not inner_lower:
        return True
    for w in _TAG_WORDS:
        if w == inner_lower or (w in inner_lower and len(inner_lower) <= len(w) + 2):
            return True
    # 纯数字/年份/分辨率
    if re.fullmatch(r"[\d\s.]*", inner_lower):
        return True
    return False


def _normalize_ws(s: str) -> str:
    return _WS_RE.sub(" ", s or "").strip()


def _split_artist_tokens(raw: str) -> list:
    """按分隔符切多个歌手，返回非空 token 列表。"""
    if not raw:
        return []
    parts = _SPLIT_SEPS.split(raw)
    return [p.strip(" \t\u00a0-—–·、") for p in parts if p.strip(" \t\u00a0-—–·、,")]


def clean_artist(raw: str) -> str:
    """清洗歌手名：去标签、去 feat 尾部、多人取主（首个）歌手。"""
    if not raw:
        return ""
    s = str(raw)
    stripped = _normalize_ws(_strip_outer_tags(s, always=True))
    if not stripped:
        # 整串就是一个标签（如「周深」）→ 取标签内容当歌手名
        inner = _normalize_ws(_strip_outer_tags(s.replace("【", " ").replace("」", " ").replace("「", " ").replace("『", " ").replace("』", " ").replace("】", " ")))
        inner = _normalize_ws(re.sub(r"[「」『』【】\[\]()（）<>《》〈〉]", "", s))
        s = inner
    else:
        s = stripped
    s = _TAIL_FEAT_RE.sub("", s)
    s = _normalize_ws(s)
    tokens = _split_artist_tokens(s)
    if not tokens:
        return ""
    return tokens[0]


def _side_equals_or_contains_artist(side: str, artist_tokens) -> bool:
    if not artist_tokens:
        return False
    side_norm = _norm_key(side)
    for tok in artist_tokens:
        tok_norm = _norm_key(tok)
        if not tok_norm:
            continue
        if side_norm == tok_norm or tok_norm in side_norm or side_norm in tok_norm:
            return True
    return False


def clean_title(raw: str, artist: str = "") -> str:
    """清洗B站视频标题得到歌名。

    规则：
    - 剥离 【】「」『』()（）[] 内的标签/噪声内容（4K60帧/动态歌词/MV 等）；
    - 「歌手 - 歌名」「歌手: 歌名」：若左侧等于/包含已知歌手，右侧为歌名；
    - 无歌手匹配时不盲切连字符（保留 "Jay-Chou" 风格歌名）；
    - 剥离尾部描述词（Live 2023 / 官方MV / 超清修复版 / Remix / feat. X）；
    - 空白/nbsp 规范化；无有效内容返回 ''。
    """
    if not raw:
        return ""
    s = str(raw)
    artist_tokens = [clean_artist(artist)] if artist else []
    artist_tokens = [t for t in artist_tokens if t]

    # 1) 《歌名》书名号：内容优先作为歌名候选
    book = re.search(r"《([^《》]{1,40})》", s)
    if book:
        inner = _normalize_ws(_strip_outer_tags(book.group(1)))
        if inner:
            return clean_title(inner, artist) if _needs_reclean(inner) else inner

    # 2) 剥离标签块
    s = _strip_outer_tags(s)
    s = _normalize_ws(s)
    if not s:
        return ""

    # 3) 「歌手 - 歌名」/「歌手: 歌名」拆分（仅在左侧匹配已知歌手时）
    parts = _DASH_SPLIT_RE.split(s, maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        left, right = parts[0].strip(), parts[1].strip()
        if _side_equals_or_contains_artist(left, artist_tokens):
            return clean_title(right, artist) if _needs_reclean(right) else _normalize_ws(right)
    parts = _COLON_SPLIT_RE.split(s, maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        left, right = parts[0].strip(), parts[1].strip()
        if _side_equals_or_contains_artist(left, artist_tokens):
            return clean_title(right, artist) if _needs_reclean(right) else _normalize_ws(right)

    # 4) 去书名号（已在 1 返回）
    s = re.sub(r"[《》]", "", s)
    s = _strip_outer_tags(s)
    s = _normalize_ws(s)

    # 5) 尾部 feat/prod
    s = _TAIL_FEAT_RE.sub("", s)

    # 6) 尾部描述词串（Live 2023 / 官方MV / 超清修复版 / Remix）
    s = _TAIL_DESC_RE.sub("", s)

    # 7) 再剥一轮标签 + 规范化
    s = _normalize_ws(_strip_outer_tags(s))
    if not s:
        return ""
    # 全是噪声词 → 空
    if _is_all_noise(s):
        return ""
    return s


def _needs_reclean(s: str) -> bool:
    return bool(_TAG_RE.search(s) or _TAIL_FEAT_RE.search(s) or _TAIL_DESC_RE.search(s))


def _is_all_noise(s: str) -> bool:
    words = re.split(r"[\s/、,]+", s)
    remain = [w for w in words if w and not _is_tag_word(_norm_key(w))]
    return not remain


def _norm_key(s: str) -> str:
    """归一化比较键：全角→半角、小写、去标点/空白。"""
    if not s:
        return ""
    t = _to_half_width(str(s)).lower()
    t = re.sub(r"[\s\u00a0\u3000\W_]+", "", t, flags=re.UNICODE)
    # \W 在 Python3 str 模式下不剥中文标点，手动补
    t = re.sub(r"[，。、；：？！·…—\-【】「」『』（）()《》〈〉\[\]<>\"'‘’“”]+", "", t)
    return t


def _to_half_width(s: str) -> str:
    out = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:
            out.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def title_similarity(a: str, b: str) -> float:
    """标题相似度 [0,1]：归一化后精确=1.0；包含关系高分；否则 SequenceMatcher。"""
    ka, kb = _norm_key(a), _norm_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    # 包含关系：短串完全出现在长串里 → 高分
    if ka in kb or kb in ka:
        short, long_ = (ka, kb) if len(ka) <= len(kb) else (kb, ka)
        # 去掉常见噪声尾巴后再比一次
        trimmed = re.sub(
            r"(live|mv|版|remix|mix|cover|karaoke|official|music|video|audio|"
            r"lyric|lyrics|version|feat|featuring|prod|produced|超清|高清|修复|"
            r"官方|完整|剪辑|混剪|动态|纯音乐|伴奏|字幕|\d+)+$",
            "", long_, flags=re.IGNORECASE,
        ) or long_
        ratio = len(short) / len(trimmed)
        if ratio >= 0.99:
            return 0.95
        return min(0.94, 0.75 + 0.2 * ratio)
    return difflib.SequenceMatcher(None, ka, kb).ratio()


def pick_best_match(candidates, want_title: str, want_artist: str):
    """从候选中选最优匹配；不达门槛返回 None（宁缺勿错）。

    Score = 0.6*title_sim + 0.4*artist_sim；
    返回最优仅当 title_sim >= 0.6 且（歌手匹配 或 title_sim >= 0.9）。
    平局取第一个。
    """
    if not candidates:
        return None
    want_t = clean_title(want_title, want_artist)
    want_a = clean_artist(want_artist)
    if not want_t:
        return None
    best = None
    best_score = -1.0
    for cand in candidates:
        cand_title = str(cand.get("title") or "")
        cand_artist = str(cand.get("artist") or "")
        t_sim = title_similarity(want_t, cand_title)
        if t_sim < 0.6:
            continue
        a_sim = _artist_similarity(want_a, cand_artist)
        if not (a_sim >= 0.6 or t_sim >= 0.9):
            continue
        score = 0.6 * t_sim + 0.4 * a_sim
        if score > best_score:
            best_score = score
            best = cand
    return best


def _artist_similarity(want_artist: str, cand_artist: str) -> float:
    """歌手相似度：任一 token 完全命中=1；否则取 token 间最大相似度。"""
    want_tokens = _split_artist_tokens(_strip_outer_tags(want_artist or "", always=True))
    cand_tokens = _split_artist_tokens(_strip_outer_tags(cand_artist or "", always=True))
    if not want_tokens or not cand_tokens:
        return 0.0
    best = 0.0
    for wt in want_tokens:
        wt_key = _norm_key(wt)
        if not wt_key:
            continue
        for ct in cand_tokens:
            ct_key = _norm_key(ct)
            if not ct_key:
                continue
            if wt_key == ct_key:
                return 1.0
            best = max(best, difflib.SequenceMatcher(None, wt_key, ct_key).ratio())
    return best
