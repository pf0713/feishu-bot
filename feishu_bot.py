# -*- coding: utf-8 -*-
"""
飞书实时通信 Bot — 手机飞书 ↔ Claude ↔ 电脑控制
用法: 双击 start_bot.bat 启动，保持窗口不关
"""
import json, os, sys, io, time, subprocess, requests as req

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

APP_ID = os.getenv("FS_APP_ID", "")
APP_SECRET = os.getenv("FS_APP_SECRET", "")
CHAT_ID = os.getenv("FS_CHAT_ID", "")
BASE = "https://open.feishu.cn/open-apis"
WORK_DIR = r"C:\Users\86151\Desktop\CC实验"


def log(s):
    t = time.strftime('%H:%M:%S')
    print(f"[{t}] {s}", flush=True)


def get_token():
    r = req.post(f"{BASE}/auth/v3/tenant_access_token/internal",
                 json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10)
    return r.json()["tenant_access_token"]


def get_msgs(token):
    r = req.get(f"{BASE}/im/v1/messages",
                headers={"Authorization": f"Bearer {token}"},
                params={"container_id_type": "chat", "container_id": CHAT_ID,
                        "sort_type": "ByCreateTimeDesc", "page_size": 20}, timeout=10)
    return r.json().get("data", {}).get("items", [])


def send(token, text):
    try:
        r = req.post(f"{BASE}/im/v1/messages",
                     headers={"Authorization": f"Bearer {token}"},
                     params={"receive_id_type": "chat_id"},
                     json={"receive_id": CHAT_ID, "msg_type": "text",
                           "content": json.dumps({"text": text})}, timeout=10)
        return r.json().get("code") == 0
    except Exception as ex:
        log(f"send err: {ex}")
        return False


SYSTEM_PROMPT = """你是「杨」的养生公众号助手，运行在 Windows 电脑上。

你的日常工作:
- 每天14:00自动爬取抖音/微博热点 → 生成养生类推文 → 推送公众号草稿 → 飞书通知审核
- 用户可以通过飞书远程命令你做: 推文(立即生成)、发布(发布草稿)、关机(远程关机)

你的公众号风格: 直接犀利，结合热点说养生，金句"人生小满胜万全"
用户叫「杨」，你的语气要简洁、接地气，像朋友聊天。"""


def call_claude(prompt):
    """调用本地 Claude CLI"""
    try:
        full_prompt = f"{SYSTEM_PROMPT}\n\n用户说: {prompt}\n请简洁回复（400字以内）:"
        escaped = full_prompt.replace('"', '""')
        r = subprocess.run(
            f'claude -p "{escaped}" --permission-mode bypassPermissions',
            capture_output=True, timeout=180,
            cwd=WORK_DIR, shell=True,
        )
        # 二进制模式读取，UTF-8解码
        raw = r.stdout or r.stderr or b""
        out = raw.decode('utf-8', errors='replace').strip()
        if out:
            return out[:4000]
        return None
    except subprocess.TimeoutExpired:
        return "(Claude 超时)"
    except Exception as ex:
        return f"(Claude调用失败: {ex})"


# ===== 推文相关 =====
WX_APP_ID = "wx7cb6dd73f98d6292"
WX_APP_SECRET = "052da267913710c36d6e2c2d004ac15a"
WX_BASE = "https://api.weixin.qq.com/cgi-bin"


def get_wx_token():
    r = req.get(f"{WX_BASE}/token", params={
        "grant_type": "client_credential",
        "appid": WX_APP_ID, "secret": WX_APP_SECRET,
    })
    return r.json()["access_token"]


def run_daily_workflow():
    """触发每日推文生成"""
    log("触发推文生成...")
    try:
        r = subprocess.run(
            f'python "{WORK_DIR}/daily_workflow.py"',
            capture_output=True, timeout=300,
            cwd=WORK_DIR, shell=True,
        )
        out = (r.stdout or r.stderr or b"").decode('utf-8', errors='replace')
        log(f"daily_workflow 完成")
        # 提取最后几行日志
        lines = [l for l in out.split('\n') if l.strip()][-5:]
        return "推文已生成并推送草稿箱。\n" + "\n".join(lines[-3:])
    except subprocess.TimeoutExpired:
        return "推文生成超时（5分钟），请检查电脑。"
    except Exception as ex:
        return f"推文生成失败: {ex}"


