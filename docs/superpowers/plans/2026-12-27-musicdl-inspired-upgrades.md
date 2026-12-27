# musicdl 借鉴升级：cookie / 音质 / 新源 / 标签 / 稳健性

来源：对 CharlesPikachu/musicdl 的调研（2026-12-27），用户选定全部 6 项。
不采纳：Widevine DRM 破解、内置他人凭据、18 个盗版站、免费代理池。

## Task 1: 网易云 cookie + 音质阶梯（①+②）
- `MUSIC_NETEASE_COOKIE` 环境变量（可选）：字符串原样或裸值包装成 `MUSIC_U=<值>`
- 所有网易云请求带 Cookie 头；无配置保持纯匿名行为不变
- `resolve_audio` 音质阶梯：有 cookie [999000, 320000, 128000]，匿名 [320000, 128000]，逐级降直到拿到 url
- 测试：打桩 sources.netease.requests，验证 Cookie 头 / 阶梯顺序 / 全 miss 返回 None
- 验收：无 cookie 行为与现状一致（回归）；带 cookie 时 VIP 曲可播（需真实 cookie，用户后续自测）

## Task 2: 下载后写 ID3 标签 + .lrc 歌词（④）
- 依赖 mutagen；B 站（yt_dlp 产物）与网易云（直链转发）下载完成后处理
- 标签：title/artist/album(如有)/封面；歌词：现有 lyrics 通道取，存同名 .lrc

## Task 3: 咪咕源（③）
- sources/migu.py，对齐 musicdl 的 migu 客户端思路（Android 版本号头 + hash 校验直链）
- 匿名可播；音质 128k 起，有 cookie 的会员音质后续再说

## Task 4: 下载直链预检 + 请求重试（⑥）
- 网易云下载前 HEAD/Range 探测（Content-Type/长度校验，失败即换下一级音质或报错）
- netease/migu 请求加 max_retries=2 的重试层（失败换 UA）

## Task 5: 酷狗源（⑤）—— ❌ 已放弃（2026-12-27，用户确认）
实测结论：酷狗官方移动 API（签名/参数完全按 musicdl 复刻，status=1 拿到直链）匿名下**任何音质档都只返回 60 秒试听片段**
（hash_offset end_ms=60000，128k 完整 3.6MB 实发 960KB）。完整播放只有登录 cookie（违反零登录约束）或第三方灰产接口
（musicdl 因此接了 8 个随时会死的第三方 API，不符合全官方 API 原则）。设备注册也被风控拒绝（df failure，完整设备信息+kg-* 头都无效）。
- 移动端 API 路线（kugouutils 思路）：设备注册 dfid + 请求签名 + tracker 直链
- 独立 task，风险：签名算法随 App 版本失效
