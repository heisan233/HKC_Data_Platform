# 自动化测试

测试使用 Python 3.11、pytest 和 Ruff。`tests/conftest.py` 的自动夹具会为每个测试
创建独立 MySQL 数据库，并把共享页面路由指向 pytest 的临时 storage。禁止把测试
连接到正式 MySQL、服务器 MySQL 或真实 `storage/`。

当前测试数量和最近一次完整验证结果只在 `docs/CODEX_CURRENT_STATE.md` 维护，本文件
不固定记录易过期的通过数量或历史问题。

## 1. 环境准备

安装项目及开发依赖：

```bash
python -m pip install -e '.[dev]'
```

测试必须使用专用的本机或隔离 MySQL 8.4。必需环境变量：

```text
HKC_TEST_MYSQL_HOST
HKC_TEST_MYSQL_ROOT_PASSWORD
HKC_TEST_MYSQL_PORT（可选，默认 3306）
```

root 权限只用于创建和删除名称形如 `hkc_test_<随机值>` 的临时数据库。夹具随后把
应用的 `HKC_MYSQL_*` 临时指向该数据库，并在测试结束时删除。即使只运行
`tests/unit/`，自动夹具当前也要求这些 MySQL 测试变量。

不要把 `HKC_TEST_MYSQL_HOST` 指向任何承载真实业务库的实例。测试被强制中断时可能
留下临时数据库，应只在专用测试实例中核对并清理明确以 `hkc_test_` 开头的库，不能
使用宽泛通配或删除其他数据库。

## 2. pytest 命令

完整测试：

```bash
python -m pytest -q -p no:cacheprovider
```

单文件或单测试定向运行：

```bash
python -m pytest -q -p no:cacheprovider tests/integration/test_ingestion.py
python -m pytest -q -p no:cacheprovider \
  tests/integration/test_training.py::test_training_repository_initializes_fresh_mysql_schema
```

只收集测试而不执行：

```bash
python -m pytest --collect-only -q -p no:cacheprovider
```

`real_auth` 标记用于运行真实 MySQL 登录中间件流程；其他页面测试默认注入测试用户，
但仍使用隔离 MySQL：

```bash
python -m pytest -q -p no:cacheprovider -m real_auth
```

## 3. 静态检查

Python 代码规则：

```bash
python -m ruff check app tests tools
git diff --check
```

JavaScript 改动至少执行对应文件语法检查，例如：

```bash
node --check app/static/js/training.js
```

Compose 改动应解析实际使用的完整组合，而不是只检查单个覆盖文件，例如：

```bash
docker compose --env-file .env \
  -f compose.yaml \
  -f compose.dev.yaml \
  config >/dev/null
```

服务器、局域网、源码覆盖以及 VLA/LaWAM 执行器组合也应按实际部署分别运行
`docker compose ... config`。解析成功只证明配置能合并，不代表镜像、GPU、权重、
Socket 或服务器服务已经可用。

## 4. 测试目录

- `tests/unit/test_user_cli.py`：用户终端命令与交互式密码规则；
- `tests/unit/test_collector_tools.py`：采集端打包、标记与上传工具；
- `tests/unit/test_ego_detail.py`：EGO Episode 视频和时间范围读取；
- `tests/integration/test_auth.py`：真实认证中间件、登录和改密；
- `tests/integration/test_mysql_backend.py`：迁移历史、旧数据保留和 MySQL 行为；
- `tests/integration/test_ingestion.py`、`test_collector.py`：VLA/WAM/EGO 上传、路径安全、
  Token、摘要和重复处理；
- `tests/integration/test_data_management.py`、`test_dashboard.py`、`test_robots.py`：
  DS/RB 映射、详情、曲线、回收站、关联和工作台；
- `tests/integration/test_quality.py`：质检模板、Doctor、机器人规则、VLM、审核和报告；
- `tests/integration/test_annotation.py`、`test_processing.py`、`test_semantics.py`：
  标注、处理、数据定义及不可变派生发布；
- `tests/integration/test_conversion.py`：HDF5 转换、导出和来源快照；
- `tests/integration/test_training*.py`：VLA 任务、执行器协议、离线动作指标和回收站；
- `tests/integration/test_lawam.py`：WAM 预检、LaWAM 执行器、评测和清理；
- `tests/integration/test_pages.py`、`test_system.py`：页面路由和脱敏系统日志；
- `tests/quality_helpers.py`：测试专用质检通过辅助；
- `tests/conftest.py`：隔离 MySQL、临时 storage 和认证夹具。

## 5. 按影响范围验证

- 修改 `app/db/`、`migrations/mysql/`、编号、统一 DS 接口、共享 LeRobot v3 读取、
  数据集发布或回收站：运行完整 pytest 和全仓 Ruff；
- 修改某一业务模块：先运行对应集成测试，再运行直接调用其共享层的测试；
- 修改文件处理：覆盖路径穿越、符号链接、缺失文件、重复、失败清理和源 DS 不变；
- 修改上传或采集：同时覆盖 VLA/WAM/EGO 类别、Token、摘要、重复和改绑边界；
- 修改训练：分别覆盖 X-VLA、π₀、SmolVLA 与 LaWAM，自动化测试不能替代服务器
  Docker、GPU、权重和小任务验收；
- 修改模板或 JavaScript：运行对应页面测试、`node --check` 和浏览器人工验收；
- 修改 Compose、Dockerfile 或执行器服务：解析全部相关 Compose 组合，并在目标环境
  检查容器、挂载、权限、健康状态和日志。

只修改单一页面时可以先跑定向测试，但共享接口受影响时不能只凭单文件测试下结论。
汇报时必须分开说明“代码已写”“自动化测试通过”“本机人工验收”和“服务器验收”；
没有实际运行的项目应明确写为未运行或未验证。

## 6. 测试数据规则

不要把真实业务数据复制进测试目录；需要视频或 Parquet 时由测试动态生成小型样本。
测试不得读取真实 `.env`、Token、密码、报告、模型权重或服务器绝对路径。测试创建的
数据应使用 `tmp_path`，执行器测试通过 mock 或临时目录验证协议和安全边界，不要求
访问真实 Docker、CUDA、模型容器或公司 VLM。

测试失败时保留失败命令、首个关键异常和相关日志即可，不要通过修改正式数据、跳过
安全校验或手工伪造 MySQL 迁移记录来使测试通过。
