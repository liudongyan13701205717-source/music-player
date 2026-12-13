#!/bin/bash
cd /opt/music-player

# 从 .env 读取敏感配置（切勿将密钥硬编码进仓库）
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi

export PORT="${PORT:-80}"

exec python3 app.py
