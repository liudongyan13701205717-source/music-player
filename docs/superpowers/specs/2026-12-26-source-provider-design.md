# 音源接口抽象 + 网易云接入 设计

> 日期：2026-12-26　　状态：**提案，待确认后开工**
> 前置：`2026-12-26-multi-source-research.md`（调研与方案，用户已确认）
> 范围：用户确认"先做内置源，再做插件运行时"。本文只覆盖**内置源**这一层。

---

## 一、目标与非目标

**目标**

1. 定义统一的音源接口 `SourceProvider`，新音源放进 `sources/` 就自动注册，**不改路由代码**。
2. 把现有哔哩哔哩音源改写为第一个 provider（**行为不变**）。
3. 新增网易云音乐作为第二个 provider。
4. 播放失败时**自动回退**到另一个源找同名歌。

**非目标**（后续阶段）

- MusicFree 插件运行时（单独设计）
- UI 重设计
- 酷狗 / QQ 内置（用户决定：走插件，不内置）

---

## 二、现状与问题

| 位置 | 现状 | 问题 |
|---|---|---|
| `routes/player.py` `api_get_play_url` | `if platform == "bilibili": ... else: 不支持的平台` | 平台判断硬编码在路由；加音源必须改路由 |
| `routes/player.py` `api_stream_bilibili` | B 站专用的整段流代理 | 每加一个源要复制一整段 |
| `core/helpers.py` `_is_song_playable` | 第一行 `_normalize_bvid(song)`，无 bvid 直接返回 `False` | **其他音源的歌会被静默判为"不可播放"并全部过滤掉** |
| `sources/__init__.py` | 已有 `register_source` / `search_source`，但只注册了 `search_fn` | 只能搜，没有"取播放地址 / 歌词 / 预检"的抽象 |
| `aggregator.py` `search_all` | 去重键只用 `id`，截断 `[:limit]` | 多源合并后，先到的源会挤掉后到的源（见 §五.3） |

**已具备、可直接复用的**（不用重做）：

- 搜索预检的并发框架 `_filter_playable_songs`
- 图片代理白名单**已包含**网易云域名（`music.163.com`、`126.net`、`127.net`）
- 歌词 `get_lyrics_multi(artist, title)` 按歌名歌手查，与平台无关——**网易云的歌直接可用**
- 网易云搜索与歌词端点已在 `sources/bilibili.py` 中验证可用

---

## 三、接口设计

### 3.1 `SourceProvider`（`sources/base.py`，新建）

```python
class SourceProvider:
    name: str            # "bilibili" | "netease"    —— 平台标识，也是 song.id 的前缀
    display_name: str    # "哔哩哔哩" | "网易云音乐"
    enabled: bool        # 默认 True；用户可在设置里关闭

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """返回统一结构的歌曲列表（见 3.2）。失败返回 []，不抛异常。"""

    def get_stream_url(self, song_id: str) -> str | None:
        """返回本服务内的流地址（如 /api/stream/<name>?id=...），拿不到返回 None。"""

    def resolve_audio(self, song_id: str) -> str | None:
        """解析出上游真实音频 URL。None 表示不可播。供预检与流代理共用，结果走缓存。"""

    def proxy_headers(self) -> dict:
        """流代理向上游发请求时使用的请求头（反检测用）。"""
```

**约定**：`song.id` 的规范形式是 `<name>_<平台内ID>`，如 `bilibili_BV1xx`、`netease_1945895728`。这是项目里已有的约定（收藏、歌单、播放统计、下载记录都用这个形式），前端有 4 处按 `bilibili_` 前缀判断平台，**新音源必须沿用**，否则前端要大改。

### 3.2 统一歌曲结构

与现有 B 站结果保持一致，前端零改动：

```python
{
    "id": "netease_1945895728",     # 规范形式
    "platform": "netease",
    "source_name": "netease",
    "title": "夜曲",
    "artist": "周杰伦",
    "album": "十一月的萧邦",         # 新增字段，B 站结果没有则为 ""
    "duration": 226,                 # 秒
    "cover_url": "https://p1.music.126.net/...",
    "play_url": "",                  # 必须为空或不含真实地址（aggregator 会剥掉）
}
```

B 站结果额外带 `_bvid`，前端用于显示与去重；网易云不带。

### 3.3 注册表（`sources/__init__.py`，改写）

```python
def register_provider(p: SourceProvider): ...
def get_providers(enabled_only=True) -> list[SourceProvider]: ...
def get_provider(name: str) -> SourceProvider | None: ...
```

保留现有的 `register_source` / `search_source` / `get_all_sources` 作为薄封装（**不破坏现有调用**），内部转调 provider。

