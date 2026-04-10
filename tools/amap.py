"""
tools/amap.py — 高德地图工具

提供三个工具:
1. amap_location  — 地点搜索（POI 关键字搜索 + 地理编码）
2. amap_traffic   — 道路实时路况查询
3. amap_transit   — 公共交通出行方案（高铁/地铁/公交，含换乘）

API 文档: https://lbs.amap.com/api/webservice/guide/api/search
需要在 .env 中配置: AMAP_API_KEY=<你的高德 Web 服务 Key>
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from langchain_core.tools import Tool


BASE_URL = "https://restapi.amap.com/v3"


# ── 工具入口 ──────────────────────────────────────────────

def build_amap_tools() -> list[Tool]:
    """返回高德地图工具列表（位置搜索 + 路况查询 + 公交换乘）。"""
    return [
        Tool(
            name="amap_location",
            func=_run_location,
            description=(
                "高德地图地点搜索，查询 POI（兴趣点）的详细信息，包括地址、坐标、电话、营业时间等。\n"
                "也可用于地理编码：将中文地址转换为经纬度坐标。\n"
                "输入格式: '<关键词>' 或 '<关键词> <城市>'\n"
                "示例:\n"
                "  '北京南站'              —— 搜索北京南站\n"
                "  '咖啡 上海'             —— 上海附近的咖啡店\n"
                "  '中关村科技园 北京'     —— 北京中关村科技园坐标和地址\n"
                "  '上海市浦东新区世纪大道'—— 地���转坐标"
            ),
        ),
        Tool(
            name="amap_traffic",
            func=_run_traffic,
            description=(
                "查询高德地图实时路况，了解道路拥堵状况。\n"
                "输入格式: '<道路名称> <城市>' 或 '<道路名称>'\n"
                "示例:\n"
                "  '长安街 北京'    —— 北京长安街实时路况\n"
                "  '南京路 上海'    —— 上海南京路路况\n"
                "  '深南大道 深圳'  —— 深圳深南大道路况\n"
                "拥堵级别: 1=畅通  2=缓行  3=拥堵  4=严重拥堵"
            ),
        ),
        Tool(
            name="amap_transit",
            func=_run_transit,
            description=(
                "查询两地之间的公共交通出行方案，包括高铁、城际、地铁、公交等换乘组合。\n"
                "输入格式: '<出发地> 到 <目的地>' 或 '<出发地> 到 <目的地> <策略>'\n"
                "策略可选: 最快捷(默认) | 最经济 | 最少换乘 | 最少步行\n"
                "示例:\n"
                "  '余干县 到 南昌'           —— 查询余干到南昌的出行方案\n"
                "  '北京 到 上海 最快捷'      —— 北京到上海最快方案（含高铁）\n"
                "  '深圳北站 到 广州南站'     —— 深圳到广州方案\n"
                "注意: 返回所有公共交通方案，含高铁班次信息，不支持按时间过滤。"
            ),
        ),
        Tool(
            name="amap_nearby",
            func=_run_nearby,
            description=(
                "搜索用户当前位置附近的 POI（餐馆、网咖、超市、药店等），按距离由近到远排列。\n"
                "输入格式: '<关键词> <当前位置> [半径(米)]'\n"
                "  关键词: 想找的地点类型，如 网咖、网吧、餐馆、火锅、超市、咖啡\n"
                "  当前位置: 用户所在的地址或地标，如 中关村、南京路、某小区名\n"
                "  半径: 搜索范围，单位米，不填默认 500 米\n"
                "示例:\n"
                "  '网咖 中关村'              —— 中关村附近500米内的网咖\n"
                "  '餐馆 北京大学 500'        —— 北大附近500米餐馆\n"
                "  '火锅 上海人民广场 1000'   —— 人民广场1公里内火锅\n"
                "  '超市 望京SOHO'            —— 望京SOHO附近超市"
            ),
        ),
    ]


# ── location 工具 ─────────────────────────────────────────

def _run_location(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入地点名称或地址"

    api_key = _get_api_key()
    if not api_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY=<你的 Key>"

    parts = query.rsplit(maxsplit=1)
    # 简单判断：末尾是否像城市名（<=4个汉字且不含路/街/区/号/楼等地址词）
    address_hints = ("路", "街", "道", "号", "楼", "区", "市", "省", "县", "镇", "村", "园")
    if len(parts) == 2 and len(parts[1]) <= 4 and not any(h in parts[1] for h in address_hints):
        keywords, city = parts[0], parts[1]
    else:
        keywords, city = query, ""

    # 先尝试 POI 搜索
    result = _poi_search(keywords, city, api_key)
    if result:
        return result

    # POI 无结果则尝试地理编码
    return _geocode(query, api_key)


def _poi_search(keywords: str, city: str, api_key: str) -> str:
    params = {
        "keywords": keywords,
        "key": api_key,
        "output": "JSON",
        "offset": "5",       # 最多返回5条
        "extensions": "all", # 返回详细信息
    }
    if city:
        params["city"] = city
        params["citylimit"] = "true"

    url = f"{BASE_URL}/place/text?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception as e:
        return f"地点搜索失败: {e}"

    if data.get("status") != "1":
        return ""

    pois = data.get("pois", [])
    if not pois:
        return ""

    lines = [f"地点搜索结果: {keywords}" + (f"（{city}）" if city else "")]
    for i, poi in enumerate(pois[:5], 1):
        name = poi.get("name", "?")
        address = poi.get("address") or poi.get("pname", "") + poi.get("cityname", "") + poi.get("adname", "")
        ptype = poi.get("type", "").split(";")[0] if poi.get("type") else ""
        location = poi.get("location", "")
        tel = poi.get("tel", "")
        distance = poi.get("distance", "")

        line = f"  {i}. {name}"
        if ptype:
            line += f"（{ptype}）"
        if address:
            line += f"\n     地址: {address}"
        if location:
            line += f"\n     坐标: {location}"
        if tel:
            line += f"\n     电话: {tel}"
        if distance:
            line += f"\n     距离: {distance}m"
        lines.append(line)

    return "\n".join(lines)


def _geocode(address: str, api_key: str) -> str:
    params = {
        "address": address,
        "key": api_key,
        "output": "JSON",
    }
    url = f"{BASE_URL}/geocode/geo?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception as e:
        return f"地理编码失败: {e}"

    if data.get("status") != "1" or not data.get("geocodes"):
        return f"未找到地点: {address}"

    geo = data["geocodes"][0]
    lines = [
        f"地理编码结果: {address}",
        f"  格式化地址: {geo.get('formatted_address', '?')}",
        f"  坐标 (lng,lat): {geo.get('location', '?')}",
        f"  省份: {geo.get('province', '?')}",
        f"  城市: {geo.get('city', '?')}",
        f"  区县: {geo.get('district', '?')}",
        f"  精度: {geo.get('level', '?')}",
    ]
    return "\n".join(lines)


# ── traffic 工具 ──────────────────────────────────────────

def _run_traffic(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入道路名称，例如：长安街 北京"

    api_key = _get_api_key()
    if not api_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY=<你的 Key>"

    parts = query.rsplit(maxsplit=1)
    if len(parts) == 2 and len(parts[1]) <= 4:
        road_name, city = parts[0], parts[1]
    else:
        road_name, city = query, ""

    params = {
        "name": road_name,
        "key": api_key,
        "output": "JSON",
        "extensions": "all",
    }
    if city:
        params["city"] = city

    url = f"{BASE_URL}/traffic/status/road?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception as e:
        return f"路况查询失败: {e}"

    if data.get("status") != "1":
        info = data.get("info", "未知错误")
        return f"路况查询失败: {info}（错误码: {data.get('infocode', '?')}）"

    trafficinfo = data.get("trafficinfo", {})
    roads = trafficinfo.get("roads", [])

    if not roads:
        return f"未找到道路路况数据: {road_name}"

    _status_map = {
        "1": "畅通",
        "2": "缓行",
        "3": "拥堵",
        "4": "严重拥堵",
        "0": "未知",
    }
    _emoji_map = {
        "1": "🟢",
        "2": "🟡",
        "3": "🟠",
        "4": "🔴",
        "0": "⚪",
    }

    description = trafficinfo.get("description", "")
    lines = [f"实时路况: {road_name}" + (f"（{city}）" if city else "")]
    if description:
        lines.append(f"  总体描述: {description}")

    for road in roads[:5]:
        name = road.get("name", "?")
        status = str(road.get("status", "0"))
        speed = road.get("speed", "")
        direction = road.get("direction", "")
        length = road.get("length", "")

        status_text = _status_map.get(status, "未知")
        emoji = _emoji_map.get(status, "⚪")

        line = f"\n  {emoji} {name}"
        if direction:
            line += f"（{direction}）"
        line += f"  [{status_text}]"
        if speed:
            line += f"  速度: {speed} km/h"
        if length:
            line += f"  路段长: {int(float(length))/1000:.1f} km"
        lines.append(line)

        # 展示拥堵细节
        polylines = road.get("polylines", [])
        for poly in polylines[:3]:
            poly_status = str(poly.get("status", "0"))
            poly_speed = poly.get("speed", "")
            poly_emoji = _emoji_map.get(poly_status, "⚪")
            poly_status_text = _status_map.get(poly_status, "未知")
            detail = f"    └ {poly_emoji} {poly_status_text}"
            if poly_speed:
                detail += f" {poly_speed} km/h"
            lines.append(detail)

    return "\n".join(lines)


# ── nearby 工具 ──────────────────────────────────────────

def _run_nearby(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入查询内容，例如：网咖 中关村"

    api_key = _get_api_key()
    if not api_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY=<你的 Key>"

    # 解析 "<关键词> <位置> [半径]"
    parts = query.split()
    radius = 500  # 默认500米
    # 末尾如果是纯数字，视为半径
    if parts and parts[-1].isdigit():
        radius = int(parts[-1])
        parts = parts[:-1]

    if len(parts) < 2:
        return "请同时提供关键词和位置，例如：网咖 中关村"

    keywords = parts[0]
    location_name = " ".join(parts[1:])

    # 地理编码获取中心点坐标
    center = _geocode_coord_local(location_name, api_key)
    if not center:
        return f"无法解析位置坐标: {location_name}，请尝试更具体的地址"

    # 周边搜索
    params = {
        "location": center,
        "keywords": keywords,
        "radius": radius,
        "sortrule": "distance",
        "offset": "10",
        "page": "1",
        "extensions": "base",
        "key": api_key,
        "output": "JSON",
    }
    url = f"{BASE_URL}/place/around?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception as e:
        return f"周边搜索失败: {e}"

    if data.get("status") != "1":
        return f"搜索失败: {data.get('info', '未知错误')}"

    pois = data.get("pois", [])
    if not pois:
        return f"{location_name} 附近 {radius}m 内未找到「{keywords}」"

    count = data.get("count", len(pois))
    lines = [
        f"「{keywords}」推荐 —— {location_name} 附近 {radius}m",
        f"共找到 {count} 处，距离由近到远:",
        "",
    ]
    for i, poi in enumerate(pois[:8], 1):
        name = poi.get("name", "?")
        address = poi.get("address") or ""
        distance = poi.get("distance", "?")
        tel = poi.get("tel", "")
        ptype = poi.get("type", "").split(";")[0] if poi.get("type") else ""

        line = f"  {i}. {name}  [{distance}m]"
        if ptype:
            line += f"  ({ptype})"
        if address:
            line += f"\n     地址: {address}"
        if tel:
            line += f"  电话: {tel}"
        lines.append(line)

    return "\n".join(lines)


def _geocode_coord_local(place: str, api_key: str) -> str | None:
    """地名 → 'lng,lat'，先试 POI 搜索（更精准），再试地理编码。"""
    # 先用 POI 搜索取第一条结果的坐标
    params = {
        "keywords": place,
        "key": api_key,
        "output": "JSON",
        "offset": "1",
    }
    url = f"{BASE_URL}/place/text?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
        if data.get("status") == "1":
            pois = data.get("pois", [])
            if pois:
                loc = pois[0].get("location", "")
                if loc:
                    return loc
    except Exception:
        pass
    # 降级用地理编码
    params2 = {"address": place, "key": api_key, "output": "JSON"}
    url2 = f"{BASE_URL}/geocode/geo?" + urllib.parse.urlencode(params2)
    try:
        data2 = _request(url2)
        if data2.get("status") == "1" and data2.get("geocodes"):
            return data2["geocodes"][0].get("location")
    except Exception:
        pass
    return None


# ── transit 工具 ──────────────────────────────────────────

def _run_transit(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入出行查询，例如：余干县 到 南昌"

    api_key = _get_api_key()
    if not api_key:
        return "未配置高德 API Key，请在 .env 中设置 AMAP_API_KEY=<你的 Key>"

    # 解析 "A 到 B [策略]"
    strategy_map = {"最快捷": "0", "最经济": "1", "最少换乘": "2", "最少步行": "3"}
    strategy = "0"
    for k, v in strategy_map.items():
        if k in query:
            strategy = v
            query = query.replace(k, "").strip()

    sep = None
    for s in ("到", "->", "→", "-"):
        if s in query:
            sep = s
            break
    if sep is None:
        return '请用"A 到 B"格式输入，例如：余干县 到 南昌'

    parts = query.split(sep, 1)
    origin_name = parts[0].strip()
    dest_name = parts[1].strip()

    if not origin_name or not dest_name:
        return "出发地或目的地不能为空"

    # 地理编码
    origin_loc = _geocode_coord(origin_name, api_key)
    if not origin_loc:
        return f"无法解析出发地坐标: {origin_name}"
    dest_loc = _geocode_coord(dest_name, api_key)
    if not dest_loc:
        return f"无法解析目的地坐标: {dest_name}"

    # 公交换乘查询
    params = {
        "origin": origin_loc,
        "destination": dest_loc,
        "city": origin_name,
        "cityd": dest_name,
        "strategy": strategy,
        "key": api_key,
        "output": "JSON",
        "nightflag": "0",
    }
    url = f"{BASE_URL}/direction/transit/integrated?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception as e:
        return f"公交换乘查询失败: {e}"

    if data.get("status") != "1":
        return f"查询失败: {data.get('info', '未知错误')}（错误码: {data.get('infocode', '?')}）"

    route = data.get("route", {})
    transits = route.get("transits", [])
    if not transits:
        return f"未找到从 {origin_name} 到 {dest_name} 的公共交通方案"

    distance = route.get("distance", "")
    lines = [f"出行方案: {origin_name} → {dest_name}"]
    if distance:
        lines.append(f"直线距离: {int(distance)/1000:.1f} km")
    lines.append(f"共找到 {len(transits)} 条方案，显示前 3 条:\n")

    for i, transit in enumerate(transits[:3], 1):
        cost = transit.get("cost", "?")
        duration = transit.get("duration", "?")
        walking_distance = transit.get("walking_distance", "0")
        nightflag = transit.get("nightflag", "0")

        duration_min = int(duration) // 60 if str(duration).isdigit() else "?"
        lines.append(f"方案 {i}  耗时约 {duration_min} 分钟  票价约 {cost} 元  步行 {walking_distance}m"
                     + ("  [夜班]" if nightflag == "1" else ""))

        segments = transit.get("segments", [])
        for seg in segments:
            # 步行
            walking = seg.get("walking")
            if walking:
                walk_dist = walking.get("distance", "?")
                walk_dur = walking.get("duration", "?")
                if str(walk_dist) != "0":
                    dur_min = int(walk_dur) // 60 if str(walk_dur).isdigit() else "?"
                    lines.append(f"  步行 {walk_dist}m（约 {dur_min} 分钟）")

            # 公交/地铁/高铁
            bus = seg.get("bus")
            if bus:
                for busline in bus.get("buslines", []):
                    name = busline.get("name", "?")
                    btype = busline.get("type", "")
                    dep_stop = busline.get("departure_stop", {}).get("name", "?")
                    arr_stop = busline.get("arrival_stop", {}).get("name", "?")
                    via_num = busline.get("via_num", "0")
                    duration_b = busline.get("duration", "?")
                    dep_time = busline.get("starttime", "")
                    arr_time = busline.get("endtime", "")
                    dur_min_b = int(duration_b) // 60 if str(duration_b).isdigit() else "?"

                    type_label = _transit_type_label(btype, name)
                    line_str = f"  {type_label} {name}  {dep_stop} → {arr_stop}（经过 {via_num} 站，约 {dur_min_b} 分钟）"
                    if dep_time or arr_time:
                        line_str += f"  首末班: {dep_time}~{arr_time}"
                    lines.append(line_str)

            # 出租/打车段（少见，忽略）

        lines.append("")  # 方案间空行

    return "\n".join(lines)


def _geocode_coord(place: str, api_key: str) -> str | None:
    """将地名解析为 'lng,lat' 字符串，失败返回 None。"""
    params = {"address": place, "key": api_key, "output": "JSON"}
    url = f"{BASE_URL}/geocode/geo?" + urllib.parse.urlencode(params)
    try:
        data = _request(url)
    except Exception:
        return None
    if data.get("status") == "1" and data.get("geocodes"):
        return data["geocodes"][0].get("location")
    return None


def _transit_type_label(btype: str, name: str) -> str:
    """根据线路类型和名称返回可读标签。"""
    name_lower = name.lower()
    if any(k in name for k in ("高铁", "G字", "动车", "D字", "城际", "C字")):
        return "[高铁/动车]"
    if "地铁" in name or "号线" in name or "Metro" in name_lower:
        return "[地铁]"
    if "快轨" in name or "城轨" in name:
        return "[城轨]"
    if btype in ("1",):
        return "[地铁]"
    if btype in ("2",):
        return "[公交]"
    return "[公交]"

def _get_api_key() -> str:
    from config import settings
    key = getattr(settings, "AMAP_API_KEY", "")
    return "" if key in ("", "your_amap_api_key_here") else key


def _request(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GuabiAgent/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))
