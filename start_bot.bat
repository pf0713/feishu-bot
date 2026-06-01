@echo off
chcp 65001 >nul
title 飞书Bot - 实时通信中...
echo ============================
echo   飞书Bot 已启动
echo   保持此窗口不关闭
echo   手机飞书给 CC1 Bot 发消息
echo ============================
echo.
cd /d C:\Users\86151\Desktop\CC实验
python feishu_bot.py
pause
