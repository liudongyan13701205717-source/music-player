"""
核心聚合器：跨平台搜索入口
"""
from sources import search_source, get_all_sources


def search_all(query: str, limit: int = 20):
    """搜索所有启用平台，返回合并结果"""
    sources = get_all_sources()
    all_results = []
    for src in sources:
        results = search_source(src, query, limit)
        for r in results:
            r.setdefault("platform", src)
            r.setdefault("source_name", src)
        all_results.extend(results)
    # 去重
    seen = set()
    unique = []
    for song in all_results:
        sid = song.get("id", "")
        if sid and sid not in seen:
            seen.add(sid)
            # 过滤敏感字段：不返回play_url
            clean_song = {}
            for k, v in song.items():
                if k in ("play_url",):
                    continue
                clean_song[k] = v
            unique.append(clean_song)
    return {"results": unique[:limit], "total": len(unique)}