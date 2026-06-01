"""
飞书 Bot → Claude Code 服务
飞书消息通过事件订阅实时推送到本服务 → 转发给 Claude → 自动回复

启动步骤:
  1. pip install flask requests pycryptodome
  2. 安装 ngrok (ngrok.com/download)，解压到当前目录
  3. python feishu_server.py
  4. 另开终端: ngrok http 5000
  5. 把 ngrok 显示的 https 地址填到飞书应用后台 → 事件订阅 → 请求网址
     例如: https://xxxx.ngrok-free.app/feishu
  6. 订阅事件: im.message.receive_v1
  7. 在飞书里给 Bot 发消息测试
"""

import json
import hashlib
import base64
import subprocess
import threading
import sys
import time
from flask import Flask, request, jsonify
import requests as req

# ============ 配置 ============
FEISHU_APP_ID = "cli_aa86211c3bf89bdd"
FEISHU_APP_SECRET = "To2F9Z6qS9DNWITqPEIXq57zd3G52Peh"
# 飞书「事件订阅」页面的 Encrypt Key，明文模式下留空即可
FEISHU_ENCRYPT_KEY = ""
# =============================

app = Flask(__name__)
BASE = "https://open.feishu.cn/open-apis"

_token_cache = {"token": None, "expire": 0}


def get_token():
    now = time.time()
    if _token_cache["token"] and now < _token_cache["expire"]:
        return _token_cache["token"]
    r = req.post(
        f"{BASE}/auth/v3/tenant_access_token/internal",
        json={"app_id": FEISHU_APP_ID, "app_secret": FEISHU_APP_SECRET},
    )
    data = r.json()
    if data.get("code") != 0:
        print(f"[错误] Token 获取失败: {data}")
        return None
    _token_cache["token"] = data["tenant_access_token"]
    _token_cache["expire"] = now + data.get("expire", 3600) - 300
    return _token_cache["token"]


def decrypt_event(encrypt_key, encrypt_text):
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad

    key = hashlib.sha256(encrypt_key.encode()).digest()
    raw = base64.b64decode(encrypt_text)
    iv, ciphertext = raw[:16], raw[16:]
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return json.loads(unpad(cipher.decrypt(ciphertext), 16))


def call_claude(prompt):
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True, text=True, timeout=180,
            cwd=r"C:\Users\86151\Desktop\CC实验",
        )
        out = (result.stdout or result.stderr or "").strip()
        return out[:8000] if len(out) > 8000 else (out or "(无输出)")
    except subprocess.TimeoutExpired:
        return "(Claude 超时)"
    except FileNotFoundError:
        return "(找不到 claude 命令)"


def send_reply(message_id, text):
    token = get_token()
    req.post(
        f"{BASE}/im/v1/messages/{message_id}/reply",
        headers={"Authorization": f"Bearer {token}"},
        json={"content": json.dumps({"text": text}), "msg_type": "text"},
    )


@app.route("/feishu", methods=["POST"])
def feishu_callback():
    body = request.get_json(force=True)

    # 飞书 URL 验证
    if body.get("type") == "url_verification":
        return jsonify({"challenge": body.get("challenge", "")})

    # 解密
    if body.get("encrypt"):
        if not FEISHU_ENCRYPT_KEY:
            return jsonify({"code": 0})
        body = decrypt_event(FEISHU_ENCRYPT_KEY, body["encrypt"])

    event = body.get("event", {})
    if event.get("type") == "im.message.receive_v1":
        msg = event.get("message", {})
        msg_id = msg.get("message_id", "")
        try:
            content = json.loads(msg.get("content", "{}"))
            user_text = content.get("text", "")
        except json.JSONDecodeError:
            user_text = msg.get("content", "")

        print(f"\n[飞书] {user_text}")

        def handle():
            reply = call_claude(user_text)
            print(f"[回复] {reply[:150]}...")
            send_reply(msg_id, reply)

        threading.Thread(target=handle, daemon=True).start()

    return jsonify({"code": 0})


if __name__ == "__main__":
    print("[飞书Bot] 启动中...")
    if not get_token():
        print("[错误] Token 获取失败，请检查 App ID / Secret")
        sys.exit(1)
    print("[飞书Bot] Token OK")
    print("[飞书Bot] 请在飞书应用后台完成:")
    print("  1. 事件订阅 → 请求网址 = https://你的ngrok地址/feishu")
    print("  2. 订阅 im.message.receive_v1")
    print("  3. 发布应用")
    app.run(host="0.0.0.0", port=5000, debug=False)
