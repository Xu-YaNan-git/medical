# 腾讯云部署位置与代理配置说明

> 文档更新时间：2026-12-12  
> 适用项目：Medical AI Platform  
> 说明：本文根据当前仓库中的 Docker Compose、Nginx 和部署脚本，以及本次项目的腾讯云部署记录整理。涉及服务器内部的实时状态，仍应在取得 SSH 权限后用本文命令复核。

## 1. 部署结论

项目部署在腾讯云服务器 `43.152.72.67`，采用以下结构：

```text
用户浏览器
    |
    | HTTPS：apixu.top
    v
腾讯云服务器上的宝塔 Nginx
    |
    | 反向代理：http://127.0.0.1:18081
    v
Docker 中的 web 容器（Nginx，容器端口 8080）
    |-- /patient/     患者端静态页面
    |-- /doctor/      医生端静态页面
    |-- /patient-api/ -> patient-api:8001
    `-- /doctor-api/  -> doctor-api:8000
```

公网访问入口：

| 用途 | 地址 |
| --- | --- |
| 患者端 | `https://apixu.top/patient/` |
| 医生端 | `https://apixu.top/doctor/` |
| 患者 API | `https://apixu.top/patient-api/` |
| 医生 API | `https://apixu.top/doctor-api/` |

采用同一个域名、不同路径区分患者端和医生端，可以共用一套 DNS、HTTPS 证书和宝塔站点配置。

## 2. 腾讯云服务器上的文件位置

### 2.1 项目源码

当前部署记录中的项目根目录为：

```text
/home/ubuntu/medical/
```

部署入口目录为：

```text
/home/ubuntu/medical/medical-deploy/
```

服务器上应保持以下相邻目录结构：

```text
/home/ubuntu/medical/
|-- medical-deploy/               Docker Compose、部署脚本、Web Nginx 配置
|-- medical-patient-api/          患者端 API 源码
|-- medical-assistant-api/        医生端 API 源码
|-- medical-patient-triage/       患者端前端静态文件
|-- medical-assistant-prototype/  医生端前端静态文件
`-- medical-guardrails/           AI 护栏包
```

`/home/ubuntu/medical` 不是腾讯云强制规定的目录，只是当前选择的项目目录。可以整体迁移到 `/opt/medical` 或其他位置，但必须保持上述子目录的相对关系不变。

必须保持相邻目录，是因为 `docker-compose.yml` 使用相对构建路径，例如：

```yaml
patient-api:
  build:
    context: ../medical-patient-api

doctor-api:
  build:
    context: ../medical-assistant-api
```

如果只上传 `medical-deploy`，Docker 将找不到 API、前端和护栏源码，无法完成镜像构建。

### 2.2 部署配置文件

主要部署文件位于：

```text
/home/ubuntu/medical/medical-deploy/
|-- docker-compose.yml
|-- deploy.sh
|-- .env
|-- .env.example
|-- patient-api/Dockerfile
|-- doctor-api/Dockerfile
`-- web/
    |-- Dockerfile
    |-- default.conf
    |-- api-proxy.inc
    |-- proxy-common.inc
    `-- config/
