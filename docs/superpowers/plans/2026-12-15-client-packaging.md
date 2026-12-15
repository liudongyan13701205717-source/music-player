# 全平台客户端打包 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 产出 Windows/macOS/Linux 桌面客户端（PyInstaller 自托管）+ Android APK（Chaquopy 内嵌服务端）+ iOS PWA 局域网引导，tag 推送自动出包挂 GitHub Release。

**Architecture:** core/paths.py 统一路径（frozen 感知+平台可写目录）；desktop_main.py 桌面入口；android/ Gradle 工程（Chaquopy 跑同一套 Flask 代码）；release.yml 矩阵构建 → 稳定文件名上传 Release；download.html 静态直链+iOS引导。

**Tech Stack:** PyInstaller 6.x / Chaquopy 15.x (AGP 8.2, Gradle 8.6, Java 17) / GitHub Actions

**Spec:** docs/superpowers/specs/2026-12-15-client-packaging-design.md

## Global Constraints
- 客户端打包不含 ffmpeg/yt_dlp；`MUSIC_CLIENT_MODE=1` 时 `/api/capabilities` 返回 `{"downloads": false}`，前端隐藏下载入口
- Release 资产稳定文件名（无版本号）：`MusicAggregator-windows-x64.zip` / `MusicAggregator-macos-x64.zip` / `MusicAggregator-macos-arm64.zip` / `MusicAggregator-linux-x64.AppImage` / `MusicAggregator-linux-x64.deb` / `MusicAggregator-android.apk`
- 唯一文件名来源：`scripts/release_assets.py` 的 `ASSETS` 列表；CI 与 download.html 都引用它
- 可写目录：Windows=exe目录；macOS=`~/Library/Application Support/MusicAggregator`；Linux=`~/.local/share/MusicAggregator`
- 安卓 applicationId=`com.musicaggregator.app`，显示名"音乐聚合"；keystore 提交入库（自签名）
- 服务器版行为零变化：`MUSIC_CLIENT_MODE` 未设置时一切如旧；download.html 的 /api/downloads 管理区块保留
- 用户已授权全程不中断执行（inline），最终仍做整分支新鲜审查

## Review Focus
- frozen 模式下 templates/static 必须从包内加载、data/logs 必须写到平台可写目录（本地 exe 冒烟 + CI 各平台验证）
- 端口占用：5050 被占时桌面/安卓须顺延到 5050-5059 首个空闲口（test_pick_free_port）
- capabilities 必须在请求时读环境变量，不能 import 时固化（test_capabilities_env_runtime）
- download.html 的稳定文件名与 scripts/release_assets.py 完全一致（test_download_page_assets）
- Android bcrypt wheel 若 Chaquopy 无预编译版：database.py 加 `MUSIC_ANDROID_PWHASH=1` 分支用 pbkdf2（前缀 `$pbkdf2$`），CI 失败时启用——不预先实现，避免无谓复杂度

---

### Task 1: core/paths.py + capabilities 端点 + 前端隐藏下载

**Files:**
- Create: `core/paths.py`
- Modify: `app.py`、`routes/__init__.py`、`routes/main.py`、`routes/admin.py`、`routes/downloads.py`（仅 project_dir/log_dir 引用改 paths）、`static/js/app.v8.js`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Produces: `paths.base_dir()`（frozen→exe目录，源码→项目根）、`paths.data_dir()`（平台可写目录，自动创建）、`paths.template_dir()`、`paths.static_dir()`；`GET /api/capabilities` → `{"downloads": bool}`；前端启动时拉 capabilities，`downloads=false` 则隐藏所有下载入口元素

- [ ] **Step 1: 失败测试**

