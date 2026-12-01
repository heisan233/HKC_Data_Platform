# X-VLA、π₀ 与 SmolVLA 宿主训练执行器

平台容器不包含 CUDA、LeRobot 或模型训练依赖。一个宿主执行器通过私有 Unix
socket 管理 X-VLA、π₀ 和 SmolVLA 任务，并调用模型专属训练容器；只有 X-VLA
保留旧 Conda 兼容方式，π₀ 和 SmolVLA 必须使用 Docker。

## 1. 安全边界

- 平台只能提交预定义训练参数，不能传任意命令或路径；
- 已登记数据集、基座、tokenizer/VLM 资源和执行器脚本只读挂载；
- 任务输出和模型包目录可写；
- Docker 训练容器默认禁网并以执行器 UID/GID 运行；
- socket 目录权限为 0700，token 文件为 0600；
- socket 和 work 位于 ext4/XFS 等 Linux 文件系统；
- GPU、镜像、权重和训练缓存不进入平台应用镜像。

## 2. 环境文件

用户服务读取 `~/.config/hkc-training-agent.env`：

```dotenv
HKC_TRAINING_PYTHON=/usr/bin/python3
HKC_TRAINING_SCRIPT=/path/to/project/deploy/training_agent.py
HKC_TRAINING_STORAGE=/path/to/platform-storage
HKC_TRAINING_MODEL=/path/to/xvla-base
HKC_TRAINING_TOKENIZER=/path/to/tokenizer
HKC_TRAINING_SOCKET_DIR=/path/to/private/control
HKC_TRAINING_WORK_DIR=/path/to/private/work
HKC_TRAINING_DOCKER_IMAGE=hkc-xvla-train:VERSION_TAG
HKC_TRAINING_PI0_MODEL=/srv/hkc-ai/models/pi0/weights/lerobot-pi0-base
HKC_TRAINING_PI0_TOKENIZER=/srv/hkc-ai/models/pi0/weights/paligemma-tokenizer-hf
HKC_TRAINING_PI0_DOCKER_IMAGE=hkc-pi0-train:lerobot-0.6.2-cu128
HKC_TRAINING_PI0_WORK_DIR=/srv/hkc-ai/models/pi0/work
HKC_TRAINING_PI0_MIN_FREE_MB=38000
HKC_TRAINING_SMOLVLA_MODEL=/srv/hkc-ai/models/SmolVLA/weights/lerobot-smolvla-base
HKC_TRAINING_SMOLVLA_VLM=/srv/hkc-ai/models/SmolVLA/weights/smolvlm2-500m-video-instruct
HKC_TRAINING_SMOLVLA_DOCKER_IMAGE=hkc-smolvla-train:lerobot-0.6.2-cu128
HKC_TRAINING_SMOLVLA_WORK_DIR=/srv/hkc-ai/models/SmolVLA/work
HKC_TRAINING_SMOLVLA_MIN_FREE_MB=18000
HKC_TRAINING_DOCKER_GPU_ID=0
HKC_TRAINING_MIN_FREE_MB=18000
HKC_TRAINING_MIN_WORK_GB=12
HKC_TRAINING_VLM_SERVICE=
```

`HKC_TRAINING_PYTHON` 用于 systemd 启动执行器；旧 Conda 模式还用它执行训练。
Docker 模式仍需提供可运行 `training_agent.py` 的宿主 Python。

`HKC_TRAINING_DOCKER_IMAGE` 为空时 X-VLA 使用 Conda/宿主 Python；非空时使用
独立 Docker 镜像。π₀ 权重、tokenizer 和镜像必须预先在宿主机准备，平台只读取
执行器上报的可用状态。`HKC_TRAINING_PI0_MIN_FREE_MB` 是启动训练的空闲显存门槛，
显存不足时任务继续排队。

SmolVLA 同样只使用独立 Docker。`HKC_TRAINING_SMOLVLA_MODEL` 指向只读 SmolVLA
基座，`HKC_TRAINING_SMOLVLA_VLM` 指向本地 SmolVLM2 配置、processor 与 tokenizer；
执行器不会联网补齐文件。`HKC_TRAINING_SMOLVLA_MIN_FREE_MB` 是其排队显存门槛。

当前预设和参数边界由执行器上报给平台：

| 模型 | 预设步数（small / standard） | batch size | 最大步数 |
| --- | --- | --- | --- |
| X-VLA | 500 / 2000 | 1、2 | 10000 |
| π₀ | 100 / 1000 | 1 | 3000 |
| SmolVLA | 100 / 1000 | 1、2、4 | 10000 |

三种模型均只开放基座微调，不开放从零训练或 checkpoint 续训。π₀ 和 SmolVLA
当前使用 expert-only 微调；所有 Docker 训练、评估和数据准备均禁用网络。

## 3. 目录与依赖检查