```

其中：

- `docker-compose.yml`：定义三个容器、端口、数据卷、环境变量和启动依赖。
- `deploy.sh`：负责生成 `.env`、构建镜像、启动容器并等待健康检查。
- `.env`：服务器运行环境配置，可能包含模型密钥，不能提交 Git 或发送到聊天中。
- `web/default.conf`：容器内部的路径路由和静态页面配置。
- `web/api-proxy.inc`：把两个 API 路径转发到相应 API 容器。

### 2.3 宝塔 Nginx 配置

部署记录中的宝塔站点配置文件为：

```text
/www/server/panel/vhost/nginx/apixu.top.conf
```

这是宝塔管理的宿主机 Nginx 配置目录。它不属于项目仓库，重新安装宝塔、迁移服务器或只复制项目源码时不会自动恢复，必须单独备份。

宝塔 Nginx 的核心作用是：

1. 接收公网 `80/443` 请求。
2. 加载 `apixu.top` 的 HTTPS 证书。
3. 将四个医疗项目路径转发到 `127.0.0.1:18081`。
4. 保留根路径上可能存在的其他站点，不让医疗项目覆盖整个域名。

核心代理配置如下：

```nginx
location ~ ^/(patient|doctor|patient-api|doctor-api)(/|$) {
    proxy_pass http://127.0.0.1:18081;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 300s;
}
```

如果 HTTP 站点需要强制跳转 HTTPS，应在通用跳转规则前增加：

```nginx
location ~ ^/(patient|doctor|patient-api|doctor-api)(/|$) {
    return 308 https://apixu.top$request_uri;
}
```

## 3. HTTPS 证书和 DNS

部署记录中的证书目录为：

```text
/etc/letsencrypt/live/apixu.top/
```

证书由宿主机 Nginx 使用，不复制进 Docker 镜像。这样续期证书时只需要重新加载宿主机 Nginx，不必重新构建应用容器。

DNS 记录应指向腾讯云服务器公网 IP：

| 主机记录 | 域名 | 目标 |
| --- | --- | --- |
| `@` | `apixu.top` | `43.152.72.67` |
| `www` | `www.apixu.top` | `43.152.72.67` |

DNS 只负责把域名解析到服务器；患者端和医生端的路径分流由 Nginx 完成，不需要为每个路径设置 DNS。

## 4. Docker 容器和数据位置

Compose 项目名为 `medical-demo`，包含三个服务：

| 服务 | 容器端口 | 作用 | 数据 |
| --- | ---: | --- | --- |
| `patient-api` | `8001` | 患者端 API | `patient-data:/data` |
| `doctor-api` | `8000` | 医生端 API | `doctor-data:/data` |
| `web` | `8080`、`8765`、`36967` | 静态页面和 API 同源代理 | 无业务数据库 |

医生 API 在 Docker 网络内使用服务名访问患者 API：

```text
http://patient-api:8001
```

这样容器 IP 即使变化也不需要修改配置，Docker 内置 DNS 会解析服务名。

两个 SQLite 数据库保存在 Docker 命名卷中，而不是源码目录中：

```text
medical-demo_patient-data
medical-demo_doctor-data
```

这么配置的原因是：

- 更新或重新上传源码时不会覆盖业务数据。
- `docker compose down` 后数据仍然保留。
- 只有执行 `docker compose down -v` 才会删除数据卷，因此该命令具有数据清除风险。

## 5. 端口和代理为什么这样配置

### 5.1 `127.0.0.1:18081`

Compose 将 Web 容器的 `8080` 发布到：

```text
127.0.0.1:18081
```

这里绑定 `127.0.0.1`，表示只有服务器本机可以访问。公网用户不能直接绕过 HTTPS 和宝塔 Nginx访问该端口。

这能达到以下目的：

- 公网只需要开放 `80/443`。
- HTTPS、域名、访问日志和代理规则统一由宝塔 Nginx 管理。
- Docker 容器不直接持有证书。
- 减少应用端口直接暴露公网的风险。

### 5.2 容器内 `8080`

Web 容器在 `8080` 上提供统一路径入口：

```text
/patient/     -> 患者端静态页面
/doctor/      -> 医生端静态页面
/patient-api/ -> patient-api:8001
/doctor-api/  -> doctor-api:8000
```

患者端和医生端前端都使用相对 API 地址，因此浏览器只访问 `apixu.top`，不会出现跨域问题，也不依赖服务器 IP。

### 5.3 旧端口

Compose 仍保留以下旧入口，主要用于兼容原有冒烟测试和排障：

```text
8765   患者端 UI
36967  医生端 UI
8001   患者 API
8000   医生 API
```

这些端口当前配置没有绑定 `127.0.0.1`，可能监听服务器所有网卡。生产环境建议在腾讯云安全组和服务器防火墙中禁止公网访问它们，只允许 `80/443`；或者后续将它们也改为只绑定回环地址。

## 6. 首次部署和更新命令

### 6.1 首次部署

```bash
cd /home/ubuntu/medical/medical-deploy
chmod +x deploy.sh
./deploy.sh up
```

首次运行时，脚本会自动执行相当于：

```bash
cp .env.example .env
docker compose up -d --build
```

如需真实模型，应在服务器上编辑 `.env`，配置对应的 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`。不要把密钥直接写进 Dockerfile、Nginx 配置或 Git 仓库。

### 6.2 查看运行状态

```bash
cd /home/ubuntu/medical/medical-deploy
./deploy.sh ps
docker compose ps
```

### 6.3 查看日志

服务器已将项目运行日志统一写入：

