# -*- coding: utf-8 -*-
"""两个额外歌词源（服务端调用，用户设备零开销）：

- get_lyrics_from_lrclib : lrclib.net（免费开放库，按 歌名+歌手+时长 精确匹配）
- get_lyrics_from_kugou  : 酷狗官方歌词接口（krcs.kugou.com，两步：search → download）
都先过 parse_video_title 解析真歌手 + pick_best_match 严格校验（宁缺勿错），
与 netease/qq 一样在非原曲标题上直接返回 []。
"""
import base64
import re

import requests

from core.lyricmatch import (
    clean_artist, is_non_original, parse_video_title, pick_best_match,
)

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def _want(artist, title):
    """统一解析：返回 (want_title, want_artist) 或 None（非原曲/解析不出）。"""
    if is_non_original(title):
        return None
    want_title, want_artist = parse_video_title(title, artist)
    if not want_artist:
        want_artist = clean_artist(artist)
    if not want_title:
        return None
    return want_title, want_artist


def _parse_lrc_text(text):
    """把 LRC 文本解析成 [{time, text}]（与 bilibili._parse_lrc 同格式）。"""
    from sources.bilibili import _parse_lrc
    return _parse_lrc(text)


# ---------------------------------------------------------------------------
# LRCLIB（lrclib.net）— 免费开放，无需 key
# ---------------------------------------------------------------------------
def get_lyrics_from_lrclib(artist: str, title: str, duration=None) -> list:
    """lrclib.net：/api/search 拿候选（含 duration/syncedLyrics/plainLyrics）→ 严格匹配。"""
    w = _want(artist, title)
    if not w:
        return []
    want_title, want_artist = w
    try:
        r = requests.get("https://lrclib.net/api/search",
                         params={"track_name": want_title, "artist_name": want_artist},
                         headers={"User-Agent": _UA}, timeout=10)
        if r.status_code != 200:
            return []
        rows = r.json()
        if not isinstance(rows, list) or not rows:
            return []
    except Exception:  # noqa: BLE001
        return []
    candidates = []
    for it in rows[:10]:
        if not isinstance(it, dict):
            continue
        candidates.append({
            "title": it.get("trackName") or it.get("name") or "",
            "artist": it.get("artistName") or "",
            "duration": it.get("duration"),
            "_item": it,
        })
    best = pick_best_match(candidates, want_title, want_artist, want_duration=duration)
    if not best:
        return []
    it = best.get("_item") or {}
    get_lyrics_from_lrclib.last_matched = {"title": best["title"], "artist": best["artist"]}
    synced = it.get("syncedLyrics") or ""
    if synced:
        lines = _parse_lrc_text(synced)
        if lines:
            return lines
    plain = it.get("plainLyrics") or ""
    if plain:
        return _parse_lrc_text(plain)
    return []


# ---------------------------------------------------------------------------
# 酷狗官方歌词（krcs.kugou.com）— 两步：search → download（base64 的 LRC）
# ---------------------------------------------------------------------------
def get_lyrics_from_kugou(artist: str, title: str, duration=None) -> list:
    w = _want(artist, title)
    if not w:
        return []
    want_title, want_artist = w
    query = (want_artist + " " + want_title).strip()
    try:
        r = requests.get("https://krcs.kugou.com/search",
                         params={"ver": "1", "man": "yes", "client": "mobi", "keyword": query},
                         headers={"User-Agent": _UA}, timeout=10)
        if r.status_code != 200:
            return []
        data = r.json()
    except Exception:  # noqa: BLE001
        return []
    cands = (data or {}).get("candidates") or []
    if not cands:
        return []
    candidates = []
    for it in cands[:10]:
        if not isinstance(it, dict):
            continue
        # 酷狗 duration 单位是毫秒
        d = it.get("duration")
        try:
            dur_s = float(d) / 1000.0 if d else None
        except (TypeError, ValueError):
            dur_s = None
        candidates.append({
            "title": it.get("song") or "",
            "artist": it.get("singer") or "",
            "duration": dur_s,
            "_c": it,
        })
    best = pick_best_match(candidates, want_title, want_artist, want_duration=duration)
    if not best:
        return []
    c = best.get("_c") or {}
    lid, akey = c.get("id"), c.get("accesskey")
    if not lid or not akey:
        return []
    try:
        r2 = requests.get("https://krcs.kugou.com/download",
                          params={"ver": "1", "man": "yes", "client": "mobi",
                                  "id": lid, "accesskey": akey, "fmt": "lrc", "charset": "utf8"},
                          headers={"User-Agent": _UA}, timeout=10)
        if r2.status_code != 200:
            return []
        d2 = r2.json()
        content = d2.get("content") or ""
        if not content:
            return []
        text = base64.b64decode(content).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return []
    lines = _parse_lrc_text(text)
    if not lines:
        return []
    get_lyrics_from_kugou.last_matched = {"title": best["title"], "artist": best["artist"]}
    return lines
