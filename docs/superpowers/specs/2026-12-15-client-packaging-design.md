# 设计：全平台客户端打包（2026-12-15）

## 意图与动机
音乐聚合播放器目前只有网页版（Flask + PWA）。目标是产出可下载安装的客户端安装包，
覆盖 Windows / macOS / Linux / Android / iOS(PWA)，用户下载后本地即可使用。

## 用户决策
- 形态：**全平台本地完整版**（桌面=PyInstaller 自托管；安卓=Chaquopy 内嵌 Python 服务端；iOS 只能 PWA）
- iOS：PWA"添加到主屏幕"引导，**指向局域网自托管**（电脑运行桌面版 → 手机 Safari 打开
  `http://<电脑局域网IP>:5050` → 添加主屏），不依赖任何线上服务器
- 安卓应用标识：`com.musicaggregator.app`，显示名"音乐聚合"，图标从现有素材风格生成

## 施工员检查已拍板项
1. 可写目录按平台分离（`core/paths.py`）：Windows=exe 同目录；macOS=`~/Library/Application Support/MusicAggregator`；
   Linux=`$XDG_DATA_HOME 或 ~/.local/share/MusicAggregator`（AppImage/.app 安装目录只读，且 macOS 首启
   App Translocation 会把 app 挪到随机只读路径）
2. Release 资产用**稳定文件名**（不带版本号，如 `MusicAggregator-windows-x64.zip`），
   `releases/latest/download/<名>` 直链永久有效；版本号看 Release 页
3. Windows x64 也进 CI 矩阵（公开仓库免费）；本机 PyInstaller 仅作开发验证
4. 桌面与安卓统一用 `/api/capabilities` 能力标志：非服务器版隐藏 MP3/MP4 下载入口
5. 服务器版下载管理（admin + downloads 表）保留不动；download.html 主链接改静态 Release 直链

## 目标
| 平台 | 产物 | 构建位置 |
|---|---|---|
| Windows x64 | onedir zip（含 exe） | 本机 PyInstaller |
| Windows arm64 | 同上 | CI（runner 可用则出，不可用则跳过并在 Release 注明） |
| macOS x64 + arm64 | .app 打 zip（或 universal2 合并） | CI macos-13(intel) / macos-14+(arm) |
| Linux x64 | AppImage + deb | CI ubuntu |
| Android | WebView+Chaquopy APK（自签名） | CI ubuntu（Gradle） |
| iOS | PWA 引导内容（下载页内嵌） | 无需构建 |

## 架构要点
1. **路径冻结适配**：新增 `core/paths.py`（`base_dir()`：frozen 模式取 exe 目录，源码模式取项目根）；
   `app.py`、`routes/main.py`（project_dir/templates/static）、日志目录改走它。data/、logs/ 仍在 exe 同目录生成。
2. **桌面入口** `desktop_main.py`：启动 create_app()（Flask 内置服务器，端口 5050 被占则顺延）→ 自动开浏览器 →
   主线程守护。Windows 用控制台版（黑窗口=日志，关窗即退）；macOS --windowed 出 .app。
3. **PyInstaller datas**：web/templates、static/ 打进包；onedir + zip 分发（onefile 启动慢且易报毒）。
4. **Android**：`android/` Gradle 工程，Chaquopy 运行 Flask（requirements 精简：flask、requests、bcrypt——
   bcrypt 若 Chaquopy 无预编译 wheel 则换 pbkdf2 分支，CI 实测定）；WebView 加载 `http://127.0.0.1:5050`；
   networkSecurityConfig 放行本机回环；**MP4下载/ffmpeg 在安卓不可用，前端检测 UA 或后端能力标志隐藏入口**；
   自签名 keystore **提交入库**（公开仓库、应用无敏感数据，签名一致性 > 私密性）。
5. **CI**：`.github/workflows/release.yml`——tag 推送（v*）或手动 dispatch 触发；矩阵构建；
   产物自动上传 GitHub Release（版本号取 tag）；同时跑 pytest 门禁，测试不过不出包。
6. **下载页**：`download.html` 各平台卡片链接指向 GitHub Releases 最新版稳定直链
   （`https://github.com/<user>/<repo>/releases/latest/download/<稳定文件名>`）；
   iOS 区块改为 PWA 局域网引导图文（电脑运行桌面版 → 手机访问 `http://<电脑IP>:5050`）。
   服务器上已有的 downloads 表管理方式保留，但下载页主链接改为静态 Release 直链（不依赖后台录入）。

## 非目标
- 不做代码签名证书（Windows SmartScreen 会提示"仍要运行"，接受）
- 不做自动更新
- 不打包 ffmpeg/yt_dlp 进任何平台（下载功能仅网页端服务器版可用）
- iOS ipa / TestFlight

## 风险
- Chaquopy 对 bcrypt（Rust abi3 wheel）支持未验证，CI 实测，失败则 Android 端密码哈希降级为
  hashlib.pbkdf2_hmac（生成格式加前缀区分，不影响服务端已有用户）
- GitHub Actions macos/windows runner 架构以实际标签为准
- WebView 音频播放依赖系统解码（m4a/aac 原生支持，风险低）

## 留给实现者的决定
- AppImage 用 appimagetool 还是打 deb 后转换
- Android 前端隐藏下载入口的检测方式（User-Agent 含 "MusicAggregator-Android"）
- Release changelog 的生成方式（tag message 即可）