def publish_latest_draft():
    """发布最新草稿"""
    try:
        token = get_wx_token()
        # 获取草稿列表
        r = req.get(f"{WX_BASE}/draft/batchget?access_token={token}",
                    json={"offset": 0, "count": 1, "no_content": 1})
        drafts = r.json().get("item", [])
        if not drafts:
            return "没有找到草稿。"
        media_id = drafts[0]["media_id"]
        # 提交发布
        body = json.dumps({"media_id": media_id}, ensure_ascii=False).encode("utf-8")
        r = req.post(f"{WX_BASE}/freepublish/submit?access_token={token}",
                     data=body, headers={"Content-Type": "application/json; charset=utf-8"})
        resp = r.json()
        if resp.get("errcode") == 0:
            return "推文已提交发布审核!"
        else:
            return f"发布失败: {resp.get('errmsg', '')}。请手动去后台发布。"
    except Exception as ex:
        return f"发布失败: {ex}"


def check_today_draft():
    """检查今日推文状态"""
    import datetime
    try:
        token = get_wx_token()
        r = req.get(f"{WX_BASE}/draft/batchget?access_token={token}",
                    json={"offset": 0, "count": 3, "no_content": 1})
        drafts = r.json().get("item", [])
        today = datetime.date.today().strftime("%m月%d日")
        for d in drafts:
            title = d.get("content", {}).get("news_item", [{}])[0].get("title", "")
            update = d.get("update_time", "")
            if today in title:
                return f"今日推文已存在: 「{title}」\n更新时间: {datetime.datetime.fromtimestamp(int(update)).strftime('%H:%M')}"
        return f"今日（{today}）还没有生成推文。\n回复「推文」立即生成。"
    except Exception as ex:
        return f"查询失败: {ex}"


def handle_cmd(text):
    """本地快速命令，立即返回"""
    t = text.strip()
    if t in ["关机", "关"]:
        os.system("shutdown /s /t 60")
        return "收到，60秒后关机。回复「取消关机」取消。"

    if t in ["取消关机", "不关机"]:
        os.system("shutdown /a")
        return "已取消。"

    if t in ["状态"]:
        return "在线。可对话、可控制电脑。\n每日14:00自动生成推文。"

    if t in ["测试", "test"]:
        return "pong! 通信正常。"

    if t in ["帮助", "help"]:
        return "命令:\n推文 - 立即生成今日推文\n发布 - 发布草稿\n关机/取消关机/状态/测试"

    if t in ["推文", "生成推文", "做推文", "写推文"]:
        return run_daily_workflow()

    if t in ["发布", "发"]:
        return publish_latest_draft()

    if t in ["今日推文", "今天推文", "推文状态"]:
        return check_today_draft()

    return None  # 不是命令，交给 Claude


def main():
    log("=" * 30)
    log("飞书Bot 启动")
    log(f"工作目录: {WORK_DIR}")

    token = get_token()
    log(f"Token OK, Chat: {CHAT_ID[-16:]}")

    msgs = get_msgs(token)
    seen_ids = {m["message_id"] for m in msgs}  # 用集合记录已处理消息
    log(f"就绪，已有 {len(seen_ids)} 条历史消息")

    send(token, "Bot 已上线。随时跟我说，我能控制电脑。")

    token_ts = time.time()

    while True:
        try:
            # 刷新token
            if time.time() - token_ts > 1800:
                token = get_token()
                token_ts = time.time()

            # 心跳已关闭，不再发消息打扰用户

            msgs = get_msgs(token)
            new_msgs = [m for m in msgs
                        if m["message_id"] not in seen_ids
                        and m.get("sender", {}).get("sender_type") != "app"]

            for m in new_msgs:
                seen_ids.add(m["message_id"])
            # 限制集合大小，防止无限增长
            if len(seen_ids) > 200:
                seen_ids = set(list(seen_ids)[-100:])

            for m in reversed(new_msgs):
                try:
                    text = json.loads(m["body"]["content"]).get("text", "")
                except Exception:
                    text = ""
                if not text:
                    continue

                log(f"[飞书] {text}")

                # 1. 优先本地命令
                reply = handle_cmd(text)

                # 2. 不是命令 → 交给 Claude
                if reply is None:
                    send(token, "(思考中...)")
                    claude_reply = call_claude(text)
                    if claude_reply is None:
                        reply = "Claude 未响应，请重试。"
                    else:
                        reply = claude_reply

                if reply:
                    ok = send(token, reply)
                    if ok:
                        log(f"[回复] {reply[:80]}...")
                    else:
                        log(f"[发送失败]")

        except KeyboardInterrupt:
            log("用户停止")
            send(token, "Bot 已离线。")
            break
        except Exception as ex:
            log(f"异常: {ex}")
            time.sleep(5)

        time.sleep(1)


if __name__ == "__main__":
    main()
