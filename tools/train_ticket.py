"""
tools/train_ticket.py — 12306 实时余票查询工具

使用 12306 网页版同款接口，无需登录，无需 API Key。
支持查询:
- 指定日期两站间所有列车（G/D/C/K/T/Z 等）
- 各席位余票数量
- 出发/到达时间、历时、经停情况

接口来源: https://kyfw.12306.cn/otn/leftTicket/queryZ
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import date, timedelta
from functools import lru_cache
from langchain_core.tools import Tool


# 12306 接口基地址
_BASE = "https://kyfw.12306.cn/otn"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://kyfw.12306.cn/otn/leftTicket/init",
}

# 席位字段在结果数组中的位置（queryZ 接口）
_SEAT_COLS = {
    "商务座/特等座": 32,
    "一等座":        31,
    "二等座":        30,
    "高级软卧":      21,
    "软卧":          23,
    "动卧":          33,
    "硬卧":          28,
    "软座":          24,
    "硬座":          29,
    "无座":          26,
}


# ── 工具入口 ──────────────────────────────────────────────

def build_train_ticket_tool() -> Tool:
    return Tool(
        name="train_ticket_query",
        func=_run_query,
        description=(
            "实时查询 12306 火车/高铁余票，获取班次、时刻、历时、余票数量。\n"
            "输入格式: '<出发站> 到 <到达站> [日期] [车次类型]'\n"
            "  日期: YYYY-MM-DD 或 '今天'/'明天'/'后天'，不填默认今天\n"
            "  车次类型: G(高铁) D(动车) C(城际) K(快速) T(特快) Z(直达)，不填显示全部\n"
            "示例:\n"
            "  '余干 到 南昌'                      —— 今天余干到南昌所有班次\n"
            "  '北京南 到 上海虹桥 明天'            —— 明天北京到上海高铁\n"
            "  '广州南 到 深圳北 2025-06-01 G'      —— 指定日期仅看高铁\n"
            "  '成都东 到 重庆北 今天'              —— 今天成都到重庆"
        ),
    )


# ── 查询主逻辑 ────────────────────────────────────────────

def _run_query(query: str) -> str:
    query = query.strip()
    if not query:
        return "请输入查询内容，例如：北京南 到 上海虹桥 明天"

    # 解析出发地/目的地
    sep = None
    for s in ("到", "->", "→"):
        if s in query:
            sep = s
            break
    if sep is None:
        return '请用"A 到 B"格式，例如：北京南 到 上海虹桥'

    left, right = query.split(sep, 1)
    from_name = left.strip()

    # 从右侧部分依次提取：目的地、日期、车次类型过滤
    right = right.strip()
    train_filter = _extract_train_filter(right)
    right, train_filter = _strip_train_filter(right)
    query_date = _extract_date(right)
    to_name = _strip_date(right).strip()

    if not from_name or not to_name:
        return "出发地或目的地不能为空"

    # 加载站名→电报码映射
    try:
        station_map = _load_station_map()
    except Exception as e:
        return f"加载车站数据失败: {e}"

    from_code = _fuzzy_station(from_name, station_map)
    to_code = _fuzzy_station(to_name, station_map)
    if not from_code:
        return f'未找到车站: {from_name}，请尝试更完整的站名（如"北京南"而非"北京"）'
    if not to_code:
        return f"未找到车站: {to_name}"

    # 查询余票
    try:
        trains = _query_tickets(from_code, to_code, query_date)
    except Exception as e:
        return f"余票查询失败: {e}"

    if not trains:
        return f"{query_date} {from_name} → {to_name} 暂无可售班次（或该日期无直达列车）"

    # 过滤车次类型
    if train_filter:
        trains = [t for t in trains if t["train_no"][0].upper() in train_filter]
        if not trains:
            return f"过滤后无符合条件的 {'/'.join(train_filter)} 字头班次"

    return _format_result(trains, from_name, to_name, query_date)


# ── 解析参数 ──────────────────────────────────────────────

def _extract_train_filter(text: str) -> set[str]:
    """从文本中提取 G/D/C/K/T/Z 等车次类型过滤条件。"""
    found = set()
    for token in text.split():
        for ch in token.upper():
            if ch in "GDCKTZ":
                found.add(ch)
    return found


def _strip_train_filter(text: str) -> tuple[str, set[str]]:
    """移除文本末尾的车次类型词，返回 (剩余文本, 类型集合)。"""
    filters = set()
    words = text.split()
    remaining = []
    for w in words:
        up = w.upper()
        if re.fullmatch(r"[GDCKTZ]+", up):
            filters.update(up)
        else:
            remaining.append(w)
    return " ".join(remaining), filters


def _extract_date(text: str) -> str:
    """从文本中提取日期，默认今天。"""
    today = date.today()
    if "后天" in text:
        return (today + timedelta(days=2)).strftime("%Y-%m-%d")
    if "明天" in text or "明日" in text:
        return (today + timedelta(days=1)).strftime("%Y-%m-%d")
    if "今天" in text or "今日" in text:
        return today.strftime("%Y-%m-%d")
    m = re.search(r"(\d{4}-\d{1,2}-\d{1,2})", text)
    if m:
        return m.group(1)
    return today.strftime("%Y-%m-%d")


def _strip_date(text: str) -> str:
    """移除文本中的日期词和关键词，保留站名部分。"""
    text = re.sub(r"\d{4}-\d{1,2}-\d{1,2}", "", text)
    for kw in ("今天", "今日", "明天", "明日", "后天"):
        text = text.replace(kw, "")
    return text.strip()


# ── 12306 接口 ────────────────────────────────────────────

@lru_cache(maxsize=1)
def _load_station_map() -> dict[str, str]:
    """
    获取全国车站名→电报码映射表，结果缓存。
    格式: {'北京南': 'VNP', '上海虹桥': 'AOH', ...}
    """
    url = f"{_BASE}/resources/js/framework/station_name.js?v=1.9320"
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        content = resp.read().decode("utf-8")

    # 格式: @bjb|北京北|VAP|beijingbei|bjb|0@...
    station_map: dict[str, str] = {}
    for entry in content.split("@"):
        parts = entry.split("|")
        if len(parts) >= 3:
            name = parts[1].strip()
            code = parts[2].strip()
            if name and code:
                station_map[name] = code
    return station_map


def _fuzzy_station(name: str, station_map: dict[str, str]) -> str | None:
    """精确匹配 → 后缀模糊匹配（如"南昌"匹配"南昌西"）。"""
    if name in station_map:
        return station_map[name]
    # 精确包含
    candidates = [k for k in station_map if name in k]
    if len(candidates) == 1:
        return station_map[candidates[0]]
    # 优先选与名字最短（最接近）的
    if candidates:
        best = min(candidates, key=lambda k: len(k))
        return station_map[best]
    return None


def _query_tickets(from_code: str, to_code: str, train_date: str) -> list[dict]:
    """调用 12306 queryZ 接口，返回解析后的列车列表。"""
    params = urllib.parse.urlencode({
        "leftTicketDTO.train_date": train_date,
        "leftTicketDTO.from_station": from_code,
        "leftTicketDTO.to_station": to_code,
        "purpose_codes": "ADULT",
    })
    url = f"{_BASE}/leftTicket/queryZ?{params}"
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if not data.get("status"):
        raise RuntimeError(data.get("messages", "接口返回异常"))

    result_list = data.get("data", {}).get("result", [])
    map_data = data.get("data", {}).get("map", {})  # 电报码→站名
    trains = []
    for raw in result_list:
        t = _parse_train(raw, map_data)
        if t:
            trains.append(t)
    # 按出发时间排序
    trains.sort(key=lambda x: x["depart_time"])
    return trains


def _parse_train(raw: str, map_data: dict) -> dict | None:
    """解析一条列车记录（`|` 分隔的字符串）。"""
    cols = raw.split("|")
    if len(cols) < 34:
        return None

    train_no = cols[3].strip()          # 车次号
    from_code = cols[6].strip()         # 出发站电报码
    to_code = cols[7].strip()           # 到达站电报码
    depart_time = cols[8].strip()       # 出发时间 HH:MM
    arrive_time = cols[9].strip()       # 到达时间 HH:MM
    duration = cols[10].strip()         # 历时 HH:MM
    can_buy = cols[11].strip()          # 是否可购 Y/N
    from_name = map_data.get(from_code, from_code)
    to_name = map_data.get(to_code, to_code)

    seats: dict[str, str] = {}
    for seat_name, idx in _SEAT_COLS.items():
        if idx < len(cols):
            val = cols[idx].strip()
            if val and val not in ("", "--", "无"):
                seats[seat_name] = val if val != "0" else "无"

    return {
        "train_no": train_no,
        "from_name": from_name,
        "to_name": to_name,
        "depart_time": depart_time,
        "arrive_time": arrive_time,
        "duration": duration,
        "can_buy": can_buy == "Y",
        "seats": seats,
    }


# ── 格式化输出 ────────────────────────────────────────────

def _format_result(trains: list[dict], from_name: str, to_name: str, query_date: str) -> str:
    lines = [
        f"12306 余票查询: {from_name} → {to_name}  日期: {query_date}",
        f"共 {len(trains)} 个班次\n",
        f"{'车次':<8}{'出发':^6}{'到达':^6}{'历时':^8}{'状态':<6}余票",
        "─" * 64,
    ]
    for t in trains:
        status = "可购" if t["can_buy"] else "不可购"
        seat_str = "  ".join(
            f"{k}: {v}" for k, v in t["seats"].items() if v and v != "无"
        )
        if not seat_str:
            seat_str = "暂无余票"
        lines.append(
            f"{t['train_no']:<8}{t['depart_time']:^6}{t['arrive_time']:^6}"
            f"{t['duration']:^8}{status:<6}{seat_str}"
        )
    return "\n".join(lines)
