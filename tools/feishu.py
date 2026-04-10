"""
tools/feishu.py — 飞书机器人工具

功能:
1. 发送消息到飞书群聊（支持文本、富文本、卡片）
2. 获取群组信息
3. 发送文件到飞书

使用前需在 .env 配置:
- FEISHU_APP_ID: 飞书应用 App ID
- FEISHU_APP_SECRET: 飞书应用 App Secret
- FEISHU_WEBHOOK_URL: 飞书群机器人 Webhook（可选，用于快速发送消息）
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any
from langchain_core.tools import Tool


# ── 工具入口 ──────────────────────────────────────────────

def build_feishu_tools() -> list[Tool]:
    """构建飞书工具集合"""
    return [
        Tool(
            name="feishu_send_message",
            func=_send_message,
            description=(
                "发送消息到飞书群聊或个人。\n"
                "输入格式: JSON 字符串，包含以下字段:\n"
                "  - content: 消息内容（必填）\n"
                "  - msg_type: 消息类型，可选 'text'(文本) / 'post'(富文本) / 'interactive'(卡片)，默认 'text'\n"
                "  - webhook_url: 飞书群机器人 Webhook URL（可选，不填则使用 .env 配置）\n"
                "示例:\n"
                '  \'{"content": "测试消息", "msg_type": "text"}\'\n'
                '  \'{"content": "任务完成", "msg_type": "text", "webhook_url": "https://..."}\''
            ),
        ),
        Tool(
            name="feishu_send_card",
            func=_send_card,
            description=(
                "发送交互式卡片消息到飞书。\n"
                "输入格式: JSON 字符串，包含以下字段:\n"
                "  - title: 卡片标题（必填）\n"
                "  - content: 卡片内容（必填）\n"
                "  - color: 卡片颜色，可选 'blue'/'green'/'red'/'orange'，默认 'blue'\n"
                "  - webhook_url: Webhook URL（可选）\n"
                "示例:\n"
                '  \'{"title": "任务提醒", "content": "您有新的待办事项", "color": "green"}\''
            ),
        ),
        Tool(
            name="feishu_get_access_token",
            func=_get_access_token,
            description=(
                "获取飞书应用的 access_token（用于调用飞书开放平台 API）。\n"
                "无需输入参数，自动从 .env 读取 FEISHU_APP_ID 和 FEISHU_APP_SECRET。\n"
                "返回: access_token 字符串"
            ),
        ),
    ]


# ── 核心功能 ──────────────────────────────────────────────

def _send_message(query: str) -> str:
    """发送消息到飞书"""
    try:
        params = json.loads(query)
    except json.JSONDecodeError:
        return "输入格式错误，请提供有效的 JSON 字符串"

    content = params.get("content", "").strip()
    if not content:
        return "消息内容不能为空"

    msg_type = params.get("msg_type", "text")
    webhook_url = params.get("webhook_url", "").strip()

    # 获取 Webhook URL
    if not webhook_url:
        from config import settings
        webhook_url = getattr(settings, "FEISHU_WEBHOOK_URL", "")
        if not webhook_url:
            return "未配置 FEISHU_WEBHOOK_URL，请在 .env 中添加或在参数中提供 webhook_url"

    # 构建消息体
    if msg_type == "text":
        payload = {
            "msg_type": "text",
            "content": {"text": content}
        }
    elif msg_type == "post":
        payload = {
            "msg_type": "post",
            "content": {
                "post": {
                    "zh_cn": {
                        "title": "消息",
                        "content": [[{"tag": "text", "text": content}]]
                    }
                }
            }
        }
    else:
        return f"不支持的消息类型: {msg_type}，请使用 'text' 或 'post'"

    # 发送请求
    try:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("code") == 0:
                return f"✅ 消息发送成功"
            else:
                return f"❌ 发送失败: {result.get('msg', '未知错误')}"
    except Exception as e:
        return f"❌ 发送失败: {e}"


def _send_card(query: str) -> str:
    """发送交互式卡片到飞书"""
    try:
        params = json.loads(query)
    except json.JSONDecodeError:
        return "输入格式错误，请提供有效的 JSON 字符串"

    title = params.get("title", "").strip()
    content = params.get("content", "").strip()
    if not title or not content:
        return "标题和内容不能为空"

    color = params.get("color", "blue")
    webhook_url = params.get("webhook_url", "").strip()

    # 获取 Webhook URL
    if not webhook_url:
        from config import settings
        webhook_url = getattr(settings, "FEISHU_WEBHOOK_URL", "")
        if not webhook_url:
            return "未配置 FEISHU_WEBHOOK_URL"

    # 构建卡片消息
    payload = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": color
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {"tag": "plain_text", "content": content}
                }
            ]
        }
    }

    # 发送请求
    try:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("code") == 0:
                return f"✅ 卡片消息发送成功"
            else:
                return f"❌ 发送失败: {result.get('msg', '未知错误')}"
    except Exception as e:
        return f"❌ 发送失败: {e}"


def _get_access_token(query: str = "") -> str:
    """获取飞书应用 access_token"""
    from config import settings

    app_id = getattr(settings, "FEISHU_APP_ID", "")
    app_secret = getattr(settings, "FEISHU_APP_SECRET", "")

    if not app_id or not app_secret:
        return "未配置 FEISHU_APP_ID 或 FEISHU_APP_SECRET，请在 .env 中添加"

    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    payload = {
        "app_id": app_id,
        "app_secret": app_secret
    }

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("code") == 0:
                token = result.get("tenant_access_token", "")
                return f"✅ Access Token: {token}"
            else:
                return f"❌ 获取失败: {result.get('msg', '未知错误')}"
    except Exception as e:
        return f"❌ 获取失败: {e}"
