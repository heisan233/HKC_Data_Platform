# LaWAM 独立 Docker 运行时

本目录提供 LaWAM 独立运行镜像的 Dockerfile 和 Compose 模板。它把既有 LaWAM
Python 环境及定制 LeRobot 0.6.2 源码封装进
`hkc-lawam-train:lerobot-0.6.2-cu130`，供 `deploy/lawam_agent.py` 按训练或 LIBERO
评测任务临时启动容器。该镜像与平台应用镜像相互独立。

## 1. 宿主目录布局

部署时通常把本目录中的文件放到模型根目录的 `docker/` 下。例如
`HKC_LAWAM_COMPOSE=/srv/hkc-ai/models/LaWAM/docker/compose.yaml` 时，Compose 的
`..` 指向 `/srv/hkc-ai/models/LaWAM`。模型根目录约定如下：

- `source/`：原环境使用的定制 LeRobot 0.6.2 源码快照；
- `env/`：已验收的 Python/Conda 环境快照，镜像内兼容路径为 `/home/zzjj/wam/env`；
- `weights/lawam-pretrain/`：LaWAM 基座权重；
- `weights/Qwen3-VL-2B-Instruct/`：LaWAM 的视觉语言底座；
- `datasets/libero/`、`assets/libero/`、`config/libero/`：LIBERO 数据和仿真资源；
- `tools/`：评测脚本，容器内只读挂载为 `/opt/wam-tools`；
- `work/`、`cache/`：容器可写工作区和缓存；
- `docker/`：本目录的 `Dockerfile`、`compose.yaml` 和部署说明；
- 平台 `storage/training-runs/lawam/`：新任务状态、日志、训练输出和评测录像；
- `/mnt/data/wam-runs`：兼容旧 checkpoint 的历史目录，当前 Compose 会只读挂载。

这些目录包含大型模型、环境、数据和缓存，不属于平台 Git 仓库，也不能提交 Git。
Compose 中的所有 bind mount 来源在运行任务前都必须存在；不使用历史 checkpoint 时，
仍需根据实际部署调整模板，不能假定服务器已有 `/mnt/data/wam-runs`。

## 2. 镜像与挂载边界

镜像构建直接封装已实测的 conda 环境，不重新解析 Python 依赖；运行时设置
Hugging Face 和 Transformers 离线模式，运行容器也使用 `network_mode: none`。

- 基座、Qwen3-VL、LIBERO 数据、仿真资产和平台所选数据集只读挂载；
- `cache/huggingface/`、`work/` 和平台 LaWAM 输出目录可写；
- `WAM_RUNS_ROOT=/data/training-runs/lawam` 是容器内新任务输出根目录；
- 宿主执行器为每个任务设置 `LAWAM_OUTPUT_ROOT`、`LAWAM_DATASET_ROOT` 和
  `LAWAM_GPU_ID`；
- 所选平台 WAM 数据集只读挂载到 `/datasets/selected`；
- 训练和评测容器使用 16 GiB shared memory，任务结束后删除容器，不自动重启。

`compose.yaml` 中 `LAWAM_OUTPUT_ROOT` 的默认值仅为旧部署兼容路径，不是当前服务器
事实。宿主执行器会将它覆盖为自身 `HKC_LAWAM_STORAGE` 下的
`training-runs/lawam/`。人工运行 Compose 时必须显式设置实际输出路径，例如：

```bash
export LAWAM_OUTPUT_ROOT=/path/to/platform-storage/training-runs/lawam
export LAWAM_DATASET_ROOT=/path/to/platform-storage/data/DS000001
export LAWAM_GPU_ID=0
```

不要依赖模板中的个人绝对路径。平台 storage 迁移后，除更新
`HKC_LAWAM_STORAGE` 外，所有人工验收命令也必须使用新路径。

## 3. 构建与静态检查

```bash
cd /srv/hkc-ai/models/LaWAM/docker
docker compose --profile manual config
docker compose --profile manual build lawam
docker image inspect hkc-lawam-train:lerobot-0.6.2-cu130 \
  --format 'OS={{.Os}} ARCH={{.Architecture}} SIZE={{.Size}}'
```

构建阶段会导入 `torch`、`transformers`、LaWAM、LIBERO、MuJoCo 和 robosuite；任一
导入失败都会使镜像构建失败。`env/` 或 `source/` 变化后必须重新构建镜像，单纯重启
宿主执行器不会更新镜像内容。

## 4. 容器验收

完成目录与环境变量设置后，先验证 Python、CUDA 和关键模块：

```bash
docker compose --profile manual run --rm lawam python -c \
  "import torch; from lerobot.policies.lawam.modeling_lawam import LaWAMPolicy; import libero, mujoco, robosuite; print(torch.__version__, torch.cuda.is_available(), LaWAMPolicy.__name__)"
```

还应逐项确认：

- 容器可导入 LaWAM、LIBERO、MuJoCo 和 robosuite；
- `torch.cuda.is_available()` 为真且使用预期 GPU；
- LaWAM 基座和 Qwen3-VL 文件可从只读挂载读取；
- `/datasets/selected` 指向本次测试 DS，且容器不能修改源数据；
- 新文件只能写入预期的 `LAWAM_OUTPUT_ROOT`、cache 和 work；
- LIBERO 评测能在无窗口环境使用 EGL 渲染并生成录像；
- 如需兼容旧 checkpoint，`/mnt/data/wam-runs` 可只读加载。

上述项目必须在实际服务器逐项执行后才能记录为“服务器已验收”。当前仓库文件本身
不能证明服务器已有镜像、GPU、权重、挂载目录或可用的 EGL 环境。

## 5. 与平台执行器的关系

日常平台任务不直接运行上面的人工命令。`deploy/lawam_agent.py` 会：

1. 核验固定镜像、Compose 文件、基座配置和 GPU；
2. 重新校验平台 WAM 数据集快照；
3. 设置输出、数据集和 GPU 环境变量；
4. 使用 `docker compose --profile manual run --rm --no-deps` 启动单次容器；
5. 将 stdout/stderr 写入任务 `run.log`，并持久化任务状态。

平台 WAM 页的连接、任务、日志、评测、取消和清理通过独立宿主执行器完成，配置方式
见 `deploy/LAWAM_EXECUTOR.md`。是否保留旧 Conda 环境或历史训练服务属于服务器运维
决定，不能由本模板推断其当前状态。

## 6. 更新与回退

- 更新前记录当前镜像 ID、模型目录版本和 Compose 文件；
- 先构建新标签并完成小型训练、checkpoint 列表和 LIBERO 评测，再切换执行器；
- 不要覆盖或删除平台 `storage/training-runs/lawam/`；
- 回退镜像时同时恢复与其匹配的 `env/`、`source/` 和 Compose 配置；
- 镜像不包含权重、LIBERO 数据、平台 storage、cache/work 或历史 checkpoint，备份时
  必须分别处理。
