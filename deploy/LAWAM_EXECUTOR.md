# LaWAM 宿主执行器

平台应用镜像不包含 CUDA、LaWAM、LIBERO 或 MuJoCo。平台通过私有 Unix socket
连接 `deploy/lawam_agent.py`；宿主执行器只接受固定的状态、训练、LIBERO 评测、
日志、取消和清理操作，并按任务调用独立 LaWAM Compose 运行容器。浏览器不能提交
任意宿主路径或 Docker 命令。

## 1. 当前运行边界

- 运行镜像固定为 `hkc-lawam-train:lerobot-0.6.2-cu130`；
- Compose 文件、基座、Qwen3-VL、LIBERO 数据与资源必须预先在宿主机准备；
- 运行容器禁用网络，模型基座、平台数据集和评测检查点只读挂载；
- 训练与评测结果写入平台 `storage/training-runs/lawam/`；
- 执行器一次只运行一个 LaWAM 训练或评测任务，其余任务保持排队；
- LaWAM 与 VLA 执行器尚未共享统一 GPU 资源锁，只分别按空闲显存判断是否启动。

因此不能仅凭平台页面存在 LaWAM 入口判断执行器已部署。必须在服务器检查用户服务、
Socket、运行镜像、GPU 和页面上报状态。

## 2. 私有环境文件

用户服务读取 `~/.config/hkc-lawam-agent.env`：

```dotenv
HKC_LAWAM_PYTHON=/usr/bin/python3
HKC_LAWAM_SCRIPT=/path/to/platform/deploy/lawam_agent.py
HKC_LAWAM_STORAGE=/path/to/platform/storage
HKC_LAWAM_COMPOSE=/srv/hkc-ai/models/LaWAM/docker/compose.yaml
HKC_LAWAM_SOCKET_DIR=/path/to/private/lawam-control
HKC_LAWAM_GOAL_EPISODES=/path/to/goal_episodes.json
HKC_LAWAM_GPU_ID=0
HKC_LAWAM_VLM_CONTAINER=
```

`HKC_LAWAM_STORAGE` 必须与平台的 `HKC_STORAGE_PATH` 指向同一 storage。
`HKC_LAWAM_COMPOSE` 的上两级目录被视为 LaWAM 模型根目录；当前服务器目录布局应
包含 `weights/lawam-pretrain/`、`weights/Qwen3-VL-2B-Instruct/`、
`datasets/libero/`、`assets/libero/`、`config/libero/`、`tools/`、`cache/` 和 `work/`。

`HKC_LAWAM_GOAL_EPISODES` 只在选择 LIBERO goal Episode 范围时读取，文件内容必须
是非空的 Episode 整数数组。`HKC_LAWAM_VLM_CONTAINER` 只能填写管理员固定配置的
容器名；仅当创建任务时勾选“训练前停止 vLLM”，执行器才会停止该容器，训练完成后
不会自动重新启动，恢复操作由服务器管理员负责。

Socket 目录必须位于支持 Unix socket 的 Linux 文件系统，不能放在 NTFS/exFAT，
权限必须为 0700；执行器生成的 `token` 权限为 0600，不得提交或复制到公共目录。

## 3. 运行环境检查

```bash
test -f /srv/hkc-ai/models/LaWAM/docker/compose.yaml
test -r /srv/hkc-ai/models/LaWAM/weights/lawam-pretrain/config.json
test -d /srv/hkc-ai/models/LaWAM/weights/Qwen3-VL-2B-Instruct
test -d /srv/hkc-ai/models/LaWAM/datasets/libero
docker image inspect hkc-lawam-train:lerobot-0.6.2-cu130
nvidia-smi -i 0
```

执行器用户必须能读取平台 storage 与 LaWAM 模型根目录，能写
`storage/training-runs/lawam/`、LaWAM `cache/`、`work/`，并有权访问 Docker 和指定
GPU。平台 storage 迁移后，必须同步修改 `HKC_LAWAM_STORAGE`，不能继续使用旧路径。

## 4. 安装用户服务

```bash
install -d -m 700 ~/.config/systemd/user
cp deploy/hkc-lawam-agent.service ~/.config/systemd/user/
chmod 600 ~/.config/hkc-lawam-agent.env
systemctl --user daemon-reload
systemctl --user enable --now hkc-lawam-agent.service
```

查看状态和日志：

```bash
systemctl --user status hkc-lawam-agent.service
journalctl --user -u hkc-lawam-agent.service -f
```

