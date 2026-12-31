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
# 标签括号对（全角+半角）已内联进 _TAG_RE；此模块无其他引用。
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
class _TailDesc:
    """尾部描述剥离（线性扫描，零回溯）。

    旧实现是量词包量词的回溯正则（具体形式见 git 历史）——
    "夜曲"+30 位数字 实测 405 秒（ReDoS）。现在从右向左逐词判断：
    词在描述词表里 / 是 1-4 位数字 / 是分辨率 → 继续左剥；否则停。
    """

    _WORDS = frozenset((
        "live", "mv", "版", "remix", "mix", "cover", "官方", "高清", "超清", "修复",
        "完整", "剪辑", "混剪", "纯音乐", "伴奏", "歌词", "动态", "字幕", "official",
        "music", "video", "audio",
    ))
    _NUM = re.compile(r"^\d{1,4}[pk]?$", re.IGNORECASE)

    @classmethod
    def _is_desc(cls, tok: str) -> bool:
        low = tok.lower().strip("()（）[]【】「」")
        if not low:
            return True
        if low in cls._WORDS or cls._NUM.match(low):
            return True
        # 中文词允许粘连（"修复版"、"完整版"、"动态歌词"）
        return any(w in low for w in cls._WORDS if w not in ("mix",) and len(w) >= 2)

    @classmethod
    def _cut(cls, text: str) -> str:
        toks = text.split()
        while toks and cls._is_desc(toks[-1]):
            toks.pop()
        return " ".join(toks)

    @classmethod
    def sub(cls, _repl: str, text: str) -> str:
        return cls._cut(text)

    @classmethod
    def search(cls, text: str):
        cut = cls._cut(text)
        return None if cut == text else True


_TAIL_DESC_RE = _TailDesc
_TAIL_FEAT_RE = re.compile(r"\s+(?:feat\.?|featuring|ft\.?)\s+.*$", re.IGNORECASE)
# 尾部 Live 年份 / 官方MV 等描述词串。
# ReDoS 修复（round 1）：旧版嵌套量词 (…(?:…)*)* 灾难回溯（'夜曲'+' 完整版'*8 实测 ~11s）。
# 现为扁平结构：量词只作用于外层组，组内无非量化子组，长度天然线性。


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
        s = _normalize_ws(re.sub(r"[「」『』【】\[\]()（）<>《》〈〉]", "", s))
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
        # 去掉常见噪声尾巴后再比一次。
        # ReDoS 修复（round 1）：旧版 (…|\d+)+$ 嵌套 \d+ 回溯爆炸（'夜曲'+'1'*22 实测 ~2.2s）。
        # 数字/英文尾先由线性字符类剥离，再跑单词交替（无嵌套量词）——两步都线性。
        trimmed = re.sub(r"[\d\s]+$", "", long_)
        trimmed = re.sub(
            r"(?:live|mv|版|remix|mix|cover|karaoke|official|music|video|audio|"
            r"lyric|lyrics|version|feat|featuring|prod|produced|超清|高清|修复|"
            r"官方|完整|剪辑|混剪|动态|纯音乐|伴奏|字幕)+$",
            "", trimmed, flags=re.IGNORECASE,
        ) or long_
        ratio = len(short) / len(trimmed)
        if ratio >= 0.99:
            return 0.95
        return min(0.94, 0.75 + 0.2 * ratio)
    return difflib.SequenceMatcher(None, ka, kb).ratio()


def _duration_ok(want_dur, cand_dur):
    """时长一致性。B 站视频常含片头/片尾 → 视频可比歌曲长 0~25s，但不应更短。

    want_dur: 视频时长（秒）; cand_dur: 候选歌曲时长（秒）。任一缺失 → None（无法判断，不惩罚）。
    返回 (ok: bool|None, penalty: float)
    """
    try:
        w = float(want_dur)
        c = float(cand_dur)
    except (TypeError, ValueError):
        return None, 0.0
    if w <= 0 or c <= 0:
        return None, 0.0
    diff = w - c
    if abs(diff) <= 15:           # 几乎一致（不同版本/裁剪片头片尾的正常差异）
        return True, 0.0
    if -45 <= diff < -15:         # 视频略短：可能剪了片头，轻罚
        return False, 0.25
    if diff < -45:                # 视频明显更短 → 是剪辑/片段，不是完整歌曲
        return False, 1.0
    if diff > 90:                 # 视频明显更长 → 合集 / 串烧 / 大量口播
        return False, 0.5
    return False, 0.2             # 长 15~90s：live/慢版/片尾，轻罚


