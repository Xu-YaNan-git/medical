"""On-demand Open-Meteo weather tool. Only city/coordinates leave the server."""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from app import llm

SHANGHAI = ZoneInfo("Asia/Shanghai")
SOURCE = "Open-Meteo（https://open-meteo.com/，CC BY 4.0）；城市数据：GeoNames"


def _get(endpoint: str, params: dict) -> dict:
    # Fixed HTTPS endpoints, bounded response and timeout; never forward dialogue.
    with urlopen(endpoint + "?" + urlencode(params), timeout=5) as response:
        data = json.loads(response.read(1_000_000))
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError("天气服务返回异常")
    return data


@lru_cache(maxsize=256)
def _locations(city: str, bucket: int) -> list[dict]:
    places = _get("https://geocoding-api.open-meteo.com/v1/search", {
        "name": city, "count": 5, "language": "zh", "countryCode": "CN",
    }).get("results", [])
    # A city search can also return a same-named village. Prefer administrative cities.
    cities = [p for p in places if p.get("feature_code") in ("PPLC", "PPLA", "PPLA2")]
    return cities or places


@lru_cache(maxsize=256)
def _forecast(latitude: float, longitude: float, day: str, bucket: int) -> dict:
    data = _get("https://api.open-meteo.com/v1/forecast", {
        "latitude": latitude, "longitude": longitude,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
        "timezone": "Asia/Shanghai", "start_date": day, "end_date": day,
    })
    daily = data["daily"]
    if daily["time"][0] != day:
        raise ValueError("天气日期不匹配")
    result = {key: values[0] for key, values in daily.items()}
    for key in ("weather_code", "temperature_2m_max", "temperature_2m_min",
                "precipitation_probability_max", "wind_speed_10m_max"):
        if not isinstance(result.get(key), (float, int)):
            raise ValueError("天气数据不完整")
    result["fetched_at"] = datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M %Z")
    return result


def _day(text: str, today: date) -> str | None:
    for word, offset in (("大后天", 3), ("后天", 2), ("明天", 1), ("今天", 0)):
        if word in text:
            return (today + timedelta(days=offset)).isoformat()
    match = re.search(r"(?:(\d{4})[年/-])?(\d{1,2})[月/-](\d{1,2})(?:日|号)?", text)
    if not match:
        return None
    year, month, day = match.groups()
    try:
        return date(int(year or today.year), int(month), int(day)).isoformat()
    except ValueError:
        return "invalid"


def _city(text: str, pending: bool) -> str | None:
    # Common explicit city phrasing; more complex locations use structured LLM extraction.
    match = re.search(r"(?:我在|我住在|城市是|在|去)([\u4e00-\u9fff]{2,8}?)(?:市|就医|看病|去医院|的天气|天气|[，。！？\s]|$)", text)
    if match:
        return match.group(1)
    match = re.search(r"([\u4e00-\u9fff]{2,6})市", text)
    if match:
        return match.group(1)
    if pending and re.fullmatch(r"[\u4e00-\u9fff]{2,6}", text):
        if text not in ("不知道", "不清楚", "取消", "不用了", "谢谢", "好的"):
            return text
    return None


def consult_weather(session: dict, content: str, today: date | None = None) -> str | None:
    """Return a weather reply, or None to continue the medical consultation.

    Pending slots live inside session facts so city-only follow-ups survive persistence.
    Weather turns do not consume the medical questionnaire's turn budget.
    """
    today = today or datetime.now(SHANGHAI).date()
    facts = session.setdefault("facts", {})
    pending = facts.get("weather_pending") or {}
    if content in ("取消", "不用了", "不查了"):
        facts.pop("weather_pending", None)
        return "已取消天气查询，请继续描述需要咨询的问题。" if pending else None
    intent = bool(re.search(r"天气|下雨|降雨|气温|出行|适合.*(?:医院|就医)|方便.*(?:医院|就医)|(?:医院|就医).*方便", content))
    day = _day(content, today)
    intent = intent or bool(day and re.search(r"医院|就医|看病", content) and re.search(r"能|可以|合适|适宜", content))
    city = _city(content, bool(pending))
    if not intent and not (pending and (city or day)):
        return None
    # Use the existing model for flexible phrasing; provide no history to extraction.
    if not city and llm.is_configured():
        try:
            facts["weather_llm_called"] = True
            slots = llm.chat_json(
                "只提取用户明确说出的就医城市，禁止推测。返回JSON {\"city\":null} 或 {\"city\":\"杭州\"}。仅提取中国城市名，不含地址。",
                content,
            )
            candidate = slots.get("city")
            if isinstance(candidate, str) and re.fullmatch(r"[\u4e00-\u9fff]{2,10}", candidate) and candidate in content:
                city = candidate.removesuffix("市")
        except Exception:
            pass
    day = day or pending.get("date")
    city = city or pending.get("city") or facts.get("weather_city")
    if not city:
        for message in reversed(session.get("messages") or []):
            if message.get("role") == "user":
                city = _city(str(message.get("content") or ""), False)
                if city:
                    break
    facts["weather_pending"] = {"date": day, "city": city}
    if day == "invalid":
        return "这个日期无效，请提供具体年月日，例如2026-12-18。"
    if not day:
        return "你计划哪天去医院？请提供日期，例如12/18或明天。"
    target = date.fromisoformat(day)
    if not 0 <= (target - today).days <= 15:
        facts.pop("weather_pending", None)
        return f"你询问的是{day}。天气工具仅查询今天至未来15天的预报，暂时无法提供该日期的出行天气。"
    if not city:
        return f"你计划{day}去医院，请问准备在哪个城市就医？"
    try:
        places = _locations(city, int(time.time() // 86400))
        exact = [p for p in places if str(p.get("name", "")).removesuffix("市") == city.removesuffix("市")]
        places = exact or places
        if len(places) != 1:
            facts["weather_pending"]["city"] = None
            facts.pop("weather_city", None)
            return f"未能唯一确认“{city}”的位置，请提供更明确的城市名称（例如杭州市）。"
        place = places[0]
        weather = _forecast(float(place["latitude"]), float(place["longitude"]), day, int(time.time() // 1800))
        facts["weather_city"] = city
        facts.pop("weather_pending", None)
        code = int(weather["weather_code"])
        description = ("晴" if code == 0 else "多云或阴" if code <= 3 else "雾" if code <= 48
                       else "雨或冻雨" if code <= 67 else "雪" if code <= 77
                       else "阵雨或阵雪" if code <= 86 else "雷暴")
        probability = weather["precipitation_probability_max"]
        wind = weather["wind_speed_10m_max"]
        advice = "建议携带雨具、注意防滑并预留路程时间。" if probability >= 40 or code >= 51 else "可结合路况安排出行，出发前再确认预报。"
        if wind >= 40:
            advice += "预报风力较大，注意交通安全。"
        return (f"{place['name']}（{place.get('admin1', '')}）{day}预报：{description}，"
                f"{weather['temperature_2m_min']}～{weather['temperature_2m_max']}℃，"
                f"最高降水概率{probability}%，最大风速{wind} km/h。\n{advice}\n"
                "天气仅供出行参考，不能据此决定是否延迟必要就医；医院是否开诊需要另外确认。\n"
                f"来源：{SOURCE}\n查询时间：{weather['fetched_at']}；预报可能变化。")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return "天气服务暂时不可用，未能获取真实预报。请稍后重试；你也可以继续问诊。"
