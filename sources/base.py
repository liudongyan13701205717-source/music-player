"""
音源接口：所有音乐平台源实现同一组方法，路由层只与注册表打交道。

约定
- song.id 的规范形式是 ``<name>_<平台内ID>``（如 ``bilibili_BV1xx``、``netease_1945895728``）。
  收藏 / 歌单 / 播放统计 / 下载记录都用这个形式，前端也按前缀判断平台。
- 所有网络异常在 provider 内部捕获：search 失败返回 []，resolve_audio 失败返回 None，不向上抛。
  这样一个源挂了不会影响其他源。
"""
from __future__ import annotations

from typing import Optional


def request_with_retry(get_fn, url, tries=2, backoff=0.3, **kwargs):
    """带重试的 HTTP GET：瞬时网络错误（连接重置/超时）重试同一请求。

    get_fn 由调用方传入（通常是模块级 requests.get），保证测试打桩有效；
    重试耗尽后抛最后一个异常，由调用方决定降级方式。
    """
    import time as _time
    last = None
    for i in range(max(tries, 1)):
        try:
            return get_fn(url, **kwargs)
        except Exception as e:  # noqa: BLE001 — 网络类异常统一重试
            last = e
            if i < tries - 1 and backoff:
                _time.sleep(backoff)
    raise last


class SourceProvider:
    """一个音源。子类需实现 name / display_name 与四个方法。"""

    name: str = ""            # 平台标识，同时是 song.id 的前缀
    display_name: str = ""    # 给用户看的名字
    enabled: bool = True      # 用户可在设置里关闭

    # ---- 必须实现 ----
    def search(self, query: str, limit: int = 10) -> list:
        """搜索，返回统一结构的歌曲列表（见模块文档）。失败返回 []。"""
        raise NotImplementedError

    def resolve_audio(self, song_id: str) -> Optional[str]:
        """解析上游真实音频 URL。拿不到返回 None。供预检与流代理共用。
        song_id 可带或不带 ``<name>_`` 前缀。"""
        raise NotImplementedError

    def get_stream_url(self, song_id: str) -> Optional[str]:
        """本服务内的流地址，如 /api/stream/<name>?id=...。song_id 可带或不带前缀。"""
        raise NotImplementedError

    def proxy_headers(self) -> dict:
        """流代理向上游发请求时使用的请求头。"""
        return {}

    # ---- 工具 ----
    def strip_prefix(self, song_id: str) -> str:
        """去掉 ``<name>_`` 前缀。"""
        sid = str(song_id or "")
        prefix = self.name + "_"
        if sid.startswith(prefix):
            return sid[len(prefix):]
        return sid

    def full_id(self, platform_id: str) -> str:
        """补上 ``<name>_`` 前缀（已有则不重复）。"""
        pid = str(platform_id or "")
        if pid.startswith(self.name + "_"):
            return pid
        return "%s_%s" % (self.name, pid)

    def __repr__(self) -> str:
        return "<SourceProvider %s (%s) enabled=%s>" % (self.name, self.display_name, self.enabled)