自动发现：`sources/` 下每个模块若有模块级 `PROVIDER` 对象（`SourceProvider` 实例）即自动注册。现有 `bilibili.py` 末尾的 `register_source(...)` 改为提供 `PROVIDER`。

---

## 四、网易云 Provider（`sources/netease.py`，新建）

### 4.1 使用的端点（2026-12-26 实测）

| 用途 | 端点 | 说明 |
|---|---|---|
| 搜索 | `GET music.163.com/api/search/get?type=1&limit=N&s=Q` | ✅ 0.3 秒；`code==200` |
| 播放地址 | `GET music.163.com/api/song/enhance/player/url?ids=[id]&br=320000` | `data[0].url` 非空才可播 |
| 封面 | 搜索结果的 `album.picUrl` | 直接可用 |
| 歌词 | 复用现有 `get_lyrics_from_netease` | 不变 |

### 4.2 可播率的处理

实测匿名可播率约 50%（`fee=0` 与 `fee=8` 可播，`fee=1` 返回 `code=-110`）。所以：

- **搜索结果经预检后才返回**：播不了的直接不出现（而不是出现但点不开）。复用 `_filter_playable_songs`，只需让 `_is_song_playable` 按平台分发。
- 预检结果缓存（复用现有 `_cache_set_playable`，键用规范 id），TTL 沿用现有值。
- 缓解预检开销：搜索接口一次请求即可拿到全部候选，预检并发（现有 `max_workers=6`），实测单次 `player/url` 约 0.3 秒。

### 4.3 流代理

网易云返回的是**完整音频文件的直链**（`http://m70x.music.126.net/...mp3` 或 `.m4a`）。两种做法：

| 做法 | 说明 | 取舍 |
|---|---|---|
| (a) 直接把上游 URL 给前端 | 最简单 | 暴露上游地址；部分环境有防盗链；安卓 WebView 的 CORS 可能拦 |
| (b) 经本服务代理 `/api/stream/netease?id=...` | 与 B 站一致 | 多一跳，但行为统一、可缓存、可加请求头 |

**选 (b)**：与 B 站现有行为一致，前端播放逻辑完全不用区分平台。代理复用 B 站那段代码——**把流代理抽成一个按 provider 分发的通用端点**。

---

## 五、需要改动的现有代码

### 5.1 `core/helpers.py` `_is_song_playable`

**这是最容易漏的一处**：现在无 bvid 就返回 `False`。改为：

```python
def _is_song_playable(song):
    pid = _song_platform_id(song)            # 从 song["id"] / song["platform"] 解析 (provider, 平台内ID)
    provider = get_provider(pid.provider)
    if not provider: return False
    key = pid.full_id                        # 缓存键用规范 id
    cached = _cache_get_playable(key)
    if cached is not None: return cached
    ok = bool(provider.resolve_audio(pid.id))
    _cache_set_playable(key, ok, ...)
    return ok
```

B 站的缓存键**保持用 bvid**（不带前缀），以免让现有缓存失效、行为改变。

### 5.2 `routes/player.py`

- `api_get_play_url`：删掉 `if platform == "bilibili"` 分支，改为 `provider.get_stream_url(id)`；找不到 provider 才报"不支持的平台"。
- 流代理：新增通用端点 `/api/stream/<provider_name>`，按 provider 分发；**保留 `/api/stream/bilibili` 原路径**（前端与 PWA 缓存里有引用），内部转调同一逻辑。

### 5.3 `core/aggregator.py` `search_all`——多源合并策略

现有逻辑：所有源结果拼接 → 按 `id` 去重 → `[:limit]` 截断。单源时没问题；**多源时排在后面的源会被整体截掉**。改为**轮转合并**（round-robin）：

```
B站#1, 网易云#1, B站#2, 网易云#2, ...
```

这样两个源在结果里均匀出现。同名歌（标题+歌手归一化后相同）只保留先出现的那个，但**在保留的那条上记录备选** `alt_sources: ["netease_..."]`——回退时用（§六）。

去重键从 `id` 改为 `(title, artist)` 归一化串，否则同一首歌两个源会各占一行。

### 5.4 前端 `app.v8.js`

- 平台显示：现有 `indexOf('bilibili_') === 0 ? '哔哩哔哩' : (song.platform || '未知')` → 按前缀映射显示名（网易云显示"网易云音乐"）。
- 播放：无需改（后端返回的 `url` 已是本服务内的流地址）。
- 回退：见 §六，需要前端配合一处。

---

## 六、多音源回退

**触发**：`/api/player/url` 返回错误，或流代理返回 404/502。

**做法**：后端在 `api_get_play_url` 里处理——若目标 provider 解析失败，且这首歌有 `alt_sources`（或能按标题+歌手在别的 provider 里搜到），则自动改用备选，并在响应里带 `fallback_from` 字段。

