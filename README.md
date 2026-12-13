# 音乐聚合播放器 (Music Aggregator)

跨平台音乐聚合播放器：聚合多个音源（当前为 **哔哩哔哩**），提供搜索、播放、收藏、排行榜、音频下载与管理后台。**完全免费，无需付费，匿名访客即可搜索和播放**；登录账号仅用于收藏等个性化功能。Flask 后端 + gunicorn + nginx。

## 功能

- 🎵 搜索与播放（B站音源，匿名可用）
- 🏆 播放排行榜、每日推荐
- 💖 收藏与 M3U 导入/导出（需登录）
- ⬇️ MP3 / MP4 下载（需登录）
- 🛠 管理后台（用户管理、下载管理、搜索健康监控）

## 架构

```
app.py              Flask 工厂入口（gunicorn 以 app:app 加载）
routes/             蓝图：main / auth / search / player / favorites / admin / downloads / common
core/               聚合、数据库、工具库（helpers）、热歌、播放器
sources/            音源适配（bilibili）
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
| `MUSIC_ADMIN_PASSWORD_HASH` | 管理后台密码的 bcrypt 哈希；**未配置则管理员登录禁用**（服务正常启动） | 无 |
| `MUSIC_BCRYPT_ROUNDS` | 用户密码 bcrypt 轮数 | `11` |
| `BILI_COOKIE` | B站 Cookie（提升解析成功率，可选） | 无 |

生成管理密码哈希：

```bash
python -c "import bcrypt; print(bcrypt.hashpw('你的密码'.encode(), bcrypt.gensalt()).decode())"
```

## 测试

```bash
pip install pytest
pytest -m "not live" -v   # 核心链路测试（无需网络与真实服务器）
pytest -m live            # 需本地服务器运行中
```

GitHub Actions 会在 push 时自动跑 `pytest -m "not live"`。

## 安全约定

- 代码库中**不含任何凭据**：服务器凭据（`scripts/deploy_config.py`）、管理密码哈希、`.env` 均在 `.gitignore` 中排除。
- 全局限流、安全响应头、敏感路径拦截内置于 `routes/common.py`。
