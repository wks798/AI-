"""
tools/scenic.py — 旅游景点搜索工具

使用高德地图 POI 搜索（types=风景名胜|旅游景点），返回:
- 景点名称、地址、评分
- 门票价格（来自 biz_ext.ticket_price）
- 开放时间（来自 biz_ext.open_time）
- 建议游览时长（根据景点类型推算）

配置 (.env):
  AMAP_API_KEY=<高德 Web 服务 Key>
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from langchain_core.tools import Tool


_AMAP_BASE = "https://restapi.amap.com/v3"

# 高德 POI 类型：风景名胜 + 旅游景点
_SCENIC_TYPES = "110000|110100|110101|110102|110103|110104|110200|110201|110202|110203|110204|110205|110206|110207|110300|110301|110302|110303|110304|110305|110306"


# ── 工具入口 ──────────────────────────────────────────────

def build_scenic_tool() -> Tool:
    return Tool(
        name="scenic_search",
        func=_run_scenic,
        description=(
            "搜索旅游目的地的景点信息，包括门票价格、开放时间、评分、建议游览时长。\n"
            "用于制定旅游行程规划时调��。\n"
            "输入格式: '<城市或地区>' 或 '<城市> <景点关键词>'\n"
            "示例:\n"
            "  '杭州'            —— 杭州所有热门景点\n"
            "  '西安 古城'       —— 西安古城相关景点\n"
            "  '三亚 海滩'       —— 三亚海滩景点\n"
            "  '成都 大熊猫'     —— 成都大熊猫基地\n"
            "  '北京'            —— 北京所有主要景点"
        ),
    )


# ── 实现 ──────────────────────────────────────────────────

def _run_scenic(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入城市或景点名称，例如：杭州"

    api_key = _get_api_key()
    if not api_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY"

    parts = query.split(maxsplit=1)
    city = parts[0]
    keywords = parts[1] if len(parts) > 1 else "景点"

    # 先用关键词搜索
    params = {
        "keywords": keywords,
        "types": _SCENIC_TYPES,
        "city": city,
        "citylimit": "true",
        "offset": "15",
        "page": "1",
        "extensions": "all",
        "key": api_key,
        "output": "JSON",
    }
    url = f"{_AMAP_BASE}/place/text?" + urllib.parse.urlencode(params)
    try:
        data = _http_get(url)
    except Exception as e:
        return f"景点搜索失败: {e}"

    if data.get("status") != "1":
        return f"搜索失败: {data.get('info', '未知错误')}"

    pois = data.get("pois", [])

    # 若结果太少，放宽 types 再搜一次
    if len(pois) < 3:
        params2 = dict(params)
        params2.pop("types", None)
        params2["keywords"] = city + "景点" if keywords == "景点" else keywords
        url2 = f"{_AMAP_BASE}/place/text?" + urllib.parse.urlencode(params2)
        try:
            data2 = _http_get(url2)
            if data2.get("status") == "1":
                pois = data2.get("pois", pois)
        except Exception:
            pass

    if not pois:
        return f"未找到 {city} 的景点信息"

    # 按评分排序（高到低）
    def _score(p: dict) -> float:
        try:
            return float((p.get("biz_ext") or {}).get("rating") or 0)
        except (ValueError, TypeError):
            return 0.0
    pois = sorted(pois, key=_score, reverse=True)

    lines = [f"景点信息 —— {city}" + (f"（{keywords}）" if keywords != "景点" else ""), ""]

    for i, poi in enumerate(pois[:10], 1):
        name = poi.get("name", "?")
        address = poi.get("address") or poi.get("pname", "") + poi.get("cityname", "") + poi.get("adname", "")
        biz = poi.get("biz_ext", {}) or {}
        rating = biz.get("rating", "")
        open_time = biz.get("open_time", "")
        ticket = biz.get("ticket_price") or biz.get("cost", "")
        ptype = poi.get("type", "").split(";")[0] if poi.get("type") else ""

        duration = _suggest_duration(ptype, name)

        line = f"  {i}. {name}"
        if rating:
            line += f"  ⭐{rating}"
        lines.append(line)

        detail = []
        if ticket:
            detail.append(f"门票: ¥{ticket}")
        else:
            detail.append("门票: 待查")
        if open_time:
            detail.append(f"开放: {open_time}")
        if duration:
            detail.append(f"建议游览: {duration}")
        if address:
            detail.append(f"地址: {address}")
        if detail:
            lines.append("     " + "  |  ".join(detail))

    lines.append(f"\n共返回 {len(pois[:10])} 个景点，已按评分排序")
    return "\n".join(lines)


def _suggest_duration(ptype: str, name: str) -> str:
    """根据景点类型和名称推算建议游览时长。"""
    name_lower = name
    if any(k in name_lower for k in ("故宫", "颐和园", "圆明园", "天坛")):
        return "3~4小时"
    if any(k in name_lower for k in ("西湖", "太湖", "洱海", "鼓浪屿")):
        return "半天~1天"
    if any(k in name_lower for k in ("黄山", "泰山", "华山", "峨眉山", "张家界")):
        return "1~2天"
    if any(k in name_lower for k in ("博物馆", "纪念馆", "展览")):
        return "2~3小时"
    if any(k in name_lower for k in ("动物园", "海洋馆", "水族")):
        return "3~4小时"
    if any(k in name_lower for k in ("古镇", "古街", "步行街")):
        return "2~4小时"
    if any(k in name_lower for k in ("公园", "广场", "湿地")):
        return "1~2小时"
    if "110300" in ptype or "山" in name_lower:
        return "半天~1天"
    if "110100" in ptype:
        return "2~3小时"
    return "1~3小时"


def _get_api_key() -> str:
    from config import settings
    key = getattr(settings, "AMAP_API_KEY", "")
    return "" if key in ("", "your_amap_api_key_here") else key


def _http_get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GuabiAgent/1.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))