def pick_best_match(candidates, want_title: str, want_artist: str, want_duration=None):
    """从候选中选最优匹配；不达门槛返回 None（宁缺勿错）。

    Score = 0.6*title_sim + 0.4*artist_sim - duration_penalty；
    返回最优仅当 title_sim >= 0.6 且（歌手匹配 或 title_sim >= 0.9）且时长不冲突。
    时长校验（want_duration 给出时）能挡住"同名但完全不同的一首歌"（如钢琴版/翻唱/片段）。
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
        dur_ok, pen = _duration_ok(want_duration, cand.get("duration"))
        if dur_ok is False and pen >= 0.5:
            continue                      # 明显对不上：视频短一截或超长合集
        score = 0.6 * t_sim + 0.4 * a_sim - pen
        if score > best_score:
            best_score = score
            best = cand
    return best


def lyric_confidence(matched, want_title="", want_artist=""):
    """0-1 置信度：标题匹配 0.6 + 歌手匹配 0.4（无信息时取中间值 0.7）。

    want_title/want_artist 可能是 B 站原始噪声标题（"周杰伦-夜曲「…」"）+ UP 主名，
    先经 parse_video_title 解析出真歌手再比，否则会把正确匹配算成低置信。
    """
    if not matched:
        return 0.0
    try:
        pt, pa = parse_video_title(want_title or "", want_artist or "")
    except Exception:
        pt, pa = want_title, want_artist
    if not pt:
        pt = clean_title(want_title, want_artist) or want_title or ""
    if not pa:
        pa = clean_artist(want_artist)
    t = title_similarity(pt, str(matched.get("title") or "")) if pt else 0.7
    a = _artist_similarity(pa, str(matched.get("artist") or "")) if pa else 0.5
    return round(max(0.0, min(1.0, 0.6 * t + 0.4 * a)), 3)


# 纯音乐 / 无歌词的歌词正文特征（命中则视为"没有可用歌词"，绝不当作歌词展示）
_NO_LYRIC_PATTERNS = (
    "此歌曲为没有填词的纯音乐", "纯音乐，请欣赏", "这首歌没有歌词", "暂无歌词",
    "该歌曲为纯音乐", "instrumental", "纯音乐请欣赏", "没有填词的纯音乐",
)


def is_useless_lyrics(lyrics):
    """歌词是否等于没有：空 / 仅 1-2 行 / 文字命中"纯音乐无歌词"特征。"""
    if not lyrics:
        return True
    texts = [str(x.get("text") or "").strip() for x in lyrics if isinstance(x, dict)]
    texts = [t for t in texts if t]
    if not texts:
        return True
    joined = " ".join(texts).lower()
    for pat in _NO_LYRIC_PATTERNS:
        if pat.lower() in joined:
            return True
    return False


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


# ---------------------------------------------------------------------------
# B 站视频标题解析：搜索结果的 artist 字段是 UP 主名，真歌手藏在标题里
# （"周杰伦-夜曲「…」动态歌词" / "夜曲-周杰伦" / "Jay 周杰伦 - 夜曲"）。
# 独立函数，不改动 clean_title 的既有语义。正则全部扁平（无嵌套量词）防 ReDoS。
# ---------------------------------------------------------------------------
_PVT_PIPE_RE = re.compile(r"\s*[｜|]\s*.*$")
_PVT_SEP_RE = re.compile(r"\s*[-\u2013\u2014:：]\s*")
_PVT_BOOK_BRACKET_RE = re.compile(r"[《]([^《》]{1,20})[》]")
_PVT_QUOTE_BRACKET_RE = re.compile(r"\s*[「『【].*$")   # 歌词引文 / 标签：一律当尾部噪声
_PVT_LEAD_LATIN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._']*\s+")
_PVT_LEFTOVER_RE = re.compile(r"[「」『丨｜《》【】]")

# 非原曲特征词：命中即认为"这个视频不是这首歌的原版"（翻唱/Live/片段/教学/remix/伴奏）。
# 宁可不配词，也不给一份对不上的歌词（用户：没歌词就会去搜最像的，结果完全不一样）。
# 线性子串匹配，不用正则量词。
_NON_ORIGINAL_WORDS = (
    "翻唱", "cover", "翻自", "自弹自唱", "弹唱", "清唱", "学唱", "哼唱",
    "live", "现场", "演唱会", "音乐会", "大合唱",
    "片段", "剪辑", "cut", "预览", "预告", "snippet",
    "教学", "教程", "保姆级", "自学", "扒谱", "即兴",
    "remix", "dj版", "dj 版", "重低音", "车载", "加速版", "降速",
    "伴奏", "karaoke", "卡拉ok", "instrumental", "纯音乐", "白噪音", "助眠",
    "钢琴版", "吉他版", "八音盒", "lofi", "remake", "改编", "串烧", "合辑", "合集",
)
_NON_ORIGINAL_RES_RE = re.compile(r"\b\d{1,2}\s*(?:秒|s)\b", re.IGNORECASE)


_NOISE_TAG_PAIRS = (("【", "】"), ("「", "」"), ("『", "』"), ("[", "]"), ("(", ")"), ("（", "）"))


def _pvt_strip_noise_tags(text: str) -> str:
    """只剥首尾的【噪声标签】（内容是描述词/数字/短装饰）；《歌名》书名号永远保留。"""
    changed = True
    while changed:
        changed = False
        t = text.strip()
        for lo, hi in _NOISE_TAG_PAIRS:
            if t.startswith(lo) and hi in t:
                inner = t[1:t.index(hi)]
                if _is_tag_word(inner.strip().lower()) or len(inner.strip()) <= 6 or any(w in inner.lower() for w in ("无损", "hi-res", "hires", "4k", "8k", "高清", "超清", "修复", "remaster")):
                    text = t[t.index(hi) + 1:]
                    changed = True
                    break
            if t.endswith(hi) and lo in t:
                inner = t[t.rindex(lo) + 1:-1]
                if _is_tag_word(inner.strip().lower()) or len(inner.strip()) <= 6 or any(w in inner.lower() for w in ("无损", "hi-res", "hires", "4k", "8k", "高清", "超清", "修复", "remaster")):
                    text = t[:t.rindex(lo)]
                    changed = True
                    break
    return text


def is_non_original(title: str) -> bool:
    """标题是否表明这不是原曲（翻唱/片段/教学/remix 等）。"""
    t = " " + str(title or "").lower() + " "
    for w in _NON_ORIGINAL_WORDS:
        if w in t:
            return True
    if _NON_ORIGINAL_RES_RE.search(t):
        return True
    return False

# 描述词：命中即从该词起截断到行尾（零回溯：逐词扫描，不用正则量词）
_PVT_DESC_WORDS = (
    "mv", "live", "4k", "8k", "官方", "高清", "超清", "修复", "完整版", "剪辑", "混剪",
    "动态歌词", "歌词版", "字幕", "封面", "纯音乐", "伴奏", "新专辑", "即将发行",
    "无损音频", "hi-res", "hires", "remix", "feat", "ft", "prod",
    "百万级", "录音棚", "试听", "棚试听", "动态", "歌词", "原声", " OST",
)
_PVT_RES_TOKEN = re.compile(r"^\d{3,4}p$", re.IGNORECASE)


def _pvt_cut_at_descriptor(text: str) -> str:
    """从第一个描述词起截断。按空格/中点切词，顺序扫描一次，O(n)。"""
    tokens = re.split(r"\s+", text.strip())
    out = []
    for i, tok in enumerate(tokens):
        low = tok.lower().strip("[]()（）【】「」")
        hit = False
        if low in _PVT_DESC_WORDS or _PVT_RES_TOKEN.match(low):
            hit = True
        else:
            # 词内含描述词（"2160P修复版"、"MV版"、"动态歌词"）也视为描述
            for w in _PVT_DESC_WORDS:
                # CJK 描述词允许粘在一起（"百万级录音棚试听"）；ASCII 词要求长度接近（防 "live" 误伤 "liver"）
                cjk = any("一" <= ch <= "鿿" for ch in w)
                if w in low and (cjk or len(low) <= len(w) + 4):
                    hit = True
                    break
        if hit:
            break
        out.append(tok)
    return " ".join(out)



def _pvt_is_songlike(seg: str) -> bool:
    seg = seg.strip()
    if not seg or len(seg) > 20:
        return False
    if re.fullmatch(r"[\d\s.]*", seg):
        return False
    return not _is_tag_word(seg.lower())


def _pvt_clean_side(side: str) -> str:
    """剥掉一侧里的：歌词引文/标签、feat.、尾部描述（MV/修复版/Live/分辨率…）、首尾括号块。"""
    side = side.replace("丨", " ").replace("｜", " ")
    side = _PVT_QUOTE_BRACKET_RE.sub("", side)
    side = _TAIL_FEAT_RE.sub("", side)
    side = _pvt_cut_at_descriptor(side)
    side = _TAIL_DESC_RE.sub("", side)
    side = _strip_outer_tags(side, always=True)
    return _normalize_ws(side).strip(" -\u2013\u2014:：,，、")


def _pvt_pick(left: str, right: str, hint_key: str) -> tuple:
    """两段里选歌名：优先"短且非噪声"的一侧；UP 主名所在侧绝不可能是歌名。"""
    l, r = _pvt_clean_side(left), _pvt_clean_side(right)
    l_key, r_key = _norm_key(l), _norm_key(r)
    if hint_key and l_key == hint_key and r:
        return r, ""
    if hint_key and r_key == hint_key and l:
        return l, ""
    if not l and r:
        return r, ""
    if not r and l:
        return l, ""
    l_noise, r_noise = _is_all_noise(l), _is_all_noise(r)
    if l_noise and not r_noise:
        return r, ""
    if r_noise and not l_noise:
        return l, ""
    if len(l) <= len(r):
        return l, r          # 左短 → 左是歌名，右是歌手
    return r, l


def parse_video_title(raw_title: str, artist_hint: str = "") -> tuple:
    """从 B 站视频标题解析 (歌名, 歌手)。失败时退回 clean_title / clean_artist。"""
    raw = _normalize_ws(raw_title or "")
    if not raw:
        return "", clean_artist(artist_hint)
    hint_key = _norm_key(artist_hint or "")

    # 丨 是 B 站常见的分隔符："《夜曲》周杰伦丨百万级录音棚试听" → 当空格处理，
    # 让书名号后的歌手仍能被识别；后面的描述由 _pvt_cut_at_descriptor 处理。
    raw = _normalize_ws(raw.replace("丨", " ").replace("｜", " "))
    # 先剥歌词引文/【标签】和尾部描述（MV/修复版/新专辑《…》即将发行…），
    # 否则描述里的 "-"（Hi-Res）和《》会被误当成歌手分隔符/歌名。
    raw = _pvt_strip_noise_tags(raw)              # 先剥首尾噪声标签【4K】【无损】（保留《歌名》）
    raw = _PVT_QUOTE_BRACKET_RE.sub("", raw)       # 再剥「歌词引文」及其后
    raw = _TAIL_FEAT_RE.sub("", raw)
    raw = _pvt_cut_at_descriptor(raw)
    raw = _TAIL_DESC_RE.sub("", raw)
    raw = _normalize_ws(raw).strip()

    title, artist = "", ""

    # 0) 空格分隔的「歌手 歌名」（"周杰伦 晴天"）：只在前半像人名（≤6 字、无描述词）时拆
    if _PVT_SEP_RE.search(raw) is None and " " in raw.strip():
        parts0 = raw.strip().split(" ", 1)
        if len(parts0) == 2 and parts0[0] and parts0[1] and len(parts0[0]) <= 6 and not _is_all_noise(parts0[0]) \
                and _pvt_cut_at_descriptor(parts0[0]) == parts0[0] and hint_key and _norm_key(parts0[0]) != hint_key:
            title, artist = parts0[1].strip(), parts0[0].strip()

    # 1) 优先按第一个分隔符切两段（"周杰伦-夜曲" / "夜曲-周杰伦" / "Jay 周杰伦 - 夜曲"）。
    #    切分后每侧各自剥掉尾部 MV/修复版/歌词引文，避免后面的《别的歌》抢走歌名。
    parts = _PVT_SEP_RE.split(raw, maxsplit=1)
    if title:
        pass                      # 0) 已拆出「歌手 歌名」
    elif len(parts) == 2:
        title, artist = _pvt_pick(parts[0], parts[1], hint_key)
    else:
        # 2) 无分隔符：《》书名号段最像歌名（B 站习惯用《》标歌名）
        m = _PVT_BOOK_BRACKET_RE.search(raw)
        if m and _pvt_is_songlike(m.group(1)):
            title = m.group(1).strip()
            # 书名号前 / 后紧邻的短词优先当歌手（《夜曲》周杰伦 / 周杰伦《夜曲》）
            after = _pvt_clean_side(raw[m.end():])
            before = _pvt_clean_side(raw[: m.start()])
            for cand in (after, before):
                if cand and len(cand) <= 12 and not _is_all_noise(cand):
                    artist = cand
                    break
        else:
            title = _pvt_clean_side(raw)

    title = _pvt_clean_side(title)
    artist = _pvt_clean_side(artist)

    # 歌手侧去掉开头的拉丁艺名前缀："Jay 周杰伦" → "周杰伦"
    if artist:
        stripped = _PVT_LEAD_LATIN_RE.sub("", artist).strip()
        if len(stripped) >= 2:
            artist = stripped
    # UP 主名不是歌手
    if artist and hint_key and _norm_key(artist) == hint_key:
        artist = ""

    # 3) 兜底
    if not title or len(title) > 40 or _PVT_LEFTOVER_RE.search(title):
        fb = clean_title(raw_title or "", artist_hint)
        title = fb if (fb and len(fb) <= 40 and not _PVT_LEFTOVER_RE.search(fb)) else ""
    if not artist:
        artist = clean_artist(artist_hint)
    return title, artist
