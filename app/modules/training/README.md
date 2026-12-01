# 模型训练

训练模块负责平台侧的数据预检、任务管理、状态展示和执行器通信。平台容器不安装
CUDA、模型权重或训练依赖，也不直接启动 GPU 进程。

## 架构

```text
/training/                         /training/lawam
VLA 训练页                       WAM 训练页
  → 鉴权 Unix socket / 受控 HTTP   → 鉴权私有 Unix socket
  → deploy/training_agent.py          → deploy/lawam_agent.py
  → X-VLA / π₀ / SmolVLA 容器      → LaWAM 独立 Compose 容器
  → training-runs/ 与 models/        → training-runs/lawam/
```

VLA 生产部署推荐私有 Unix socket，通过 `deploy/compose.training-agent.yaml` 只读挂入
平台。LaWAM 只通过独立私有 Unix socket 通信，使用 `deploy/compose.lawam-agent.yaml`。

## VLA 任务流程

1. 只列出 `dataset_family=vla`、已审核可用且当前质检结论仍有效的 LeRobot v3 DS；
2. 根据 X-VLA、π₀ 或 SmolVLA 执行元数据、Episode、帧数、`action`、视频和摘要预检；
3. 按 DS 编号和 `info_sha256` 生成固定随机种子，划分训练 Episode 与留出验证 Episode；
4. MySQL 创建稳定 `TR...` 任务，保存数据快照、分割、模型版本、预设和参数；
5. 执行器再校验快照，只读挂载数据集和基座，启动对应模型容器；
6. 持久化状态、进度、日志、checkpoint、指标和 GPU 遥测；
7. 对留出 Episode 执行 checkpoint 加载/前向冒烟测试和离线损失评估；
8. 校验模型包路径及 SHA-256，通过后才登记下载入口。

VLA 数据至少需要 2 个 Episode 才能划分训练集与验证集。π₀ 和 SmolVLA 还会抽样比较
`action` 与同帧 `observation.state`；若完全相同，只提示核对采集时序，不会自动
判定动作语义错误。

### VLA 模型边界

- X-VLA：独立容器训练，离线评估包含留出损失和动作 MAE；
- π₀：独立 LeRobot v3 容器和只读基座，当前固定为 expert-only 微调、batch size 1；
- SmolVLA：独立容器、只读基座和本地 SmolVLM2 processor/tokenizer，当前为 expert-only 微调；
- π₀ 和 SmolVLA 不会联网补齐基座、tokenizer 或配置；训练、评估和打包期间容器禁网。

## LaWAM 任务流程

LaWAM 页只列出 `dataset_family=wam`、位于 `storage/data/`、已审核可用且当前质检
通过的 DS。当前基座只支持 Panda 数据，训练前检查：

- `robot_type=panda`；
- `observation.images.image` 和 `observation.images.image2` 两路视频及实际 MP4；
- `observation.state` 维度 `[8]`；
- `action` 维度 `[7]`；
- `task_index`、任务列表、Episode 元数据和数据快照。

训练数据可选全量、管理员预设 goal 子集或自定义 Episode。新任务当前只提供 LaWAM
预训练基座作为起点。任务记录、日志、checkpoint 和输出位于
`storage/training-runs/lawam/WAM*/`。

离线评测从所选训练任务产物中选择 checkpoint，支持 LIBERO Object、Spatial、Goal 和
LIBERO-10。评测日志和视频位于该任务的 `eval/` 目录。

## 页面与任务管理

VLA 页支持：

- 查看执行器、GPU、运行时、基座、数据集和 VLM 状态；
- 执行训前检查，创建、取消和重试任务；
- 查看日志、进度、指标历史、GPU 历史、评估和 Episode 动作曲线；
- 下载通过路径和 SHA-256 复核的模型包；
- 通过执行器启停管理员预先配置的 VLM 服务。停止前会阻止新 VLM 质检任务，
  并拒绝在仍有 VLM 质检运行时停止。

LaWAM 页支持：

- 查看执行器、基座、数据集、任务详情、日志、checkpoint 和训练指标曲线；
- 创建、取消训练任务，以及创建和取消 LIBERO 评测；
- 在管理员配置固定 vLLM 容器后，可按每个训练任务的明确选项尝试训前停止它。

## 回收站与永久删除

- VLA 活跃任务提交删除后，平台先请求取消，确认进入终态后自动移入回收站；
- VLA 失败、取消或中断任务可使用原数据快照、模型和预设重试为新 TR；
- LaWAM 普通删除只移入回收站，保留训练产物；恢复后可继续查看；
- 永久删除只允许从回收站执行，必须明确确认任务编号；
- VLA 永久删除要求任务已终止、执行器先确认文件与模型包已清理，然后才删除
  MySQL 记录；
- LaWAM 永久删除会清理任务及关联评测的日志、checkpoint 和视频；运行中的关联评测
  必须先结束；
- 执行器离线、引用未清除或任一清理失败时，保留回收站记录以便重试。

## 边界

- 执行器离线、运行时不可用、基座缺失或 GPU 资源不足时不能提交真实训练；
- 数据集、基座权重和评测 checkpoint 只读挂载；
- 模型环境、GPU、缓存和权重不进入平台镜像；
- VLA 与 LaWAM 执行器当前可能使用同一物理 GPU，主要依靠各自显存门槛防止明显冲突，
  尚无统一的跨执行器资源锁；
- 离线损失、动作 MAE 和 LIBERO 评测不等于真实机器人任务成功率；
- 平台不控制真实机器人执行在线评测。

VLA 执行器部署见 `deploy/TRAINING_EXECUTOR.md`；LaWAM 见 `deploy/LAWAM_EXECUTOR.md` 和
`deploy/lawam_runtime/README.md`。