如需用户退出后继续运行，由服务器管理员按公司规范启用 linger。执行器首次启动会在
Socket 目录创建 `agent.sock` 和 `token`；重启时，原来处于 `RUNNING` 的任务会标记为
`INTERRUPTED`，不会自动续训或续评。

## 5. 平台连接与验证

服务器平台环境文件设置：

```dotenv
HKC_LAWAM_AGENT_SOCKET_DIR=/path/to/private/lawam-control
```

平台启动命令叠加 `deploy/compose.lawam-agent.yaml`。该覆盖文件把 Socket 目录只读
挂载到 `/run/hkc-lawam-agent`，并设置平台使用的 Socket 与 token 路径。

示例验证命令：

```bash
systemctl --user is-active hkc-lawam-agent.service
docker compose --env-file /path/to/server.env -p hkc-vla \
  -f compose.yaml \
  -f compose.server.yaml \
  -f deploy/compose.server-source.yaml \
  -f deploy/compose.lawam-agent.yaml \
  exec platform ls -l /run/hkc-lawam-agent
```

如果实际部署未使用源码覆盖，应删除对应的 `compose.server-source.yaml`；如果同时
启用 VLA 执行器，还要保留 `deploy/compose.training-agent.yaml`。所有后续 Compose
命令必须与实际启动组合一致。

最后在 WAM 训练页确认执行器、镜像和 GPU 状态。当前代码只在状态接口检查 Compose
文件、LaWAM 基座 `config.json`、固定运行镜像和 GPU；仍需用小任务验收完整权重、
Qwen3-VL、LIBERO 资源、容器挂载和写入权限。没有服务器实测结果时，不得宣称
LaWAM 已在线或可训练。

## 6. 数据集与任务规则

平台只列出人工质检通过、状态可用且类别为 WAM 的数据集。提交前还会验证：

- 数据集位于 `storage/data/<DS 编号>/`，目录和文件不含符号链接；
- `meta/info.json` 与整套文件指纹自最近质检后没有变化；
- `robot_type` 为 `panda`；
- 包含两路视频 `observation.images.image`、`observation.images.image2`；
- `observation.state` 为 8 维，`action` 为 7 维；
- 存在可读的任务、帧数据、`task_index` 和 Episode 元数据；
- 自定义 Episode 必须属于所选数据集。

训练可使用全部、goal 列表或自定义 Episode。训练起点当前只开放 LaWAM 预训练基座；
训练生成的 checkpoint 只用于后续评测，不作为新训练的续训起点。执行器在任务真正
启动前再次核对数据集摘要和文件指纹，数据变化时要求重新质检。

## 7. 产物、评测与清理

- 任务编号格式为 `WAM` 加 12 位大写十六进制字符；
- 训练状态与日志位于 `storage/training-runs/lawam/<训练编号>/`；
- 训练输出位于 `<训练编号>/out/`，checkpoint 位于 `out/checkpoints/`；
- 评测自身状态与日志位于 `storage/training-runs/lawam/<评测编号>/`；
- 评测录像写入对应训练任务的 `eval/<评测编号>/`；
- LIBERO 评测只接受属于所选训练任务的有效 checkpoint；
- 训练和评测均可取消，运行容器名称为 `hkc-lawam-<小写任务编号>`。

删除训练任务会先移入回收站；恢复只恢复任务记录。永久清除只能对回收站中的已结束
训练任务执行，并同时清除该训练任务、关联评测及其目录。关联训练或评测仍在运行时
禁止永久清除。

## 8. 故障排查

执行器离线时依次检查：

1. 用户服务和 journal；
2. Socket/token 类型、权限和平台挂载目录；
3. 平台是否叠加 `compose.lawam-agent.yaml`；
4. 两侧 Socket 目录是否为同一个宿主绝对路径。

训练或评测不可用时依次检查：

1. 固定运行镜像、Docker 权限和 GPU 编号；
2. LaWAM 基座、Qwen3-VL、LIBERO 资源与 Compose 路径；
3. 平台 storage、LaWAM cache/work 和输出目录权限；
4. 数据集当前质检状态、类别、Panda 字段及快照是否变化；
5. GPU 空闲显存：普通任务至少 28000 MB，batch size 不小于 32 的训练至少 40000 MB；
6. 执行器 journal、任务 `run.log` 和对应临时容器日志。

正式开放前应分别完成小型训练、checkpoint 列表、LIBERO 评测、取消、回收站恢复和
永久清除验收，并确认不会与 VLA 任务争用同一 GPU。
