# 音乐聚合播放器 (Music Aggregator)

跨平台音乐聚合播放器：聚合多个音源（**哔哩哔哩** + **网易云音乐** + **咪咕音乐**），提供搜索、播放、收藏、歌单、音频下载等功能。**完全免费，无需付费，匿名访客即可搜索和播放**；个人数据（收藏/歌单/下载记录等）按浏览器设备 ID 分桶，无需注册登录。Flask 后端 + gunicorn + nginx。

## 功能

- 🎵 搜索与播放（多音源，匿名可用）
- 🌟 每日推荐（基于听歌偏好）
- 💖 收藏与 M3U 导入/导出（匿名可用）
- 📋 我的歌单（建歌单、加歌、排序）
- ⬇️ MP3 / MP4 下载（匿名可用）
- 🖥 可打包为 Windows / macOS / Linux 桌面客户端

## 多音源

当前内置三个音源：**哔哩哔哩**（默认）、**网易云音乐** 与 **咪咕音乐**（后两者匿名直链）。

- **搜索合并**：两源结果轮转合并，同名歌曲归一化去重；网易云匿名可播的歌曲约占一半（付费/版权曲 `fee=1` 不可播）。
- **播放预检**：搜索阶段就解析网易云歌曲的可播性，不可播的条目直接从结果中剔除（结果缓存 24 小时，不重复预检）。
- **自动回退**：某首歌在自己的音源解析不出流时，自动到其他启用的音源找同一首歌（优先用搜索合并时记录的备选，否则按「歌名+歌手」搜索；歌名与歌手名都出现在候选标题里才算同一首——避免把伴奏、翻唱、同歌手的其他歌当成原唱）。回退成功时前端提示「已切换到 ×× 音源」，播放统计记录实际播放的那条。设置环境变量 `MUSIC_SOURCE_FALLBACK=0` 可关闭。
- **音源开关**：设置弹层可按音源启用/关闭（`GET /api/sources`、`POST /api/sources/<name>/toggle`），关闭的音源不参与搜索与回退；至少保留一个启用的音源，设置持久化在数据库，重启后保留。
- 酷狗 / QQ 音乐等曲库型音源未内置（滑块验证等反爬成本高），后续经插件机制接入。

## 架构

```
app.py              Flask 工厂入口（gunicorn 以 app:app 加载）
routes/             蓝图：main / search / player / favorites / downloads / playlists / lyrics / my / sources / common
core/               聚合、数据库、工具库（helpers）、热歌、播放器
sources/            音源适配（bilibili / netease / migu，SourceProvider 接口自动发现）
web/templates/      前端模板；static/ 静态资源
data/               SQLite 数据库（运行时生成，不入库）
```

## 本地运行

```bash
# 1. 安装依赖（Python 3.10+）
pip install -r requirements.txt

# 2. 启动（开发模式，默认监听 5050）
python app.py
# 或生产模式
gunicorn -w 2 --threads 8 --worker-class gthread --timeout 120 app:app
```

打开 http://127.0.0.1:5050 即可使用。数据库与日志目录（`data/`、`logs/`）首次启动自动创建。

## 环境变量

| 变量 | 说明 | 默认 |
|---|---|---|
| `PORT` | 监听端口 | `5050` |
| `MUSIC_DB_PATH` | SQLite 数据库路径 | `<项目>/data/favorites.db` |
| `BILI_COOKIE` | B站 Cookie（提升解析成功率，可选） | 无 |
| `MUSIC_SOURCE_FALLBACK` | 设为 `0` 关闭播放失败自动回退 | 开启 |

## 测试

```bash
pip install pytest
pytest -m "not live" -v   # 核心链路测试（无需网络与真实服务器）
pytest -m live            # 需本地服务器运行中
```

GitHub Actions 会在 push 时自动跑 `pytest -m "not live"`。

## 安全约定

- 代码库中**不含任何凭据**：服务器凭据、`.env` 均在 `.gitignore` 中排除。
- 无用户登录体系：个人数据按设备 ID 分桶（`X-Device-Id` 头，白名单校验；设备 ID 仅用于数据隔离，不是安全边界）。
- 全局限流、安全响应头、敏感路径拦截内置于 `routes/common.py`。
