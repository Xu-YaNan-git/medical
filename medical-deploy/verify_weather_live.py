"""Run inside the deployed patient API container; uses synthetic sessions only."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app import ai_service

target = (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=3)).date()
session = {"facts": {}, "messages": [], "turns": 0, "status": "active"}
first = ai_service.consult_turn(session, f"{target.isoformat()}是否方便到医院就医")
assert "城市" in first["reply"], first["reply"]
second = ai_service.consult_turn(session, "杭州")
assert "Open-Meteo" in second["reply"], second["reply"]
assert target.isoformat() in second["reply"]
assert "降水概率" in second["reply"]
assert session["turns"] == 0
events = list(ai_service.consult_turn_stream(session, "明天天气怎么样"))
final = events[-1]
assert final["type"] == "final" and final["source"] == "weather", final
assert "Open-Meteo" in final["reply"], final["reply"]
assert "".join(e["text"] for e in events if e["type"] == "token") == final["reply"]
print("CITY_FOLLOWUP_OK; LIVE_FORECAST_OK; STREAM_OK")
print(second["reply"])