```python
def test_paths_base_dir_exists():
    from core import paths
    assert os.path.isdir(paths.base_dir())
    assert os.path.isdir(paths.data_dir())  # 自动创建

def test_capabilities_default_allows_downloads(client):
    r = client.get("/api/capabilities")
    assert r.get_json()["downloads"] is True

def test_capabilities_env_runtime(client, monkeypatch):
    monkeypatch.setenv("MUSIC_CLIENT_MODE", "1")
    assert client.get("/api/capabilities").get_json()["downloads"] is False
```

- [ ] **Step 2: 跑失败** → `pytest tests/test_core_flow.py -k capabilities or paths`
- [ ] **Step 3: 实现 core/paths.py + app.py/routes 各 project_dir 改引用 + /api/capabilities（routes/main.py，请求时读 os.environ）**
- [ ] **Step 4: app.v8.js 启动时 fetch /api/capabilities，downloads=false 时 `document.querySelectorAll('[data-needs-server-download]')` 全部隐藏（下载按钮/入口加该属性）**
- [ ] **Step 5: 全量测试通过** → `python -m pytest -m "not live"`
- [ ] **Step 6: Commit** `git commit -m "路径冻结适配+平台可写目录+capabilities能力标志"`

### Task 2: 桌面入口 + PyInstaller 本机验证

**Files:**
- Create: `desktop_main.py`、`music-desktop.spec`、`scripts/build_desktop_local.py`（可选，仅本机用）
- Test: `tests/test_core_flow.py`（pick_free_port 单测）

**Interfaces:**
- Consumes: Task 1 的 paths
- Produces: `python desktop_main.py` 可启动（源码模式冒烟）；`pick_free_port()` 返回 5050-5059 首个空闲端口；PyInstaller spec datas 含 web/templates、static

- [ ] **Step 1: 失败测试** `test_pick_free_port：占用5050（socket bind）后 pick_free_port() != 5050 且在5051-5059`
- [ ] **Step 2: 跑失败** → 实现 `desktop_main.pick_free_port()` + `main()`（起 serve 线程→webbrowser.open→join；frozen 时设置 `MUSIC_CLIENT_MODE=1`）
- [ ] **Step 3: 源码冒烟**：后台起 `python desktop_main.py`，curl `http://127.0.0.1:<port>/api/capabilities` → downloads=false；杀进程
- [ ] **Step 4: 本机打包**：`pip install pyinstaller` → `pyinstaller --noconfirm music-desktop.spec` → 运行 `dist/MusicAggregator/MusicAggregator.exe`，curl capabilities=downloads:false、首页200、`data/`在 exe 旁生成 → 清理 dist/build（保留 spec）
- [ ] **Step 5: Commit** `git commit -m "桌面客户端入口+PyInstaller spec"`

### Task 3: android/ Gradle 工程（Chaquopy）

**Files:**
- Create: `android/settings.gradle`、`android/build.gradle`、`android/gradle.properties`、`android/app/build.gradle`、`android/app/src/main/AndroidManifest.xml`、`android/app/src/main/java/com/musicaggregator/app/MainActivity.kt`、`android/app/src/main/res/`（adaptive icon vector + network_security_config + themes）、`android/keystore.jks`、`android/keystore.properties`、`android/app/src/main/python/server_main.py`（安卓启动脚本）、`android/.gitignore`

**Interfaces:**
- Consumes: 整个 Python 后端（CI 构建时 `git archive`/复制 core/ routes/ sources/ web/ static/ app.py 到 app/src/main/python/）；paths.data_dir 需识别 `MUSIC_ANDROID_FILES_DIR` env 作为可写目录
- Produces: `gradle assembleRelease` 产出 `app/build/outputs/apk/release/app-release.apk`；MainActivity 启动 Python（env: MUSIC_CLIENT_MODE=1, MUSIC_DB_PATH=<filesDir>/favorites.db, MUSIC_ANDROID_FILES_DIR=<filesDir>）→ WebView 加载 `http://127.0.0.1:<port>`

