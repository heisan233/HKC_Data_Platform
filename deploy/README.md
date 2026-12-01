# 部署说明

本文描述当前 MySQL 版本的 Compose 组合。日常操作见根目录 `how_use.md`。

## 1. Compose 文件

| 文件 | 作用 |
| --- | --- |
| `compose.yaml` | MySQL + 平台基础服务，默认 `127.0.0.1:8000` |
| `compose.dev.yaml` | 只读挂载 `app/`、`migrations/`，启用热重载 |
| `compose.server.yaml` | 服务器发布 `0.0.0.0:18000`，限制 Docker 日志 |
| `deploy/compose.server-source.yaml` | 服务器只读挂载 `app/`、`migrations/`，不启用热重载 |
| `deploy/compose.lan.yaml` | 绑定指定可信局域网 IPv4，端口 8000 |
| `deploy/compose.local-mysql.yaml` | 本机并行验收，`127.0.0.1:18001` |
| `deploy/compose.training-agent.yaml` | 可选 VLA 宿主执行器 Unix socket，用于 X-VLA、π₀ 和 SmolVLA |
| `deploy/compose.lawam-agent.yaml` | 可选 LaWAM 宿主执行器 Unix socket，用于 WAM 训练 |

文件按从基础到覆盖的顺序叠加。同一部署后续的 `up`、`exec`、`logs` 和 `down`
应保持同一项目名、环境文件和 Compose 组合。

## 2. 部署前准备

```bash
cp .env.example .env
chmod 600 .env
```

至少配置：

```dotenv
HKC_STORAGE_PATH=/path/to/hkc-storage
HKC_MYSQL_DATA_PATH=/path/to/mysql-data
HKC_IMAGE=hkc-data-platform:VERSION_TAG
HKC_MYSQL_DATABASE=hkc_platform
HKC_MYSQL_USER=hkc_app
HKC_MYSQL_PASSWORD=CHANGE_ME_APP_PASSWORD
HKC_MYSQL_ROOT_PASSWORD=CHANGE_ME_ROOT_PASSWORD
APP_UID=1000
APP_GID=1000

# 按实际启用的执行器设置
HKC_TRAINING_AGENT_SOCKET_DIR=/path/to/private/vla-agent-socket
HKC_LAWAM_AGENT_SOCKET_DIR=/path/to/private/lawam-agent-socket
```

要求：

- storage 与 MySQL 使用不同目录；
- MySQL 目录位于 Linux 原生文件系统；
- storage 可使用大容量数据盘，但必须允许应用 UID/GID 读写；
- `.env` 不提交 Git；
- 正式部署前确认镜像架构与服务器一致。

推荐把项目源码、storage、MySQL 私有目录和执行器目录相互分开。仅在启用对应
执行器时配置其 socket 目录；两个 socket 目录都必须位于支持 Unix socket 的 Linux
文件系统，不能放在 NTFS/exFAT。

## 3. 本机开发

```bash
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --build --force-recreate --wait
```

访问 `http://127.0.0.1:8000/login`。

开发覆盖只读挂载源码。静态文件刷新即可生效，Python 由 Uvicorn reload；依赖、
Dockerfile 或生产镜像内容变化仍需重建。

## 4. 可信局域网

```bash
read -r -p "请输入本机可信局域网 IPv4：" HKC_LAN_BIND_ADDRESS
export HKC_LAN_BIND_ADDRESS
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml -f deploy/compose.lan.yaml up -d --build --force-recreate --wait
```

`HKC_LAN_BIND_ADDRESS` 必须是本机实际网卡地址。切换网络后重新确认并创建容器。
防火墙只放行实际可信网段，不开放到公网。

## 5. 服务器部署

确保服务器已经具有 `HKC_IMAGE` 对应镜像，然后：

```bash
docker compose --env-file /path/to/server.env -p hkc-vla -f compose.yaml -f compose.server.yaml -f deploy/compose.server-source.yaml up -d --no-build --force-recreate --wait
```

访问 `http://SERVER_IP:18000/login`。

VLA 训练需要宿主执行器时，额外叠加：

```text
-f deploy/compose.training-agent.yaml
```

环境文件还需设置：

```dotenv
HKC_TRAINING_AGENT_SOCKET_DIR=/path/to/private/socket-directory
```

该目录不能放在 NTFS/exFAT。执行器详情见 `deploy/TRAINING_EXECUTOR.md`。

