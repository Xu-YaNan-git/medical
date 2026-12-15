"""Weather tool tests; no external network or model calls."""
import os
import sys
import unittest
from datetime import date
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import weather, ai_service

TODAY = date(2026, 12, 15)
PLACE = {"name": "杭州", "admin1": "浙江省", "latitude": 30.2, "longitude": 120.1}
FORECAST = {"weather_code": 61, "temperature_2m_min": 4, "temperature_2m_max": 10,
            "precipitation_probability_max": 80, "wind_speed_10m_max": 12,
            "fetched_at": "2026-12-15 12:00 CST"}


class WeatherTests(unittest.TestCase):
    def setUp(self):
        self.session = {"facts": {}, "status": "active", "messages": [], "turns": 0}
        self.model = patch.object(weather.llm, "is_configured", return_value=False)
        self.model.start()
        self.addCleanup(self.model.stop)

    def test_city_followup_keeps_date(self):
        reply = weather.consult_weather(self.session, "12/18是否方便到医院就医", TODAY)
        self.assertIn("2026-12-18", reply)
        self.assertIn("城市", reply)
        with patch.object(weather, "_locations", return_value=[PLACE]), patch.object(weather, "_forecast", return_value=FORECAST) as forecast:
            reply = weather.consult_weather(self.session, "杭州", TODAY)
        self.assertIn("80%", reply)
        self.assertIn("Open-Meteo", reply)
        self.assertEqual(forecast.call_args.args[2], "2026-12-18")
        self.assertEqual(self.session["turns"], 0)
        self.assertNotIn("weather_pending", self.session["facts"])

    def test_invalid_and_out_of_range_no_network(self):
        for text in ("2/30天气", "2027-12-18天气", "12/01天气"):
            with patch.object(weather, "_locations") as locations:
                reply = weather.consult_weather(self.session, text, TODAY)
                locations.assert_not_called()
                self.assertTrue("无效" in reply or "无法" in reply)

    def test_relative_dates_and_year_boundary(self):
        self.assertEqual(weather._day("明天天气", date(2026, 12, 31)), "2027-01-01")
        self.assertEqual(weather._day("2027/1/2天气", TODAY), "2027-01-02")

    def test_normal_consult_does_not_query(self):
        with patch.object(weather, "_locations") as locations:
            self.assertIsNone(weather.consult_weather(self.session, "头痛两天了", TODAY))
            locations.assert_not_called()

    def test_failure_and_ambiguous_city(self):
        with patch.object(weather, "_locations", side_effect=OSError("timeout")):
            self.assertIn("暂时不可用", weather.consult_weather(self.session, "我在杭州明天天气", TODAY))
        with patch.object(weather, "_locations", return_value=[PLACE, PLACE]), patch.object(weather, "_forecast") as forecast:
            self.assertIn("未能唯一确认", weather.consult_weather(self.session, "杭州", TODAY))
            forecast.assert_not_called()

    def test_stream_uses_same_tool_reply(self):
        with patch.object(weather, "consult_weather", return_value="杭州天气预报"):
            events = list(ai_service.consult_turn_stream(self.session, "明天方便去医院吗"))
        self.assertEqual(events[-1]["source"], "weather")
        self.assertEqual(events[-1]["status"], "active")
        self.assertEqual("".join(e["text"] for e in events if e["type"] == "token"), "杭州天气预报")

    def test_emergency_does_not_call_weather(self):
        with patch.object(weather, "consult_weather") as tool, patch.object(ai_service.ai_mock, "consult_reply", return_value={"reply": "请立即急诊", "status": "active"}):
            ai_service.consult_turn(self.session, "胸口压榨样疼痛，喘不上气，明天能去医院吗")
            tool.assert_not_called()


if __name__ == "__main__":
    unittest.main()
