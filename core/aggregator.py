"""
核心聚合器：多音源搜索合并

合并策略（见 docs/superpowers/specs/2026-12-26-source-provider-design.md §五.3）：
  1. 向每个启用的 provider 各要 limit 条结果（一个源出错不影响其他源）
  2. 轮转合并：a1, b1, a2, b2, ... —— 两个源在结果里均匀出现
  3. 按 (归一化标题, 归一化歌手) 去重；先出现的保留，后被去掉的在保留项的 alt_sources 里记下 id，
     供播放回退使用（同一首歌的另一个来源）
  4. 总数不超过 limit
"""
import re

from sources import get_providers


def _norm_key(song):
    """去重键：标题与歌手归一化（去括号内容、去 -· 两侧空白、转小写、压空白）"""
    def norm(s):
        s = (s or "").lower()
        s = re.sub(r"[\(\（\[【][^\)\）\]】]*[\)\）\]】]", "", s)   # 去掉括号及其内容
        s = re.sub(r"\s*[-·]\s*", "", s)
        s = re.sub(r"\s+", "", s)
        return s.strip()
    return (norm(song.get("title")), norm(song.get("artist")))


# ===== 相关性重排序（B 站式：关键词完整命中 > 部分 > 无；标题权重最高）=====
# 之前只是三源轮转交错，不按查询排序 → "搜夜曲出来测评耳机/演唱会片段"。
_PUNCT_SET = set(" \t\n\r-_-·•・,，。、:：;；!！?？\"'“”‘’()（）[]【】《》「」『』|｜/\\")
_PUNCT_RE = re.compile("[" + re.escape("".join(sorted(_PUNCT_SET))) + "]+")


def _tokens(text):
    """把查询/标题切成小写词元（去标点）；中文连续串整体保留。"""
    return [t for t in _PUNCT_RE.split((text or "").lower()) if t]


def relevance_score(song, query_tokens, query_joined):
    """0..1 相关性。查询词全部命中（标题或歌手）≈1；标题命中权重高于歌手；无命中 0。"""
    if not query_tokens:
        return 0.0
    title = (song.get("title") or "").lower()
    artist = (song.get("artist") or "").lower()
    title_n = _PUNCT_RE.sub("", title)
    artist_n = _PUNCT_RE.sub("", artist)
    both_n = title_n + artist_n
    n = len(query_tokens)
    score = 0.0
    # 完整短语命中（最强）：整条查询出现在标题 / 歌手 / 两者拼接里
    if query_joined and (query_joined in title_n or query_joined in artist_n or query_joined in both_n):
        score += 0.45
    # 每个查询词：命中标题 +0.35/n，只命中歌手 +0.2/n，没命中 0
    for t in query_tokens:
        if t in title_n:
            score += 0.35 / n
        elif t in artist_n:
            score += 0.2 / n
    # 全部词都命中（标题或歌手）→ 额外加分，接近 1
    if all((t in title_n or t in artist_n) for t in query_tokens):
        score += 0.2
    # 标题"干净"优先：标题去掉歌手名后恰好是查询的歌名（夜曲 / 中阮 夜曲 周杰伦 中的乐器前缀不算）
    title_wo_artist = title_n.replace(artist_n, "") if artist_n and artist_n in title_n else title_n
    song_words = [t for t in query_tokens if t not in artist_n]
    if song_words and title_wo_artist and all(t in title_wo_artist for t in song_words) and len(title_wo_artist) <= len("".join(song_words)) + 4:
        score += 0.12
    # B 站噪声标题降权：标题很长（像视频标题不像歌名）
    if len(title_n) > 40:
        score -= 0.15
    return max(0.0, min(1.0, score))


def search_all(query: str, limit: int = 20, page: int = 1):
    """搜索所有启用平台，轮转合并、去重，返回 {"results": [...], "total": n, "has_more": bool}"""
    per_source = []
    for src in get_providers(enabled_only=True):
        try:
            try:
                results = src.search(query, limit, page) or []
            except TypeError:
                # 旧签名的 provider（不接受 page）→ 只取第 1 页
                results = src.search(query, limit) or []
        except Exception as e:  # noqa: BLE001
            print(f"[Source:{src.name}] Error: {e}")
            results = []
        for r in results:
            r.setdefault("platform", src.name)
            r.setdefault("source_name", src.name)
        per_source.append(results)

    # 轮转合并
    interleaved = []
    max_len = max((len(x) for x in per_source), default=0)
    for i in range(max_len):
        for results in per_source:
            if i < len(results):
                interleaved.append(results[i])

    # 去重：先出现的保留；去掉的在保留项上记 alt_sources
    seen = {}
    unique = []
    for song in interleaved:
        if len(unique) >= limit:
            break
        key = _norm_key(song)
        if key[0] and key in seen:
            kept = seen[key]
            alt_id = song.get("id")
            if alt_id and alt_id != kept.get("id"):
                kept.setdefault("alt_sources", [])
                if alt_id not in kept["alt_sources"]:
                    kept["alt_sources"].append(alt_id)
            continue
        clean = {k: v for k, v in song.items() if k != "play_url"}   # 不把真实播放地址给前端
        seen[key] = clean
        unique.append(clean)

    # 相关性重排序：同一页内按与查询的相关度降序（稳定排序保留源内相对顺序）
    try:
        from core.lyricmatch import parse_video_title  # noqa: F401 — 可选，不依赖
    except Exception:
        pass
    qt = _tokens(query)
    qj = _PUNCT_RE.sub("", (query or "").lower())
    if qt and qj:
        # 用解析后的"真歌名+真歌手"参与打分（B 站标题噪声大）
        def _key(item):
            song = item[1]
            t, a = song.get("title", ""), song.get("artist", "")
            try:
                pt, pa = parse_video_title(t, a)
                if pt:
                    t, a = pt, (pa or a)
            except Exception:
                pass
            probe = {"title": t, "artist": a}
            return -relevance_score(probe, qt, qj)
        unique = [u for _, u in sorted(enumerate(unique), key=_key)]
        # 高相关的备选源（alt_sources）保留在去重结果里

    # has_more：任一源返回了满页 → 可能还有下一页（前端无限滚动据此决定继续）
    has_more = any(len(x) >= limit for x in per_source) and len(unique) >= limit
    return {"results": unique[:limit], "total": len(unique), "has_more": has_more, "page": page}
