"""
播放器核心：基于 VLC 的音乐播放控制
支持延迟初始化，VLC 不可用时优雅降级
"""
import threading
import time
from typing import Optional, Callable, Dict

_vlc_available = False
try:
    import vlc
    _vlc_available = True
except (ImportError, NameError):
    pass


class MusicPlayer:
    def __init__(self):
        self.instance = None
        self.player = None
        self._vlc_ready = False
        
        self.current_song: Optional[Dict] = None
        self.playlist: list = []
        self.playlist_index: int = -1
        self.is_playing: bool = False
        self.is_paused: bool = False
        self.volume: int = 80
        
        self.on_song_change: Optional[Callable] = None
        self._monitor_thread: Optional[threading.Thread] = None
        self._running: bool = True
        
        if _vlc_available:
            self._init_vlc()
        
        self._start_monitor()
    
    def _init_vlc(self):
        try:
            self.instance = vlc.Instance("--no-xlib --quiet")
            self.player = self.instance.media_player_new()
            self.player.audio_set_volume(self.volume)
            self._vlc_ready = True
        except Exception as e:
            print(f"[Player] VLC init failed: {e}, using client-side playback")
            self._vlc_ready = False
    
    def _start_monitor(self):
        """监控播放状态变化的线程"""
        def monitor():
            last_state = None
            while self._running:
                if not self._vlc_ready:
                    time.sleep(0.5)
                    continue
                try:
                    state = self.player.get_state()
                    if state != last_state:
                        last_state = state
                        # State 6 = Ended
                        if state == vlc.State.Ended:
                            self._on_song_finished()
                        elif state == vlc.State.Playing:
                            self.is_playing = True
                            self.is_paused = False
                        elif state == vlc.State.Paused:
                            self.is_paused = True
                except Exception:
                    pass
                time.sleep(0.5)
        
        self._monitor_thread = threading.Thread(target=monitor, daemon=True)
        self._monitor_thread.start()
    
    def _on_song_finished(self):
        """当前歌曲播放完毕，自动播放下一首"""
        if self._vlc_ready and self.playlist_index < len(self.playlist) - 1:
            self.playlist_index += 1
            self._play_current()
    
    def _play_current(self):
        """播放当前索引的歌曲"""
        if not self._vlc_ready:
            return
        if 0 <= self.playlist_index < len(self.playlist):
            song = self.playlist[self.playlist_index]
            self.current_song = song
            play_url = song.get("play_url")
            if play_url:
                media = self.instance.media_new(play_url)
                self.player.set_media(media)
                self.player.play()
                self.is_playing = True
                self.is_paused = False
                if self.on_song_change:
                    self.on_song_change(song)
    
    def play(self, song: Dict):
        """播放单曲"""
        self.playlist = [song]
        self.playlist_index = 0
        self._play_current()
    
    def play_list(self, songs: list, start_index: int = 0):
        """播放列表"""
        self.playlist = songs
        self.playlist_index = start_index
        self._play_current()
    
    def pause(self):
        """暂停/恢复"""
        if not self._vlc_ready:
            return
        if self.is_playing and not self.is_paused:
            self.player.pause()
            self.is_paused = True
        elif self.is_paused:
            self.player.play()
            self.is_paused = False
    
    def resume(self):
        """恢复播放"""
        if not self._vlc_ready:
            return
        if self.is_paused:
            self.player.play()
            self.is_paused = False
    
    def stop(self):
        """停止播放"""
        if self._vlc_ready:
            self.player.stop()
        self.is_playing = False
        self.is_paused = False
        self.current_song = None
    
    def next(self):
        """下一首"""
        if self._vlc_ready and self.playlist_index < len(self.playlist) - 1:
            self.playlist_index += 1
            self._play_current()
    
    def previous(self):
        """上一首"""
        if self._vlc_ready and self.playlist_index > 0:
            self.playlist_index -= 1
            self._play_current()
    
    def set_volume(self, volume: int):
        """设置音量 0-100"""
        self.volume = max(0, min(100, volume))
        if self._vlc_ready:
            self.player.audio_set_volume(self.volume)
    
    def seek(self, seconds: int):
        """跳转到指定秒数"""
        if self._vlc_ready:
            self.player.set_time(seconds * 1000)
    
    def get_position(self) -> float:
        """获取当前播放位置（秒）"""
        if self._vlc_ready:
            return self.player.get_time() / 1000.0
        return 0
    
    def get_duration(self) -> float:
        """获取总时长（秒）"""
        if self._vlc_ready:
            return self.player.get_length() / 1000.0
        return 0
    
    def get_state(self) -> dict:
        """获取播放器状态"""
        return {
            "is_playing": self.is_playing,
            "is_paused": self.is_paused,
            "volume": self.volume,
            "current_song": self.current_song,
            "position": self.get_position(),
            "duration": self.get_duration(),
            "playlist_index": self.playlist_index,
            "playlist_length": len(self.playlist)
        }
    
    def shutdown(self):
        """关闭播放器"""
        self._running = False
        if self._vlc_ready:
            self.stop()
            self.player.release()
            self.instance.release()


# 全局单例（延迟初始化）
_player_instance = None

def get_player():
    global _player_instance
    if _player_instance is None:
        _player_instance = MusicPlayer()
    return _player_instance