- [ ] **Step 1: 写全部工程文件**（Chaquopy 15.0.1 + AGP 8.2.2 + Gradle 8.6 + Java 17；`python { pip { install "flask" "requests" } }`；bcrypt 是否可装由 CI 裁决——失败则按 Review Focus 第5条加 pbkdf2 分支并把 bcrypt 移出安卓 requirements）
- [ ] **Step 2: 本地语法自查**（kt/gradle 无本地工具，静态走查 + XML well-formed 用 python ElementTree 验证）
- [ ] **Step 3: Commit** `git commit -m "安卓客户端工程：Chaquopy内嵌Flask+WebView"`

### Task 4: release.yml CI 矩阵

**Files:**
- Create: `.github/workflows/release.yml`、`scripts/release_assets.py`

**Interfaces:**
- Consumes: Task 1-3 产物；`scripts/release_assets.py` 的 `ASSETS = {稳定名: 产出路径模式}`
- Produces: tag `v*` 推送或手动 dispatch → 矩阵 job（windows-x64、windows-arm64[continue-on-error]、linux、macos-x64、macos-arm64、android）→ `release` job 用 gh CLI 建 Release 并 `gh release upload --clobber` 稳定名资产

- [ ] **Step 1: 写 scripts/release_assets.py**（ASSETS 字典 + `__main__` 打印，供 CI 与测试共用）
- [ ] **Step 2: 写 release.yml**：每平台 job 先跑 `pytest -m "not live"` 门禁 → 构建 → 上传 artifact；release job `needs` 全部（arm64 用 `if: always() && !failure() && !cancelled()` 逻辑容错）→ `gh release create "$TAG" --generate-notes || true` + 循环 upload --clobber
- [ ] **Step 3: Commit** `git commit -m "CI发版流水线：全平台矩阵构建+稳定直链Release"`

### Task 5: download.html 改造

**Files:**
- Modify: `web/templates/download.html`
- Test: `tests/test_core_flow.py`

**Interfaces:**
- Consumes: `scripts/release_assets.py` 的稳定名清单
- Produces: 顶部新增"官方客户端下载"静态卡片区（5个平台稳定直链，安卓包含"允许安装未知来源"提示）+ iOS PWA 局域网引导区块；下方原 `/api/downloads` 动态管理区块保留

- [ ] **Step 1: 失败测试**

```python
def test_download_page_assets_consistent(client):
    from scripts.release_assets import ASSETS
    html = client.get("/download").get_data(as_text=True)
    for name in ASSETS:
        assert name in html
    assert "添加到主屏幕" in html  # iOS PWA 引导
```

- [ ] **Step 2: 跑失败** → 改 download.html（先读现文件，保留其结构与管理区块）
- [ ] **Step 3: 测试通过 + Commit** `git commit -m "下载页：稳定直链客户端卡片+iOS PWA局域网引导"`

### Task 6: 全量验证

- [ ] `python -m pytest -m "not live"` 全过；`python -m py_compile` 全过
- [ ] 本机 exe 冒烟复跑一次（Task 2 产物）：首页200、capabilities downloads:false、data/ 在 exe 旁

### Task 7: 发版 + 部署 + 线上验证

- [ ] **Step 1: tag 推送** `git tag v1.0.0 && git push origin main --tags`
- [ ] **Step 2: 盯 CI**（gh api 轮询 run 状态；失败读日志修，重打 tag 或删 tag 重推）
- [ ] **Step 3: Release 资产核验**：`releases/latest/download/<每个稳定名>` 逐个 curl -I 200
- [ ] **Step 4: 部署**：download.html + app.v8.js + capabilities/paths 相关后端文件上服务器（deploy_free.py 模式新增脚本 scripts/deploy_packaging.py）；服务器 curl `/api/capabilities` → downloads:true（服务器版不受影响）、/download 200 含新卡片
- [ ] **Step 5: Android APK 人工抽验**：下载 APK 传到本机，用户自行安装验证（或说明如何验证）
