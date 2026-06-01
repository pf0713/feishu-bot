"""
飞书 ↔ Claude Code 桥接脚本
手机飞书发消息给 Bot → 本地脚本轮询 → 转发给 Claude Code → 回复飞书

使用方法:
  1. 在 open.feishu.cn 创建自建应用，获取 App ID 和 App Secret
  2. 给应用添加「机器人」能力
  3. 在飞书里和你的 Bot 私聊（需要先发布并审批）
  4. 填好下面的 FEISHU_APP_ID 和 FEISHU_APP_SECRET
  5. python feishu_bridge.py

简单方案：直接用飞书自定义机器人的 Webhook 收消息不行（webhook 只能发不能收），
但可以试试下面这个「群聊 + 应用」方案。
"""

import requests
import subprocess
import time
import json
import sys

# ============ 填你的凭据 ============
FEISHU_APP_ID = "cli_aa86211c3bf89bdd"
FEISHU_APP_SECRET = "你的App_Secret填这里"
# ===================================

BASE = "https://open.feishu.cn/open-apis"


def get_token():
    """获取 tenant_access_token"""
    r = requests.post(
        f"{BASE}/auth/v3/tenant_access_token/internal",
        json={"app_id": FEISHU_APP_ID, "app_secret": FEISHU_APP_SECRET},
    )
    data = r.json()
    if data.get("code") != 0:
        print(f"[错误] 获取 token 失败: {data}")
        sys.exit(1)
    return data["tenant_access_token"]


def get_my_chat_id(token):
    """获取最近会话列表，找到和 Bot 自己的私聊"""
    r = requests.get(
        f"{BASE}/im/v1/chats",
        headers={"Authorization": f"Bearer {token}"},
        params={"page_size": 20},
    )
    data = r.json()
    if data.get("code") != 0:
        return None
    # 优先私聊、优先有最新消息的
    items = data.get("data", {}).get("items", [])
    for chat in items:
        chat_id = chat["chat_id"]
        name = chat.get("name", "私聊")
        print(f"[会话] {name}  [{chat_id}]")
    # 返回第一个（通常是最近活跃的）
    if items:
        return items[0]["chat_id"], items[0].get("name", "unknown")
    return None, None


def get_recent_messages(token, chat_id, page_token=None):
    """拉取某个会话的消息"""
    params = {
        "container_id_type": "chat",
        "container_id": chat_id,
        "page_size": 5,
        "sort_type": "ByCreateTimeAsc",
    }
    if page_token:
        params["page_token"] = page_token
    r = requests.get(
        f"{BASE}/im/v1/messages",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
    )
    return r.json()


def send_message(token, chat_id, text):
    """向指定会话发消息"""
    content = json.dumps({"text": text})
    r = requests.post(
        f"{BASE}/im/v1/messages",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "receive_id": chat_id,
            "msg_type": "text",
            "content": content,
        },
    )
    return r.json()


def call_claude(prompt):
    """调用本地 Claude Code，返回输出（截断避免太长）"""
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=r"C:\Users\86151\Desktop\CC实验",
        )
        output = result.stdout.strip() or result.stderr.strip()
        # 飞书单条消息限制，截断一下
        if len(output) > 8000:
            output = output[:8000] + "\n\n...(已截断)"
        return output or "(无输出)"
    except subprocess.TimeoutExpired:
        return "(Claude 超时未响应)"
    except FileNotFoundError:
        return "(找不到 claude 命令，请确认已安装 Claude Code)"


def main():
    print("[飞书桥接] 启动中...")
    token = get_token()
    print(f"[飞书桥接] Token 获取成功")

    # 获取会话
    result = get_my_chat_id(token)
    if not result or not result[0]:
        print("[错误] 没有找到会话。请先在飞书中给 Bot 发一条消息。")
        sys.exit(1)
    chat_id, chat_name = result
    print(f"[飞书桥接] 监听会话: {chat_name}")

    # 先取一次消息，获取最新的 message_id 作为基准
    msgs = get_recent_messages(token, chat_id)
    items = msgs.get("data", {}).get("items", [])
    last_msg_id = items[-1]["message_id"] if items else ""
    print(f"[飞书桥接] 已就绪，等待新消息... (Ctrl+C 退出)")

    while True:
        try:
            msgs = get_recent_messages(token, chat_id)
            items = msgs.get("data", {}).get("items", [])
            new_msgs = [m for m in items if m["message_id"] > (last_msg_id or "")]
            if new_msgs:
                last_msg_id = new_msgs[-1]["message_id"]
            for msg in new_msgs:
                sender = msg.get("sender", {}).get("id", "unknown")
                content = msg.get("body", {}).get("content", "")
                # 跳过自己发出的消息（机器人的回复）
                if sender == "bot":
                    continue
                # 解析文本内容
                try:
                    content_obj = json.loads(content)
                    user_text = content_obj.get("text", "")
                except json.JSONDecodeError:
                    user_text = content

                print(f"\n[飞书→Claude] {user_text}")
                reply = call_claude(user_text)
                print(f"[Claude→飞书] {reply[:200]}...")
                send_message(token, chat_id, reply)

        except KeyboardInterrupt:
            print("\n[飞书桥接] 已退出")
            break
        except Exception as e:
            print(f"[错误] {e}")
            time.sleep(5)
            continue

        time.sleep(3)


if __name__ == "__main__":
    main()