```text
/var/log/medical/
|-- patient-api.log
|-- doctor-api.log
|-- web.log
|-- gateway-access.log
`-- gateway-error.log
```

日志由 rsyslog 根据服务标签分流。每个活动日志达到 `500000000` 字节（500 MB）后，自动轮转为同名 `.1` 文件；再次轮转时替换旧的 `.1`，因此每个服务最多保留一个历史文件。配置位置：

```text
/etc/rsyslog.d/30-medical-logs.conf
/usr/local/sbin/rotate-medical-log
```

`ubuntu` 用户属于 `adm` 日志组，可直接读取：

```bash
tail -f /var/log/medical/patient-api.log
tail -f /var/log/medical/doctor-api.log
tail -f /var/log/medical/web.log
tail -f /var/log/medical/gateway-access.log
tail -f /var/log/medical/gateway-error.log
```

Docker Compose 的日志命令仍然可用：

```bash
./deploy.sh logs web
./deploy.sh logs patient-api
./deploy.sh logs doctor-api
docker compose logs -f
```

### 6.4 更新代码后重新部署

```bash
cd /home/ubuntu/medical/medical-deploy
./deploy.sh up
```

该命令会根据当前源码重新构建镜像并更新容器。更新前应先备份 `.env`、宝塔 Nginx 配置和 Docker 数据卷。

### 6.5 停止服务

```bash
./deploy.sh down
```

不要随意执行：

```bash
./deploy.sh down -v
```

`-v` 会删除两个 SQLite 数据卷，可能清空演示数据或业务数据。

## 7. 部署后检查

### 7.1 Docker 检查

```bash
cd /home/ubuntu/medical/medical-deploy
docker compose config --quiet
docker compose ps
```

三个服务应处于 `running` 或 `healthy` 状态。

### 7.2 宿主机本地检查

```bash
curl -I http://127.0.0.1:18081/patient/
curl -I http://127.0.0.1:18081/doctor/
curl http://127.0.0.1:18081/patient-api/health
curl http://127.0.0.1:18081/doctor-api/health
```

### 7.3 宝塔 Nginx 检查

```bash
/www/server/nginx/sbin/nginx -t
```

检查通过后，再在宝塔面板中重载 Nginx。

### 7.4 公网检查

```bash
curl -I https://apixu.top/patient/
curl -I https://apixu.top/doctor/
curl https://apixu.top/patient-api/health
curl https://apixu.top/doctor-api/health
```

## 8. 迁移服务器或更换公网 IP

更换服务器时，需要迁移的不只是项目源码，还包括：

1. `/home/ubuntu/medical/` 项目目录。
2. `medical-deploy/.env`，通过安全方式单独迁移。
3. 两个 Docker 数据卷的备份。
4. `/www/server/panel/vhost/nginx/apixu.top.conf`。
5. HTTPS 证书，或在新服务器重新签发。
6. 腾讯云安全组和服务器防火墙规则。
7. 将 DNS 的 `@`、`www` 记录修改为新公网 IP。

项目内部不应写死公网 IP。只要 DNS 指向新服务器，宝塔仍代理到新服务器本机的 `127.0.0.1:18081`，前端和容器内部地址通常无需修改。

## 9. 备份清单

建议每次重大更新前备份：

| 内容 | 位置/对象 | 是否包含敏感信息 |
| --- | --- | --- |
| 项目源码 | `/home/ubuntu/medical/` | 通常否 |
| 运行环境变量 | `medical-deploy/.env` | 是 |
| 患者数据 | `medical-demo_patient-data` | 可能是 |
| 医生数据 | `medical-demo_doctor-data` | 可能是 |
| 宝塔代理配置 | `/www/server/panel/vhost/nginx/apixu.top.conf` | 通常否 |
| HTTPS 证书 | `/etc/letsencrypt/live/apixu.top/` | 含私钥，必须安全保存 |

## 10. 已确认信息与待复核信息

已由当前仓库配置确认：

- Compose 包含 `patient-api`、`doctor-api`、`web` 三个服务。
- 单域名网关绑定 `127.0.0.1:18081`。
- Web 容器通过四个路径提供前端和 API。
- 两个 API 使用独立 Docker 数据卷。
- 部署脚本会构建、启动并执行健康检查。

来自本次项目部署记录、需要恢复 SSH 权限后再次核对：

- 当前腾讯云服务器内部项目确切路径是否仍为 `/home/ubuntu/medical/`。
- 宝塔配置文件是否仍为 `/www/server/panel/vhost/nginx/apixu.top.conf`。
- 当前运行中的容器镜像是否与本地未提交改动完全一致。
- HTTPS 证书续期任务是否正常。

推荐复核命令：

```bash
cd /home/ubuntu/medical/medical-deploy
docker compose ps
docker compose config
sudo grep -nE 'server_name|location|proxy_pass|ssl_certificate' \
  /www/server/panel/vhost/nginx/apixu.top.conf
sudo systemctl status certbot.timer
```

## 11. 仓库内配置来源

- `medical-deploy/docker-compose.yml`：容器、端口、数据卷和构建上下文。
- `medical-deploy/deploy.sh`：部署、健康检查、日志和停止命令。
- `medical-deploy/.env.example`：服务器运行参数模板。
- `medical-deploy/web/Dockerfile`：两个前端的 Web 镜像构建。
- `medical-deploy/web/default.conf`：患者端、医生端路径入口。
- `medical-deploy/web/api-proxy.inc`：患者 API、医生 API 代理。
- `medical-deploy/README.md`：单域名部署和运维说明。