```bash
install -d -m 700 /path/to/socket-dir /path/to/work-dir
test -r /path/to/model-dir/config.json
test -r /path/to/model-dir/model.safetensors
test -r /path/to/tokenizer-dir/tokenizer_config.json
test -r /srv/hkc-ai/models/pi0/weights/lerobot-pi0-base/policy_preprocessor.json
test -r /srv/hkc-ai/models/pi0/weights/lerobot-pi0-base/policy_postprocessor.json
test -r /srv/hkc-ai/models/SmolVLA/weights/lerobot-smolvla-base/model.safetensors
test -r /srv/hkc-ai/models/SmolVLA/weights/lerobot-smolvla-base/policy_preprocessor.json
test -r /srv/hkc-ai/models/SmolVLA/weights/lerobot-smolvla-base/policy_postprocessor.json
test -r /srv/hkc-ai/models/SmolVLA/weights/smolvlm2-500m-video-instruct/tokenizer_config.json
docker image inspect TRAINING_IMAGE_TAG
nvidia-smi
```

执行器用户必须能读取 storage、基座和 tokenizer，能写 training-runs、models 和
各模型 work 目录，并有权使用 Docker 与指定 GPU。tokenizer 还必须包含
`tokenizer.json` 或对应词表文件；π₀、SmolVLA 基座的 processor、normalizer 等
完整文件由执行器启动检查，不能只准备单个权重文件。

## 4. 安装用户服务

```bash
mkdir -p ~/.config/systemd/user
cp deploy/hkc-training-agent.service ~/.config/systemd/user/hkc-training-agent.service
chmod 600 ~/.config/hkc-training-agent.env
systemctl --user daemon-reload
systemctl --user enable --now hkc-training-agent.service
```

查看状态：

```bash
systemctl --user status hkc-training-agent.service
journalctl --user -u hkc-training-agent.service -f
```

如需用户退出后仍运行，由服务器管理员按公司规范启用 linger。

第一次启动会在 socket 目录创建 `agent.sock` 和 `token`。不要人工修改、复制到
公共目录或提交 token。执行器启动时会记录三个基座权重的摘要；运行期间替换权重后，
对应模型会被标记为不可用，必须重启执行器重新登记版本。

## 5. 平台连接

服务器环境文件设置：

```dotenv
HKC_TRAINING_AGENT_SOCKET_DIR=/path/to/socket-dir
```

平台启动时叠加 `deploy/compose.training-agent.yaml`。该文件把目录只读挂载到容器
`/run/hkc-training-agent`。

验证：

```bash
systemctl --user is-active hkc-training-agent.service
docker compose --env-file /path/to/server.env -p hkc-vla \
  -f compose.yaml \
  -f compose.server.yaml \
  -f deploy/compose.server-source.yaml \
  -f deploy/compose.training-agent.yaml \
  exec platform ls -l /run/hkc-training-agent
```

如果实际部署没有使用源码覆盖，应删除对应的 `compose.server-source.yaml`；验证命令
必须与启动平台时的 Compose 组合一致。随后在训练页分别确认执行器、GPU、三个基座
和对应运行时状态。没有服务器终端和页面实测结果时，不得仅根据配置文件宣称执行器
已经在线或模型可用。

## 6. VLM 启停

可选的 `HKC_TRAINING_VLM_SERVICE` 只能填写合法 systemd service 名称。若需要网页
启停 VLM，管理员应仅授予执行器用户对该单一服务 `start`、`stop` 的免密权限，
不能授予通配符或完整 root 权限。

训练占用 GPU 时不能恢复 VLM。平台当前没有管理员角色，因此所有有效登录用户都能
操作该开关。

## 7. 任务与重启

- 任务输出：`storage/training-runs/TR.../`；
- 模型包：`storage/models/TR...-xvla.tar.gz`；
- π₀ 模型包：`storage/models/TR...-pi0.tar.gz`；
- SmolVLA 模型包：`storage/models/TR...-smolvla.tar.gz`；
- 执行器重启时运行中任务标记为 `INTERRUPTED`；
- 平台重启不删除执行器任务文件；
- 取消运行任务时停止对应容器或进程；
- 同一执行器一次只运行一个任务，其余任务保持排队；
- 永久清理只允许已结束且无活动进程的任务，并同步删除该任务的状态、work 和模型包。

## 8. 故障排查

执行器离线：

1. 检查用户服务；
2. 检查 socket/token 权限；
3. 检查平台是否叠加训练覆盖；
4. 检查两侧是否指向同一宿主目录。

训练不可用：

1. 检查镜像、GPU 和 Docker 权限；
2. 在训练页区分 X-VLA、π₀、SmolVLA 各自的不可用原因；
3. 检查对应模型、processor、tokenizer/VLM 的必需文件；
4. 如果基座权重刚被替换，重启执行器重新登记摘要版本；
5. 检查显存和工作盘剩余空间；
6. 检查 storage、work 和模型目录权限；
7. 查看执行器 journal 与任务 `train.log`。

模型环境变化后先验收小任务，再开放正式训练。