LaWAM 训练需要独立宿主执行器时，额外叠加：

```text
-f deploy/compose.lawam-agent.yaml
```

并设置：

```dotenv
HKC_LAWAM_AGENT_SOCKET_DIR=/path/to/private/lawam-agent-socket
```

详情见 `deploy/LAWAM_EXECUTOR.md`。如果同时启用两个执行器，应在同一条 Compose
命令中叠加两个覆盖文件；后续 `ps`、`exec`、`logs`、`restart` 和 `down` 也要保留
完整且一致的文件列表。

## 6. 镜像离线迁移

源机器：

```bash
docker image inspect IMAGE_TAG --format 'OS={{.Os}} ARCH={{.Architecture}} SIZE={{.Size}}'
docker save IMAGE_TAG | gzip > hkc-platform.tar.gz
sha256sum hkc-platform.tar.gz > hkc-platform.tar.gz.sha256
```

目标服务器：

```bash
sha256sum -c hkc-platform.tar.gz.sha256
gzip -dc hkc-platform.tar.gz | docker load
docker image inspect IMAGE_TAG
```

MySQL 镜像也必须存在。离线镜像不包含宿主 `.env`、storage 或 MySQL 数据。

## 7. 源码挂载与镜像内源码

- 叠加 `compose.dev.yaml`：容器使用宿主 `app/` 和 `migrations/`；
- 叠加 `deploy/compose.server-source.yaml`：服务器只读挂载宿主源码；
- 不叠加源码覆盖：容器使用构建镜像时复制进去的代码；
- 源码覆盖只挂载 `app/` 和 `migrations/`，依赖、Dockerfile、`pyproject.toml` 及其他
  未挂载文件仍以镜像内容为准；
- `restart` 不会重新读取挂载或环境变量；
- 配置变化使用 `up -d --force-recreate`；
- 服务器挂载模式修改 Python 代码后执行 `docker compose ... restart platform`；静态资源刷新页面即可；
- 不挂载源码的部署更新代码时必须重建或导入新镜像。

服务器挂载模式仍需为依赖、Dockerfile 和镜像内未挂载的文件变化重建镜像。

## 8. 验证

```bash
docker compose --env-file /path/to/server.env -p hkc-vla -f compose.yaml -f compose.server.yaml -f deploy/compose.server-source.yaml ps
docker ps --filter name=hkc-vla-platform --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
curl -fsS http://127.0.0.1:18000/healthz
```

上面的 `ps` 命令应按实际部署补上训练执行器覆盖文件。镜像标签只能说明容器基于
哪个镜像创建；使用服务器源码覆盖时，还需在服务器仓库执行
`git status --short --branch` 和 `git log -1 --oneline --decorate` 确认实际挂载源码。

截至 2026-12-01，服务器终端已实际查到平台容器使用
`hkc-data-platform:v3.2.1-cq-ego-enhanced`，状态为 healthy。该记录只表示当次查询
结果，后续部署仍应以上述命令的实时输出为准。

还应确认：

- platform 与 mysql 均 healthy；
- 容器 `/data` 指向预期 storage；
- MySQL `/var/lib/mysql` 指向预期专用目录；
- 未登录页面跳转登录；
- 创建用户后能够首次登录改密；
- 上传小型测试 ZIP 后容器重启数据仍在；
- VLA 或 LaWAM 训练部署时，对应执行器在线，且平台能够读取其状态。

## 9. 备份和更新

完整备份必须同时包含：

- MySQL 逻辑备份或停机后的数据目录冷备份；
- 完整 `HKC_STORAGE_PATH`；
- 私有环境文件；
- 当前 Git 提交和镜像标签；
- 已启用执行器的私有配置、服务定义和运行镜像清单。

Unix socket 本身不需要备份。模型基础权重、执行器运行环境和外部容器镜像不属于
平台应用镜像，应单独记录其位置与恢复方式。

推荐顺序：

1. 停止创建新的上传、质检、转换和训练任务；
2. 导出 MySQL；
3. 备份 storage；
4. 保存环境文件和镜像清单；
5. 更新镜像或源码；
6. 运行迁移并重建平台容器；
7. 检查健康、登录、DS 映射和任务状态。

不要单独恢复 MySQL 或 storage 后直接投入使用；二者必须来自一致的业务时间点。
