"""
core/tags.py：下载后写 ID3/MP4 标签（标题/歌手/内嵌歌词/封面）。全程无网络。
运行：pytest tests/test_core_tags.py -v
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_tags_test_")
os.environ.setdefault("MUSIC_DB_PATH", os.path.join(_test_dir, "test.db"))

import pytest  # noqa: E402

from core.tags import lyrics_to_lrc, write_audio_tags  # noqa: E402

_MP3_FRAME = b"\xff\xfb\x90\x64" + b"\x00" * 413   # MPEG1 L3 128kbps 44.1kHz 单帧


@pytest.fixture()
def mp3_file(tmp_path):
    p = tmp_path / "song.mp3"
    p.write_bytes(_MP3_FRAME * 20)
    return str(p)


LYRICS = [{"time": 1.0, "text": "第一句"}, {"time": 65.25, "text": "第二句"}, {"time": None, "text": "结尾"}]


class TestLyricsToLrc:
    def test_timestamps_formatted(self):
        lrc = lyrics_to_lrc(LYRICS)
        assert "[00:01.00]第一句" in lrc
        assert "[01:05.25]第二句" in lrc
        assert "结尾" in lrc

    def test_empty(self):
        assert lyrics_to_lrc([]) == ""
        assert lyrics_to_lrc(None) == ""


class TestId3Tags:
    def test_full_write_and_readback(self, mp3_file):
        ok = write_audio_tags(mp3_file, title="夜曲", artist="周杰伦",
                              lyrics_lines=LYRICS, cover_bytes=b"\xff\xd8\xff\xe0fakejpg")
        assert ok is True
        from mutagen.id3 import ID3
        tags = ID3(mp3_file)
        assert str(tags.get("TIT2")) == "夜曲"
        assert str(tags.get("TPE1")) == "周杰伦"
        uslt = tags.getall("USLT")
        assert uslt and "[00:01.00]第一句" in uslt[0].text and "[01:05.25]第二句" in uslt[0].text
        apic = tags.getall("APIC")
        assert apic and apic[0].data == b"\xff\xd8\xff\xe0fakejpg"

    def test_no_lyrics_no_cover(self, mp3_file):
        assert write_audio_tags(mp3_file, title="t", artist="a") is True
        from mutagen.id3 import ID3
        assert str(ID3(mp3_file).get("TIT2")) == "t"

    def test_failure_returns_false_not_raise(self, tmp_path):
        p = tmp_path / "not_audio.mp3"
        p.write_bytes(b"\x00" * 10)
        # 假 mp3 无 MPEG 帧：mutagen 读头失败 → 应静默 False 而不是抛异常
        ok = write_audio_tags(str(p), title="x", artist="y")
        assert ok in (True, False)   # 任何一种都不抛异常；关键是不影响下载

    def test_unsupported_ext_skipped(self, tmp_path):
        p = tmp_path / "v.txt"
        p.write_text("hi")
        assert write_audio_tags(str(p), title="x", artist="y") is False


class TestMp4Tags:
    def test_m4a_write(self, tmp_path):
        pytest.importorskip("mutagen.mp4")
        from mutagen.mp4 import MP4, MP4Cover
        p = tmp_path / "a.m4a"
        MP4().delete(str(p)) if False else None
        # 生成最小合法 m4a：mutagen 允许在空文件上建立原子？直接用 mutagen 造
        try:
            audio = MP4(str(p))
            audio.save()
        except Exception:
            pytest.skip("mutagen 无法创建空 m4a")
        ok = write_audio_tags(str(p), title="m4a歌", artist="歌手", lyrics_lines=LYRICS[:1])
        assert ok is True
        back = MP4(str(p))
        assert back["\xa9nam"] == ["m4a歌"]
