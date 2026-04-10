"""
tools/hotel.py — 酒店搜索工具

使用高德地图 POI 周边搜索，返回附近酒店的距离、星级、均价区间、评分、地址、电话。
均价区间来自高德 biz_ext.cost 字段（历史均价参考，非实时动态房价）。

配置 (.env):
  AMAP_API_KEY=<高德 Web 服务 Key>
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from langchain_core.tools import Tool


_AMAP_BASE = "https://restapi.amap.com/v3"
_HOTEL_TYPES = "住宿服务"


# ── 工具入口 ──────────────────────────────────────────────

def build_hotel_tools() -> list[Tool]:
    return [
        Tool(
            name="hotel_nearby",
            func=_run_hotel_nearby,
            description=(
                "搜索指定位置附近的酒店，返回距离、星级、均价区间、评分、地址、电话。\n"
                "均价区间为历史参考价，可用于横向比价和筛选档次。\n"
                "输入格式: '<位置> [半径(米)] [品牌或星级关键词]'\n"
                "  位置: 当前所在地或目标区域，如 西湖、三亚亚龙湾、北京国贸\n"
                "  半径: 搜索范围，单位米，不填默认 1000 米\n"
                "  关键词: 可指定品牌或类型，如 如家、希尔顿、青旅、民宿\n"
                "示例:\n"
                "  '西湖'                    —— 西湖附近1公里内所有酒店\n"
                "  '三亚亚龙湾 2000'         —— 亚龙湾2公里内酒店\n"
                "  '北京国贸 1000 如家'      —— 国贸附近1公里如家品牌酒店\n"
                "  '上海外滩 五星'           —— 外滩附近五星级酒店\n"
                "  '成都太古里 青旅'         —— 太古里附近青旅"
            ),
        ),
    ]


# ── 实现 ──────────────────────────────────────────────────

def _run_hotel_nearby(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入位置，例如：西湖"

    amap_key = _get_amap_key()
    if not amap_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY"

    parts = query.split()
    radius = 1000
    keywords = "酒店"

    # 尾部纯数字 → 半径
    if len(parts) >= 2 and parts[-1].isdigit():
        radius = int(parts[-1])
        parts = parts[:-1]
    elif len(parts) >= 2 and parts[1].isdigit():
        radius = int(parts[1])
        parts = [parts[0]] + parts[2:]

    # 剩余：第一段是位置，最后一段若像修饰词则作为关键词
    _modifier_hints = ("酒店", "宾馆", "如家", "希尔顿", "万豪", "华住", "汉庭",
                       "速8", "格林", "青旅", "民宿", "公寓", "五星", "四星", "三星", "经济")
    if len(parts) >= 2 and any(h in parts[-1] for h in _modifier_hints):
        keywords = parts[-1]
        location_name = " ".join(parts[:-1])
    else:
        location_name = " ".join(parts)

    # 地理编码
    center = _amap_geocode(location_name, amap_key)
    if not center:
        return f"无法解析位置: {location_name}，请尝试更具体的地名"

    params = {
        "location": center,
        "keywords": keywords,
        "types": _HOTEL_TYPES,
        "radius": radius,
        "sortrule": "distance",
        "offset": "10",
        "page": "1",
        "extensions": "all",
        "key": amap_key,
        "output": "JSON",
    }
    url = f"{_AMAP_BASE}/place/around?" + urllib.parse.urlencode(params)
    try:
        data = _http_get(url)
    except Exception as e:
        return f"酒店搜索失败: {e}"

    if data.get("status") != "1":
        return f"搜索失败: {data.get('info', '未知错误')}"

    pois = data.get("pois", [])
    if not pois:
        return f"{location_name} 附近 {radius}m 内未找到酒店"

    count = data.get("count", len(pois))
    lines = [
        f"附近酒店推荐 —— {location_name} {radius}m 范围（均价仅供参考）",
        f"共找到 {count} 家，距离由近到远:",
        "",
    ]

    for i, poi in enumerate(pois[:8], 1):
        name = poi.get("name", "?")
        distance = poi.get("distance", "?")
        address = poi.get("address") or ""
        tel = poi.get("tel", "")

        biz = poi.get("biz_ext", {}) or {}
        rating = biz.get("rating", "")
        cost = biz.get("cost", "")       # 均价，单位元/晚
        hotel_star = biz.get("hotel_star", "")
        open_time = biz.get("open_time", "")

        star_label = _star_label(hotel_star)
        price_label = _price_label(cost)

        # 第一行：序号、名称、距离
        line = f"  {i}. {name}  [{distance}m]"
        if star_label:
            line += f"  {star_label}"
        if rating:
            line += f"  评分 {rating}"
        lines.append(line)

        # 第二行：价格和地址
        detail_parts = []
        if price_label:
            detail_parts.append(f"均价 {price_label}")
        if address:
            detail_parts.append(f"地址: {address}")
        if tel:
            detail_parts.append(f"电话: {tel}")
        if open_time:
            detail_parts.append(f"前台: {open_time}")
        if detail_parts:
            lines.append("     " + "  |  ".join(detail_parts))

    lines.append("\n提示: 实时房价建议在携程/去哪儿/美团上查询预订")
    return "\n".join(lines)


def _star_label(star_code: str) -> str:
    _map = {
        "1": "一星",
        "2": "二星",
        "3": "三星",
        "4": "四星",
        "5": "五星",
        "10": "公寓",
        "15": "民宿",
        "20": "青旅",
    }
    return _map.get(str(star_code), "")


def _price_label(cost: str) -> str:
    """将均价数字格式化为可读价格区间。"""
    if not cost:
        return ""
    try:
        c = float(cost)
        if c <= 0:
            return ""
        # 给出±20%的区间感
        lo = int(c * 0.8 / 10) * 10
        hi = int(c * 1.2 / 10 + 1) * 10
        return f"¥{lo}~{hi}/晚"
    except ValueError:
        return f"¥{cost}/晚"


def _amap_geocode(place: str, api_key: str) -> str | None:
    """优先 POI 搜索获取坐标，再降级地理编码。"""
    params = {"keywords": place, "key": api_key, "output": "JSON", "offset": "1"}
    url = f"{_AMAP_BASE}/place/text?" + urllib.parse.urlencode(params)
    try:
        d = _http_get(url)
        pois = d.get("pois", [])
        if pois:
            loc = pois[0].get("location", "")
            if loc:
                return loc
    except Exception:
        pass
    params2 = {"address": place, "key": api_key, "output": "JSON"}
    url2 = f"{_AMAP_BASE}/geocode/geo?" + urllib.parse.urlencode(params2)
    try:
        d2 = _http_get(url2)
        if d2.get("status") == "1" and d2.get("geocodes"):
            return d2["geocodes"][0].get("location")
    except Exception:
        pass
    return None


def _get_amap_key() -> str:
    from config import settings
    key = getattr(settings, "AMAP_API_KEY", "")
    return "" if key in ("", "your_amap_api_key_here") else key


def _http_get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GuabiAgent/1.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))
