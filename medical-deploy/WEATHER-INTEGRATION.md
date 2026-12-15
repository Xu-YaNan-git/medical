# 问诊天气工具

患者端问诊共用 `app.weather.consult_weather`，普通JSON与SSE回复行为一致。

示例：

1. 用户：12/18是否方便到医院就医？
2. 助手：你计划2026-12-18去医院，请问准备在哪个城市就医？
3. 用户：杭州。
4. 助手：查询杭州当日天气，返回温度、降水概率、风速、出行参考及来源。

支持月/日、月-日、中文月日、完整年月日及今天/明天/后天；未写年份时采用上海时区当前年份并在回复中展示完整日期。过去日期、无效日期、超过今天至未来15天的日期不会查询。天气轮次不会消耗症状问诊轮次，包含症状的输入优先进入医疗问诊。天气结果不能说明医院是否开诊。

天气API：`https://api.open-meteo.com/v1/forecast`。
城市API：`https://geocoding-api.open-meteo.com/v1/search`，第一版限定中国城市。
无需密钥；天气缓存30分钟、城市缓存一天，均为进程内最多256项。每次HTTP请求超时5秒，无自动重试。失败时保留待查询信息，可重试，也可继续问诊。

外部天气接口只接收城市名或坐标及日期，不接收完整问诊记录。复杂城市表达可使用已有模型提取城市；无模型时支持“我在杭州”“杭州市”及待补城市时直接回复“杭州”等表达。不能唯一匹配的位置会要求用户重新提供城市。

来源说明：天气数据使用Open-Meteo，城市数据使用GeoNames；回复显示来源链接和实际查询时间（缓存结果显示缓存获取时间）。免费托管接口限非商业用途，日调用上限10000次，无可用性保证，商业上线前应更换合适授权方案。详见 https://open-meteo.com/en/pricing 和 https://open-meteo.com/en/docs 。

本地验证：

```powershell
$env:PYTHONPATH='medical-patient-api;medical-guardrails'
python medical-patient-api/tests/test_weather.py
python medical-patient-api/tests/test_consult_dynamic.py
```

部署：将患者API源码更新到腾讯云后，在原Compose工作目录构建患者API：

```bash
cd /home/ubuntu/medical/medical-deploy
sudo docker compose up -d --build patient-api
sudo docker compose ps
```

## 腾讯云发布记录（2026-12-15）

天气功能已发布至 `43.152.72.67` 的患者API。线上问诊代码早于本地版本，本次以线上代码为基础，只添加天气模块和普通/流式调用入口，未覆盖其他问诊逻辑。线上整文件与本地 `ai_service.py` 因此不完全一致。

代码备份：`/home/ubuntu/medical/medical-deploy/backups/weather-20261215/ai_service.py`。
旧镜像：`medical-demo/patient-api:before-weather-20261215`。
服务器说明：`/etc/medical/WEATHER.md`。

部署后在患者容器内验证了城市追问、杭州真实预报及流式输出。验证脚本为 `medical-deploy/verify_weather_live.py`；需在患者API容器中执行。脚本只使用临时内存会话，不创建患者业务记录。
