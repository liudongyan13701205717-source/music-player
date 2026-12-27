"""
下载后音频元数据：ID3/MP4 标签写入（标题/歌手/内嵌歌词/封面）。

纯工具层：无网络、无 Flask 依赖。任何失败都静默返回 False——
标签属于锦上添花，绝不能让一次成功的下载变成失败。
"""
import os


def lyrics_to_lrc(lyrics_lines):
    """把 [{"time": 秒, "text": 行}] 重建成 LRC 文本（[mm:ss.xx]行）。

    无时间戳的行（time 为 None）按原样输出；空输入返回空串。
    """
    out = []
    for ln in lyrics_lines or []:
        if not isinstance(ln, dict):
            continue
        text = (ln.get("text") or "").strip()
        if not text:
            continue
        t = ln.get("time")
        if isinstance(t, (int, float)) and t >= 0:
            total_cs = int(round(float(t) * 100))
            out.append("[%02d:%02d.%02d]%s" % (total_cs // 6000, (total_cs // 100) % 60, total_cs % 100, text))
        else:
            out.append(text)
    return "\n".join(out)


def write_audio_tags(path, title, artist, lyrics_lines=None, cover_bytes=None, cover_mime="image/jpeg"):
    """给音频文件写标签。支持 .mp3（ID3）与 .m4a（MP4 atoms）；其他扩展名跳过。

    返回 True 表示写入成功（或无可写内容）；False 表示失败（调用方应忽略）。
    """
    try:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".mp3":
            return _write_id3(path, title, artist, lyrics_lines, cover_bytes, cover_mime)
        if ext in (".m4a", ".mp4"):
            return _write_mp4(path, title, artist, lyrics_lines, cover_bytes)
        return False
    except Exception:  # noqa: BLE001
        return False


def _write_id3(path, title, artist, lyrics_lines, cover_bytes, cover_mime):
    from mutagen.id3 import ID3, TIT2, TPE1, USLT, APIC
    try:
        tags = ID3(path)
    except Exception:  # noqa: BLE001 — 无头/坏文件，从空标签开始
        tags = ID3()
    if title:
        tags.add(TIT2(encoding=3, text=str(title)))
    if artist:
        tags.add(TPE1(encoding=3, text=str(artist)))
    lrc = lyrics_to_lrc(lyrics_lines)
    if lrc:
        tags.add(USLT(encoding=3, lang="chi", desc="", text=lrc))
    if cover_bytes:
        tags.add(APIC(encoding=3, mime=cover_mime or "image/jpeg", type=3, desc="cover", data=cover_bytes))
    tags.save(path)
    return True


def _write_mp4(path, title, artist, lyrics_lines, cover_bytes):
    from mutagen.mp4 import MP4, MP4Cover
    audio = MP4(path)
    if title:
        audio["\xa9nam"] = [str(title)]
    if artist:
        audio["\xa9ART"] = [str(artist)]
    lrc = lyrics_to_lrc(lyrics_lines)
    if lrc:
        audio["\xa9lyr"] = [lrc]
    if cover_bytes:
        mime = "image/jpeg" if cover_bytes[:3] == b"\xff\xd8\xff" else "image/png"
        audio["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG if mime == "image/jpeg" else MP4Cover.FORMAT_PNG)]
    audio.save()
    return True
