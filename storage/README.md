# 平台文件存储

宿主机 `HKC_STORAGE_PATH` 映射为应用容器 `/data`。这里保存大型文件和运行产物；
MySQL 8.4 保存编号、目录映射、关系、任务和审核等管理元数据。业务代码必须通过
`settings.data_root` 访问存储根目录，不得写死开发者或服务器的个人绝对路径。

直接使用本机 Python 时默认根目录是仓库 `storage/`；Compose 默认使用宿主机
`./storage`，部署环境可以通过 `HKC_STORAGE_PATH` 指向独立数据盘。仓库中的目录和
样例不能证明服务器当前实际挂载位置，服务器须检查 Compose 配置与容器 `/data` 挂载。

## 目录

| 目录 | 内容 |
| --- | --- |
| `data/DS000001/` | 新上传或新发布的 VLA、WAM、EGO 数据集完整目录 |
| `raw/` | 历史原始数据集目录映射 |
| `derived/` | 历史派生数据集目录映射 |
| `staging/uploads/` | ZIP 上传和解压校验的临时目录 |
| `staging/ego-sessions/` | EGO 分片上传会话临时目录 |
| `staging/annotation/` | 标注发布的完整数据集副本 |
| `staging/processing/` | 数据处理任务的完整数据集副本 |
| `staging/schema/`、`schema-imports/` | 数据定义修改和导入的临时内容 |
| `staging/conversion/`、`export/` | 格式转换和导出临时内容 |
| `reports/qc/<DS>/<任务>.json` | 各次质检任务生成的 JSON 报告 |
| `converted/<CV>/` | HDF5 转换结果与清单，不占用 DS 编号 |
| `exports/<DS或CV>-<摘要>.tar.gz` | 数据集或转换结果导出包 |
| `training-runs/<TR>/` | X-VLA、π₀、SmolVLA 状态、日志、checkpoint 和评估 |
| `training-runs/lawam/<WAM>/` | LaWAM 训练与 LIBERO 评测状态、日志和产物 |
| `models/<TR>-<模型>.tar.gz` | VLA 执行器完成评估后生成的模型包 |
| `trash/datasets/<DS>/content/` | 数据集回收站中的完整目录 |
| `trash/datasets/<DS>/reports/` | 随数据集一起进入回收站的质检报告 |
| `trash/reports/<DS>/` | 单独删除的质检报告回收站 |
| `system/upload-records/` | 上传结果侧车记录 |
| `system/dataset-versions/` | 标注、处理和数据定义发布记录 |
| `system/processing-jobs/` | 数据处理任务状态侧车记录 |
| `system/ego-previews/` | EGO 预览缓存 |
| `system/logs/platform.jsonl` | 不含请求体、Cookie 和 Token 的访问日志 |
| `system/collector-claims/` | 采集 ZIP 摘要与 DS/RB 幂等去重记录 |

目录按功能需要创建，不要求空环境预先存在全部子目录。真实数据集、报告、日志、
导出包、模型、缓存和临时内容均不提交 Git；仓库只保留本说明及必要的 `.gitkeep`。

## 数据集规则

- 新 DS 一个稳定编号对应一个完整目录；VLA/WAM 使用 LeRobot v3，EGO 可使用平台
  支持的 EGO 清单和媒体结构；
- 上传、标注、处理和数据定义先在各自 `staging/` 子目录构建完整副本，校验后以原子
  移动方式发布到 `data/<DS>/`；
- 旧 `raw/`、`derived/` 保持原路径，不自动迁移；
- `storage_area` 只表示物理位置，业务类别由 `dataset_family` 表示，训练、转换和导出
  资格由 `availability` 及实时校验结果决定；
- 源 DS 不原地修改，失败流程必须清理自己创建的临时内容，不得损坏源目录；
- 新 DS 以及标注、处理、数据定义发布的派生 DS 均默认不可用、待质检；
- 可用和不可用 DS 都可进入标注，但只有人工审核通过且目录未变化的 DS 才能训练、
  转换和导出；
- 数据集显示名称在 MySQL 中唯一，回收站记录仍占用名称，永久清除后才可复用；
- `detected/` 已废止，质检状态只由 MySQL 任务、审核记录和 `reports/qc/` 表达。

浏览器文件名、ZIP 路径、客户端声明和已有目录均不可信。业务代码会拒绝路径穿越、
不安全符号链接、目录摘要变化和编号不匹配；不要通过手工移动目录绕过平台登记流程。

## 回收站

普通删除把数据集内容和质检报告移动到 `trash/datasets/<DS>/`，MySQL 保留登记与删除
信息。恢复时返回原登记位置，且原位置已有冲突文件时拒绝覆盖。永久清除会删除数据集、
报告、相关导出包和版本侧车记录，并移除相应管理记录；DS 编号永不复用。

存在派生 DS、转换任务、VLA/LaWAM 训练任务或运行中任务引用时，永久清除会被拒绝。
回收站 DS 在机器人管理页继续显示历史关联，永久清除后关联才消失。报告也可单独进入
`trash/reports/`；不要在宿主机直接删除回收站目录，否则可能造成文件与 MySQL 状态
不一致。

## 运行产物

- 转换结果使用 `CV-...` 任务编号，保存在 `converted/`，不会登记为新 DS；
- 导出包按内容摘要复用，同一未变化来源可以返回既有压缩包；
- VLA 执行器输出使用 `TR...`，LaWAM 使用 `WAM...`；两类执行器都必须指向与平台
  相同的 storage 根目录；
- `models/` 中的模型包不能替代 `training-runs/`、MySQL 训练记录或执行器基础环境；
- `staging/` 是运行临时区，不是可手工登记的数据集来源。清理前必须确认没有正在运行
  的上传、标注、处理、质检、转换或导出任务。

## MySQL 分离

`HKC_MYSQL_DATA_PATH` 映射到 MySQL 容器 `/var/lib/mysql`，必须与
`HKC_STORAGE_PATH` 使用不同宿主目录。MySQL 目录必须位于 Linux 原生文件系统，
不能放在 NTFS/exFAT，也不能混入 storage；storage 数据盘则必须允许平台容器 UID/GID
和已启用的宿主执行器进行所需读写。

旧 `system/platform.sqlite`、`system/registry.sqlite3` 或旧任务 JSON 如存在，只作历史
文件保留；当前管理事实来自 MySQL，平台不会把这些旧 SQLite 文件导入当前数据库。

## 备份与恢复

完整备份必须覆盖同一业务时间点的：

- MySQL 逻辑备份或停机冷备；
- 完整 `HKC_STORAGE_PATH`，包括数据集、报告、训练产物、模型包和必要侧车记录；
- 私有环境配置、当前 Git 提交、平台镜像和已启用执行器的运行配置。

备份前停止新的上传、质检、标注、处理、转换、导出和训练写入。只恢复 MySQL 或只恢复
storage 都不能得到一致平台；恢复后必须核对 DS/RB 映射、目录摘要、质检结论、任务
状态和模型包引用。服务器真实 storage 路径、容量和备份状态必须在服务器终端实际
检查，不能根据本地仓库目录推断。
