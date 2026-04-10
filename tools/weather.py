"""
tools/weather.py — 天气查询工具

优先级:
1. 和风天气 API（.env 配置 QWEATHER_API_KEY，国内最准）
2. wttr.in（无需 API Key，开箱即用，备用）

支持查询:
- 当前天气：北京 / 上海 / London
- 未来天气：北京 未来3天
- 生活指数：北京 穿衣/紫外线/洗车
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from langchain_core.tools import Tool


# ── 工具入口 ──────────────────────────────────────────────

def build_weather_tool() -> Tool:
    return Tool(
        name="weather_query",
        func=_run_weather,
        description=(
            "查询城市天气信息，包括当前温度、天气状况、湿度、风速，以及未来几天预报。\n"
            "输入格式: '<城市名>' 或 '<城市名> <查询类型>'\n"
            "示例:\n"
            "  '北京'           —— 北京当前天气\n"
            "  '上海 未来3天'   —— 上海未来3天预报\n"
            "  'London'         —— 支持英文城市名\n"
            "  '深圳 生活指数'  —— 穿衣/紫外线等生活建议"
        ),
    )


def _run_weather(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入城市名称，例如：北京"

    # 解析城市和查询类型
    parts = query.split(maxsplit=1)
    city = parts[0].strip()
    query_type = parts[1].strip() if len(parts) > 1 else "当前"

    # 优先使用和风天气
    from config import settings
    if getattr(settings, "QWEATHER_API_KEY", "") and settings.QWEATHER_API_KEY not in (
        "", "your_qweather_api_key_here"
    ):
        return _qweather(city, query_type, settings.QWEATHER_API_KEY)

    # 无 Key 则用 wttr.in
    return _wttr(city, query_type)


# ── 方案1：wttr.in（无需 Key）────────────────────────────

def _wttr(city: str, query_type: str) -> str:
    """使用 wttr.in JSON API 查询天气。"""
    encoded = urllib.parse.quote(city)
    url = f"https://wttr.in/{encoded}?format=j1&lang=zh"

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (WeatherBot/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return f"天气查询失败（wttr.in）: {e}\n请检查网络连接或城市名是否正确。"

    try:
        current = data["current_condition"][0]
        weather_code = int(current.get("weatherCode", 0))
        temp_c = current.get("temp_C", "?")
        feels_like = current.get("FeelsLikeC", "?")
        humidity = current.get("humidity", "?")
        wind_speed = current.get("windspeedKmph", "?")
        wind_dir = current.get("winddir16Point", "?")
        visibility = current.get("visibility", "?")
        pressure = current.get("pressure", "?")

        # 天气描述（取中文，无则取英文）
        desc_list = current.get("lang_zh", current.get("weatherDesc", [{}]))
        description = desc_list[0].get("value", "") if desc_list else ""

        # 天气 emoji
        emoji = _weather_emoji(weather_code)

        lines = [
            f"{emoji} {city} 当前天气",
            f"天气状况: {description}",
            f"温度: {temp_c}°C（体感 {feels_like}°C）",
            f"湿度: {humidity}%",
            f"风向风速: {wind_dir} {wind_speed} km/h",
            f"能见度: {visibility} km",
            f"气压: {pressure} hPa",
        ]

        # 未来预报
        if "未来" in query_type or "预报" in query_type or "天" in query_type:
            days = 3
            for c in query_type:
                if c.isdigit():
                    days = min(int(c), 3)
                    break
            forecasts = data.get("weather", [])[:days]
            if forecasts:
                lines.append("\n── 未来天气预报 ──")
                for day in forecasts:
                    date = day.get("date", "")
                    max_t = day.get("maxtempC", "?")
                    min_t = day.get("mintempC", "?")
                    day_desc = ""
                    hourly = day.get("hourly", [])
                    if hourly:
                        mid = hourly[len(hourly) // 2]
                        day_desc_list = mid.get("lang_zh", mid.get("weatherDesc", [{}]))
                        day_desc = day_desc_list[0].get("value", "") if day_desc_list else ""
                    lines.append(f"  {date}: {day_desc}，{min_t}°C ~ {max_t}°C")

        # 生活指数（wttr.in 无专项接口，给出建议）
        if "生活" in query_type or "指数" in query_type:
            temp = int(temp_c) if str(temp_c).lstrip("-").isdigit() else 20
            hum = int(humidity) if str(humidity).isdigit() else 60
            lines.append("\n── 生活建议 ──")
            lines.append(_life_advice(temp, hum, weather_code))

        return "\n".join(lines)

    except (KeyError, IndexError, TypeError) as e:
        return f"天气数据解析失败: {e}"


# ── 方案2：和风天气 API（需 API Key）─────────────────────

def _qweather(city: str, query_type: str, api_key: str) -> str:
    """使用和风天气 API 查询（Key 从 https://dev.qweather.com 免费申请）。"""

    # Step1: 城市 LocationID 查询
    location_id = _qweather_location(city, api_key)
    if not location_id:
        return f"未找到城市: {city}，请检查城市名称。"

    try:
        if "未来" in query_type or "预报" in query_type or "天" in query_type:
            days = 3
            for c in query_type:
                if c.isdigit():
                    days = min(int(c), 7)
                    break
            return _qweather_forecast(location_id, city, days, api_key)
        elif "生活" in query_type or "指数" in query_type:
            return _qweather_indices(location_id, city, api_key)
        else:
            return _qweather_now(location_id, city, api_key)
    except Exception as e:
        return f"和风天气查询失败: {e}"


