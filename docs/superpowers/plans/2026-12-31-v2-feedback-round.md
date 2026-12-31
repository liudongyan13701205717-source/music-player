# v2.0.0 增补计划：用户 2026-12-31 新一轮反馈

> 状态：执行中。承接 `2026-12-30-v2-ui-rewrite-and-features-design.md`，优先级高于 Phase 2/3 剩余任务。

## 用户原话 → 任务映射

| 用户反馈 | 根因（真机确认） | 任务 | 状态 |
|---|---|---|---|
| "下载 MP3 音质选择字是白的背景也是白的" | 原生 `<select appearance:auto>`，Windows 系统绘制的展开面板白底白字 | T-A 自定义 select：appearance:none + 自绘箭头 + option 显式配色 + `color-scheme:dark` | ✅ `3a26ae7` |
| "MP3 和 MP4 都下载不了" | `routes/downloads.py` 调用 `_download_via_ytdlp` 但定义在 `180001b` 重构时被误删 → NameError 500；**服务器上同样是坏的** | T-B 恢复函数（quality 参数 + ID3 标签 + 临时文件清理）+ 6 项回归测试 | ✅ `5c4018d`（本机无 ffmpeg 仅影响本地转码，服务器有） |
| "B 站的没有歌词，就会瞎找一个" | ①标题清洗在首个 `-` 截断；②无脑取 `songs[0]`；③B 站 artist 是 UP 主名不是歌手 | T-C1 候选评分匹配（宁缺毋滥）✅ `ab2303e`；T-C2 `parse_video_title` 从标题解析真歌手 ✅ `6cef07b`；**T-C3 时长校验 + 多源并发 + 来源标注（本轮）** | 🔄 |
| "音乐可视化不错，参考网上做" | 当前 4 种模式（bars/wave/ring/particle）偏简单 | T-D 新增 3 种业界常见高级可视化：**频谱镜像瀑布**（MirrorSpectrum）、**环形频谱+旋转**（RadialBars，已有 ring 升级为分段旋转）、**粒子爆发**（BeatParticles 随鼓点爆发）。参考：Windows Media Player 环绕/条形、foobar2000 Shpeck、Web Audio 经典 demo（Boris Smus 的 "Song for Zealandia" 风格） | 🔄 |
| "做完本地仓库和服务器一样都是最新的" | — | T-E 部署：SFTP 全量同步 web/static/routes/core/sources + `systemctl restart gunicorn-music` + 冒烟（首页/搜索/下载/歌词） | 📋 Phase 3 |

## T-C3 歌词准确识别——本轮增强

现有匹配：`parse_video_title` → 网易云/QQ 各取 top5 → `pick_best_match`（0.6·标题相似度 + 0.4·歌手）。**新增三层保险**：

1. **时长校验**（最强信号）：B 站搜索结果带 `duration`（秒）。候选歌曲在网易/QQ 的 `duration` 与视频时长差 > ±8s（且不是 Live/翻唱/剪辑版）→ 扣分/拒绝。视频常含前奏口播/片尾，允许视频比歌曲**长 0~25s**，但**不能短**。
2. **多源并发取最优**：当前 netease 失败才试 qq（串行）。改为 `concurrent.futures` 并发请求两源，合并候选池统一评分，选全局最高分；分数相同优先网易云（LRC 质量更稳，含翻译）。
3. **来源与置信度透明**：响应增加 `confidence`（0-1）、`candidates_tried`；前端歌词面板显示"歌词来源：网易云 · 置信度高/中"，低置信度（<0.7）时默认折叠并提示"可能不是这首歌 · 反馈"。
4. **歌词内容合理性兜底**：匹配到的 LRC 若纯音乐/只有 1 行/首行为"此歌曲为没有填词的纯音乐" → 视为无效，继续找下一候选。
5. **反馈闭环**：已有 `POST /api/lyrics/feedback`；增加"不是这首歌 → 换一个候选"：反馈后记住被拒的 `(title, artist)` 候选，下次跳过它取次优。

## T-D 可视化增强

- 单 rAF 单 canvas 单 analyser（现有架构）；新增 3 种 mode：`mirror`（频谱上下镜像 + 峰值下落）、`radial`（64 段环形频谱，随低频能量旋转 + 中心封面）、`burst`（低频过阈值时粒子从中心爆发，带重力和衰减）。
- 参考效果：Windows Media Player "Bars"/"Alchemy"、Spectrum 2D 类 Web demo 的峰值保持（peak hold + fall）和对称镜像，这是"看起来专业"的两个关键细节。
- 点击 canvas 循环切换（现有）；设置弹层加可视化选择器（下拉，列出全部 7 种）。
- 性能：粒子上限 200、峰值数组复用、DPR 感知；低电量/`prefers-reduced-motion` 时降帧到 30fps。

## 执行顺序

T-C3 → T-D → Phase 2 剩余（B-14 悬浮歌词 / F5 智能歌单 / B-12 前端）→ Phase 3（导入导出 / 缓存 / 通知歌词 / **部署 T-E** / v2.0.0 发版）。
