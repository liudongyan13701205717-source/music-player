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

    # has_more：任一源返回了满页 → 可能还有下一页（前端无限滚动据此决定继续）
    has_more = any(len(x) >= limit for x in per_source) and len(unique) >= limit
    return {"results": unique[:limit], "total": len(unique), "has_more": has_more, "page": page}
