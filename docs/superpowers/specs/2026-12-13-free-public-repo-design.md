# 设计：免费化改造 + 仓库公开（2026-12-13）

## 意图与动机
音乐聚合播放器取消全部付费机制（VIP/微信支付/收款码/每日额度），转为完全免费；
GitHub 仓库转为公开。匿名访客可直接搜索和播放，登录仅用于收藏等个性化功能。

## 目标
- 后端删除全部 VIP/支付/额度代码与端点
- 前端（网页+管理后台）删除全部 VIP/支付 UI 与逻辑
- 匿名可搜索、可播放；收藏/下载保留登录墙
- 仓库可安全公开：无凭据泄漏（含 git 历史）
- 部署到服务器验证

## 非目标
- 不删除服务器上已有的 vip/orders/payment_notifications 数据表（保留不动，代码不再引用）
- 不改 nginx / systemd 架构（仅给 systemd 加管理密码环境变量）
- 不做新的付费方案

## 访问策略（改后）
| 操作 | 匿名 | 登录 |
|---|---|---|
| 搜索/排行榜/每日推荐 | ✅ | ✅（favorited 标记） |
| 播放/音频流 | ✅ | ✅ |
| 收藏/M3U | ❌ 401 | ✅ |
| MP3/MP4下载 | ❌ 401 | ✅ |
| 管理后台 | 密码+token，不变 | — |

## 删除清单
- 整文件：routes/vip_pay.py、core/wechat_pay.py
- routes/common.py：_check_vip_or_block、_FREE_DAILY_LIMITS、_daily_usage、_check_daily_quota、get_remaining_quota；ADMIN_PASSWORD_HASH 默认值（改为仅环境变量，缺失时生成随机哈希并告警=管理员不可登录）
- routes/search.py、player.py、favorites.py、downloads.py：去 VIP/额度闸（保留登录墙的除外）
- routes/admin.py：grant-vip、grant-vip-by-email
- routes/__init__.py：vip_pay 蓝图注册
- core/database.py：vip/orders/payment_notifications 建表与全部相关函数；注册送7天VIP
- web/templates/index.html：VIP入口按钮、全屏付费页、7天试用横幅
- static/js/app_server_latest.js：VIP状态轮询、皇冠、额度显示、付款弹窗、require_vip 分支
- web/templates/admin.html：VIP开通处理、付款通知列表、收款码管理
- tests：VIP 相关用例删除；新增匿名搜索/播放用例（mock search_all，不打真实网络）

## 仓库公开的安全处理
1. 管理员密码轮换：生成新随机强密码，其 bcrypt 哈希写入服务器 systemd Environment；
   旧哈希（代码/历史中）作废
2. 历史审计结论：deploy_config.py 从未入库；.env.example 无真实密钥；
   AcoustID 为公开测试key；README 泄漏服务器 IP:SSH端口+root（全部历史提交）；
   旧管理员 bcrypt 哈希在历史中
3. 处置：**压缩历史为单个孤儿提交**强推 main，同时清除 IP 泄漏与旧哈希
4. README 重写：去 IP/端口/root，补免费说明与本地运行指南；启动服务.bat 里的旧路径顺带修正
5. 转公开：优先用本机 git 凭据调 GitHub API，失败则由用户在网页 Settings 操作

## 部署
- scripts/deploy_free.py：上传 app.py、routes/（删服务器上 vip_pay.py）、core/（删 wechat_pay.py）、
  web/static 前端文件；systemd 写入 MUSIC_ADMIN_PASSWORD_HASH；重启；curl 冒烟（匿名搜索200、
  收藏401、vip端点404、admin 用新密码可登录）
- 服务器 DB 旧表保留

## 留给实现者的决定
- 前端 VIP 删除后 UI 缺口的补位方式（如"开通VIP"按钮位置直接移除即可，无需替代元素）
- 测试中 mock 的具体方式（monkeypatch core.aggregator.search_all）