```json
{"url": "/api/stream/netease?id=...", "fallback": true, "fallback_from": "bilibili"}
```

前端只在 `fallback: true` 时弹一句提示"已自动切换到网易云音乐"，不改变播放流程。

**边界**：备选也失败 → 返回原来的错误。回退最多尝试一次（不递归）。回退关闭开关：`MUSIC_SOURCE_FALLBACK=0` 可禁用。

---

## 七、设置

`GET/POST /api/sources`：列出 provider 及其 `enabled` 状态；用户可关闭某个源。状态存 SQLite（复用现有的设置表；若无则新增 `app_settings(key TEXT PRIMARY KEY, value TEXT)`）。关闭的源不参与搜索、预检、回退。

---

## 八、测试

**后端（pytest，全部打桩，不依赖网络）**

| 测试 | 验证 |
|---|---|
| `test_provider_registry` | 两个 provider 自动注册；`get_provider("bilibili")` 可取；未知返回 None |
| `test_netease_search_normalizes` | 网易云原始响应 → 统一结构：id 前缀、duration 秒、cover_url、platform |
| `test_netease_resolve_unplayable` | `code=-110` / `url` 为空 → `resolve_audio` 返回 None |
| `test_playable_filter_dispatches_by_platform` | **回归**：网易云的歌不会被 `_is_song_playable` 误判为不可播 |
| `test_play_url_dispatches_by_provider` | 网易云的歌 → `/api/stream/netease?id=...`；未知平台 → 400 |
| `test_stream_bilibili_path_still_works` | **回归**：旧路径 `/api/stream/bilibili` 仍可用 |
| `test_search_merges_round_robin` | 两源各 3 条 → 结果交替出现，不是前 3 条全来自一个源 |
| `test_search_dedup_same_song_keeps_alt` | 两源同一首歌 → 只留 1 条，且带 `alt_sources` |
| `test_fallback_switches_source` | B 站失败 + 有备选 → 返回网易云地址 + `fallback: true`；备选也失败 → 原错误 |
| `test_disabled_provider_excluded` | 关闭网易云 → 搜索结果不含它、回退不用它 |
| `test_bilibili_provider_behavior_unchanged` | **回归**：B 站 provider 的搜索结果与改写前逐字段一致 |

**前端（真实浏览器，`tests/frontend/run.js`）**

- 搜索结果里网易云的歌显示"网易云音乐"标签
- `fallback: true` 时出现切换提示

**联网冒烟**（手动，不进 CI）：真实搜索"夜曲 周杰伦"，确认两源都有结果、网易云的歌能播、回退生效。

---

## 九、风险与应对

| 风险 | 应对 |
|---|---|
| 网易云接口随时收紧 | provider 内所有异常捕获为 `[]` / `None`；一个源挂了不影响另一个（现有 `search_source` 已有 try/except，保留） |
| 预检变慢（每条一次请求） | 并发 + 缓存；预检只对前 `limit*3` 条做（现有行为） |
| 回退按标题歌手搜，可能匹配到翻唱 | 先用搜索时的 `alt_sources`（同一首歌的另一来源，准确）；只有没有备选时才现搜，且要求标题+歌手都匹配 |
| 旧缓存键不一致 | B 站缓存键保持 bvid 不变 |
| PWA Service Worker 缓存了 `/api/stream/bilibili` | 路径保留不变，新增的 `/api/stream/netease` 是另一个键，无冲突 |

---

## 十、工作量与提交切分

| 步骤 | 内容 | 预计 |
|---|---|---|
| 1 | `SourceProvider` + 注册表 + B 站 provider（行为不变，回归测试钉住） | 小 |
| 2 | 网易云 provider（搜索 / 解析 / 头）+ 打桩测试 | 小-中 |
| 3 | `_is_song_playable` 按平台分发；`/api/player/url` 与流代理按 provider 分发（保留旧路径） | 小 |
| 4 | `search_all` 轮转合并 + 去重 + `alt_sources` | 小 |
| 5 | 回退 | 中 |
| 6 | 设置端点 + 前端平台标签 / 回退提示 | 小 |
| 7 | 联网冒烟 + 前端真实浏览器测试 | 小 |

每步一个提交，每步全量回归（pytest + 前端）。

---

## 十一、请你确认

1. **流代理选 (b)**（经本服务代理，与 B 站一致）——同意吗？
2. **多源合并用轮转**（两源交替出现）——同意吗？另一种是"B 站优先，网易云只补 B 站没有的"。
3. **自动回退**：B 站播不了自动换网易云、并提示用户——同意吗？
4. 设置里允许用户**关闭某个音源**——需要吗？
