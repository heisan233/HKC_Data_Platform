# HKC 数采平台协作约定

更新日期：2026-12-01

本文只记录当前协作方式和最近一次交接，不保存旧版本流水账。架构规则以
`AGENTS.md` 为准，功能状态以 `docs/CODEX_CURRENT_STATE.md` 为准。

## 1. 当前共同基线

- 分支：`integration/hs-lxp-v3.2.1-cq`；
- 应用：FastAPI + MySQL 8.4；
- 数据格式：LeRobot v3；
- 训练：VLA 宿主执行器调用 X-VLA、π₀ 或 SmolVLA 独立 Docker；WAM 由
  独立 LaWAM 宿主执行器和运行时执行；
- 旧 SQLite 和历史分支不再作为当前实现依据。

开始工作前：

```bash
git status --short --branch
git log -1 --oneline --decorate
```

已有未提交改动必须保留。未经使用者授权，不提交、不推送、不合并、不部署。

## 2. 默认维护范围

Heisan：

- 网页上传与分布式采集工具；
- 数据标注；
- 数据处理和视频裁剪；
- Docker、Compose、局域网和服务器部署。

LXP：

- 数据管理、详情和回收站页面；
- 质检报告展示；
- 格式转换与导出；
- X-VLA、π₀、SmolVLA 和 LaWAM 训练接入。

共同评审：

- `app/db/` 和 `migrations/`；
- DS/RB/CV/TR 编号与目录解析；
- 质检状态和人工审核；
- `app/main.py`、`app/templates/base.html`；
- `pyproject.toml`、Dockerfile、Compose 和存储规范。

跨范围修改时必须说明原因、接口影响和验证方法。

## 3. 共享接口

### 数据集

- 对外主标识始终使用 DS 编号；
- 真实路径通过 MySQL 的 `storage_area + storage_relpath` 解析；
- `dataset_family` 只允许 VLA、WAM 或 EGO，上传、登记、派生、质检和训练筛选
  必须保持类别一致；
- 新 DS 默认不可用、待质检；可用和不可用 DS 均可进入标注，标注派生 DS
  仍默认不可用、待质检；
- 数据集显示名称唯一，比较忽略首尾空格和英文大小写；
- 发布新 DS 必须使用统一发布服务，不直接写登记表；
- 源 DS 不原地修改；
- 回收站 DS 仍保留登记和机器人关联，永久清除后才清除关系。

### 机器人

- 一个 DS 最多关联一台机器人，一台机器人可关联多个 DS；
- 派生 DS 只有在所有来源属于同一机器人时自动继承；
- 停用机器人不能接收新关联或 Token 上传；
- 网页列表只能获取 Token 前缀；完整值仅在创建/重新生成响应或部署终端显示。

### 质检

- 新 DS 默认不可用、待质检；
- 活跃质检方案名称唯一；
- 质检方案必须绑定 VLA、WAM 或 EGO 类别以及 `robot_type`；
- 自动检查完成后仍需人工审核；
- PASS 标记可用，RECAPTURE 标记不可用；
- 质检报告文件和 MySQL 任务/审核记录是两类不同信息。

### 文件与配置

- 业务代码只通过 `settings.data_root` 访问数据目录；
- `HKC_STORAGE_PATH` 与 `HKC_MYSQL_DATA_PATH` 分开；
- 不提交真实数据、密码、Token、环境文件、模型或日志；
- 通用配置不写死个人路径、IP、临时代理或镜像源。

## 4. 容易冲突的文件

修改前先确认另一位开发者没有同时工作：

- `app/main.py`、`app/web.py`；
- `app/templates/base.html`；
- `app/core/config.py`、`app/core/paths.py`；
- `app/db/`、`migrations/mysql/`；
- `app/modules/datasets/lerobot_v3.py`；
- `app/modules/training/`、`deploy/training_agent.py`、`deploy/lawam_agent.py`；
- `compose*.yaml`、`deploy/compose*.yaml`、`Dockerfile`；
- `pyproject.toml`、`.gitignore`、`.dockerignore`；
- 根 README、当前状态和协作文档。

不要为了整理顺手修改不属于当前任务的共享文件。

## 5. 分支和合并

1. 从最新共同分支开始；
2. 先获取远程更新并确认工作区；
3. 并行任务使用范围明确的功能分支或独立 worktree；
4. 提交前运行相关测试；
5. 共享接口变更由双方评审；
6. 集成分支验收后再决定是否进入 `main`。

禁止使用 `git reset --hard`、`git clean` 或强制推送处理他人改动。

## 6. 验证与汇报

最低验证按改动范围选择：

```bash
python -m pytest -q -p no:cacheprovider
python -m ruff check app tests tools
git diff --check
```

Compose、JavaScript、真实文件和服务器变更还要执行对应专项验证。汇报必须区分：

- 代码已实现；
- 自动化测试已通过；
- 本机人工验收已通过；
- 服务器部署与验收已通过。

## 7. 最近交接

日期：2026-12-01

分支：`integration/hs-lxp-v3.2.1-cq`

当前功能基线：

- 本地 HEAD 为 `df63df4`，与 `origin/integration/hs-lxp-v3.2.1-cq` 对齐；
- VLA/WAM/EGO 数据集类别、上传、详情、质检和回收站已进入当前分支；
- 质检支持分类模板、参考数据集、机器人专项规则和实际 Parquet/MP4 检查；
- 标注页允许可用和不可用 LeRobot v3 DS 进入，发布的派生 DS 仍默认不可用、
  待质检；
- VLA 训练已接入 X-VLA、π₀ 和 SmolVLA，WAM 训练已接入独立 LaWAM 执行器。

验证状态：

- 当前状态文档记录的最近完整测试基线为 `197 passed`；本轮文档同步未重新运行；
- 2026-11-30 标注集成测试 7 项、相关 Ruff、JavaScript 语法和差异检查已记录通过；
- 2026-12-01 服务器终端 `docker ps` 实际显示 `hkc-vla-platform-1` 使用
  `hkc-data-platform:v3.2.1-cq-ego-enhanced`，容器健康；
- 本轮未核验服务器 Git 提交、MySQL 迁移状态和登录后浏览器功能，不宣称这些项目
  已完成最新验收；
- 当前 Markdown 同步修改仅在本地工作区，未提交、未推送、未部署。

下一步：

1. 按当前分支源码逐个同步项目 Markdown更新；

## 8. 后续交接模板

```text
日期：
开发者 / 分支：
完成内容：
主要修改文件：
执行的验证：
未完成或已知问题：
是否修改共享接口：
是否已提交、推送或部署：
下一步建议：
```

每次只保留最近一次有效交接。更早历史通过 Git 提交记录查询，不再追加到本文。