def _qweather_request(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GuabiAgent/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _qweather_location(city: str, api_key: str) -> str | None:
    encoded = urllib.parse.quote(city)
    url = f"https://geoapi.qweather.com/v2/city/lookup?location={encoded}&key={api_key}&lang=zh"
    data = _qweather_request(url)
    if data.get("code") == "200" and data.get("location"):
        loc = data["location"][0]
        return loc["id"]
    return None


def _qweather_now(location_id: str, city: str, api_key: str) -> str:
    url = f"https://devapi.qweather.com/v7/weather/now?location={location_id}&key={api_key}&lang=zh&unit=m"
    data = _qweather_request(url)
    if data.get("code") != "200":
        return f"查询失败，错误码: {data.get('code')}"

    now = data["now"]
    emoji = _weather_emoji_text(now.get("text", ""))
    lines = [
        f"{emoji} {city} 当前天气",
        f"天气状况: {now.get('text', '?')}",
        f"温度: {now.get('temp', '?')}°C（体感 {now.get('feelsLike', '?')}°C）",
        f"湿度: {now.get('humidity', '?')}%",
        f"风向风速: {now.get('windDir', '?')} {now.get('windSpeed', '?')} km/h（{now.get('windScale', '?')}级）",
        f"能见度: {now.get('vis', '?')} km",
        f"气压: {now.get('pressure', '?')} hPa",
        f"降水量: {now.get('precip', '0')} mm",
        f"数据更新: {now.get('obsTime', '?')}",
    ]
    return "\n".join(lines)


def _qweather_forecast(location_id: str, city: str, days: int, api_key: str) -> str:
    day_map = {1: "1d", 2: "3d", 3: "3d", 4: "7d", 5: "7d", 6: "7d", 7: "7d"}
    endpoint = day_map.get(days, "3d")
    url = f"https://devapi.qweather.com/v7/weather/{endpoint}?location={location_id}&key={api_key}&lang=zh&unit=m"
    data = _qweather_request(url)
    if data.get("code") != "200":
        return f"查询失败，错误码: {data.get('code')}"

    lines = [f"📅 {city} 未来{days}天天气预报"]
    for day in data.get("daily", [])[:days]:
        emoji = _weather_emoji_text(day.get("textDay", ""))
        lines.append(
            f"  {day.get('fxDate','')}: {emoji}{day.get('textDay','?')}，"
            f"{day.get('tempMin','?')}°C ~ {day.get('tempMax','?')}°C，"
            f"湿度 {day.get('humidity','?')}%，"
            f"{day.get('windDirDay','?')} {day.get('windScaleDay','?')}级"
        )
    return "\n".join(lines)


def _qweather_indices(location_id: str, city: str, api_key: str) -> str:
    # 类型1=运动,2=洗车,3=穿衣,5=紫外线,9=感冒
    url = f"https://devapi.qweather.com/v7/indices/1d?location={location_id}&key={api_key}&lang=zh&type=1,2,3,5,9"
    data = _qweather_request(url)
    if data.get("code") != "200":
        return f"查询失败，错误码: {data.get('code')}"

    lines = [f"🌡 {city} 今日生活指数"]
    for item in data.get("daily", []):
        lines.append(f"  {item.get('name','?')}（{item.get('category','?')}）: {item.get('text','?')}")
    return "\n".join(lines)


# ── 工具函数 ──────────────────────────────────────────────

def _weather_emoji(code: int) -> str:
    """根据 wttr.in weather code 返回 emoji。"""
    if code in (113,):
        return "☀️"
    elif code in (116, 119):
        return "⛅"
    elif code in (122, 143, 248, 260):
        return "🌫️"
    elif code in (176, 263, 266, 281, 284, 293, 296, 299, 302, 305, 308):
        return "🌧️"
    elif code in (179, 182, 185, 227, 230, 317, 320, 323, 326, 329, 332, 335, 338, 350, 353, 356, 359, 362, 365, 368, 371, 374, 377):
        return "❄️"
    elif code in (200, 386, 389, 392, 395):
        return "⛈️"
    return "🌤️"


def _weather_emoji_text(text: str) -> str:
    """根据天气文字描述返回 emoji。"""
    if any(k in text for k in ("晴", "clear", "sunny")):
        return "☀️ "
    elif any(k in text for k in ("云", "阴", "cloudy", "overcast")):
        return "☁️ "
    elif any(k in text for k in ("雨", "rain", "drizzle")):
        return "🌧️ "
    elif any(k in text for k in ("雪", "snow")):
        return "❄️ "
    elif any(k in text for k in ("雷", "thunder", "storm")):
        return "⛈️ "
    elif any(k in text for k in ("雾", "霾", "fog", "haze", "mist")):
        return "🌫️ "
    return "🌤️ "


def _life_advice(temp: int, humidity: int, code: int) -> str:
    """基于温度/湿度/天气码生成简单生活建议。"""
    lines = []
    # 穿衣
    if temp >= 30:
        lines.append("穿衣: 炎热，建议穿短袖短裤，注意防晒")
    elif temp >= 20:
        lines.append("穿衣: 舒适，适合薄外套或长袖")
    elif temp >= 10:
        lines.append("穿衣: 凉爽，建议穿夹克或毛衣")
    elif temp >= 0:
        lines.append("穿衣: 较冷，建议穿厚外套")
    else:
        lines.append("穿衣: 寒冷，建议穿羽绒服并注意保暖")
    # 出行
    if code in range(180, 400):
        lines.append("出行: 有降水，建议携带雨具")
    elif code in (113, 116):
        lines.append("出行: 天气晴好，适合外出活动")
    # 紫外线
    if temp >= 25 and code == 113:
        lines.append("紫外线: 较强，外出请做好防晒")
    # 湿度
    if humidity >= 80:
        lines.append("湿度: 较高，注意防潮")
    elif humidity <= 30:
        lines.append("湿度: 干燥，注意补水保湿")
    return "\n".join(f"  · {l}" for l in lines)
