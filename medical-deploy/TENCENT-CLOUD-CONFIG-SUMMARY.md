# 腾讯云医疗项目配置总览

> 服务器：`43.152.72.67`  
> 配置中心：`/etc/medical/`  
> 项目目录：`/home/ubuntu/medical/`

## 1. 配置中心文件

```text
/etc/medical/
├── README.md
├── medical.env
├── docker-compose.override.yml
├── apixu.top.nginx.conf
├── 30-medical-logs.conf
└── rotate-medical-log
```

| 文件 | 用途 | 权限 |
| --- | --- | --- |
| `README.md` | 腾讯云部署、路径和运维说明 | `640 root:adm` |
| `medical.env` | API运行环境变量和模型配置，可能包含密钥 | `640 root:adm` |
| `docker-compose.override.yml` | 腾讯云专用端口绑定与Docker日志驱动 | `640 root:adm` |
| `apixu.top.nginx.conf` | 宝塔Nginx域名、HTTPS和反向代理 | `640 root:adm` |
| `30-medical-logs.conf` | 指向rsyslog系统配置的链接 | 链接到 `/etc/rsyslog.d/30-medical-logs.conf` |
| `rotate-medical-log` | 指向500MB轮转脚本的链接 | 链接到 `/usr/local/sbin/rotate-medical-log` |

`ubuntu` 用户属于 `adm` 组，可以读取这些配置；`medical.env` 含敏感信息，不得提交Git或发送到聊天中。

## 2. 系统入口与符号链接

系统组件仍要求从固定路径加载配置，因此这些位置保留符号链接，但真实文件统一在 `/etc/medical/`：

```text
/home/ubuntu/medical/medical-deploy/.env
  -> /etc/medical/medical.env

/home/ubuntu/medical/medical-deploy/docker-compose.override.yml
  -> /etc/medical/docker-compose.override.yml

/www/server/panel/vhost/nginx/apixu.top.conf
  -> /etc/medical/apixu.top.nginx.conf

/etc/medical/30-medical-logs.conf
  -> /etc/rsyslog.d/30-medical-logs.conf

/etc/medical/rotate-medical-log
  -> /usr/local/sbin/rotate-medical-log
```

其中 `.env`、Compose覆盖配置和Nginx配置的真实文件位于中央目录。rsyslog受Ubuntu AppArmor限制，只允许从 `/etc/rsyslog.d/` 读取配置；轮转脚本也保留在标准系统执行目录。中央目录为这两个文件提供反向链接，方便从同一入口查看，同时不降低系统安全策略。

不要删除这些符号链接，否则 Docker Compose、宝塔Nginx或统一查看入口将无法正常工作。

## 3. 未放进配置中心的内容

以下内容不是配置文件，继续保留在标准位置：

| 内容 | 位置 | 原因 |
| --- | --- | --- |
| 项目源码与Dockerfile | `/home/ubuntu/medical/` | 属于应用源码和构建上下文 |
| 主Compose文件 | `/home/ubuntu/medical/medical-deploy/docker-compose.yml` | 相对构建路径依赖项目目录 |
| HTTPS证书 | `/etc/letsencrypt/live/apixu.top/` | 由Certbot管理，不能随意移动 |
| 运行日志 | `/var/log/medical/` | 日志持续增长，不应与配置混放 |
| SQLite数据 | `/var/lib/docker/volumes/medical-demo_*` | 由Docker数据卷管理 |
| 宝塔自身配置 | `/www/server/` | 由宝塔管理，不属于本项目配置 |

## 4. 服务访问结构

```text
apixu.top:443
  -> 宝塔Nginx
  -> 127.0.0.1:18081
  -> medical-demo-web-1
     ├── /patient/     患者端
     ├── /doctor/      医生端
     ├── /patient-api/ 患者API
     └── /doctor-api/  医生API
```

访问地址：

- 患者端：`https://apixu.top/patient/`
- 医生端：`https://apixu.top/doctor/`
- 患者API健康检查：`https://apixu.top/patient-api/health`
- 医生API健康检查：`https://apixu.top/doctor-api/health`

## 5. 常用运维命令

查看服务状态：

```bash
cd /home/ubuntu/medical/medical-deploy
sudo docker compose ps
```

查看日志：

```bash
ls -lh /var/log/medical/
tail -f /var/log/medical/patient-api.log
tail -f /var/log/medical/doctor-api.log
tail -f /var/log/medical/web.log
tail -f /var/log/medical/gateway-access.log
tail -f /var/log/medical/gateway-error.log
```

检查配置：

```bash
cd /home/ubuntu/medical/medical-deploy
sudo docker compose config --quiet
sudo /www/server/nginx/sbin/nginx -t
sudo rsyslogd -N1
sudo bash -n /etc/medical/rotate-medical-log
```

重载日志和Nginx：

```bash
sudo systemctl restart rsyslog
sudo /www/server/nginx/sbin/nginx -s reload
```

## 6. 日志规则

项目日志统一位于：

```text
/var/log/medical/
├── patient-api.log
├── doctor-api.log
├── web.log
├── gateway-access.log
└── gateway-error.log
```

每个活动日志达到 `500000000` 字节（500MB）时轮转为 `.1` 文件，只保留一个历史文件。

## 7. 备份与回滚

集中迁移前的原配置备份位于：

```text
/home/ubuntu/medical/medical-deploy/backups/centralize-20261214-1803/
```

备份中包含 `.env`，属于敏感文件。不要下载到公共目录或发送给他人。

如需回滚，应先恢复备份中的五个原文件，再依次执行：

```bash
sudo rsyslogd -N1
sudo /www/server/nginx/sbin/nginx -t
cd /home/ubuntu/medical/medical-deploy
sudo docker compose config --quiet
sudo systemctl restart rsyslog
sudo /www/server/nginx/sbin/nginx -s reload
```

## 8. 修改配置的正确方式

以后从 `/etc/medical/` 统一查看配置。修改 `.env`、Compose和Nginx时编辑中央目录中的真实文件；修改日志分流和轮转脚本时，分别编辑 `/etc/rsyslog.d/30-medical-logs.conf` 与 `/usr/local/sbin/rotate-medical-log`，中央目录中的链接会立即显示最新内容。修改后必须运行对应检查命令；检查失败时不要重启服务。

