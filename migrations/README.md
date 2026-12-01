# MySQL 迁移

当前平台只使用 MySQL 8.4。平台容器启动 Uvicorn 前先运行
`python -m app.cli.init_mysql`，按编号执行 `migrations/mysql/*.sql`；已执行版本记录在
MySQL 的 `schema_migrations` 表中。旧 SQLite 文件不会被读取或导入。

## 当前迁移

| 版本 | 内容 |
| --- | --- |
| `001_initial.sql` | 用户、DS、机器人、质检、转换、训练和兼容词表基础表 |
| `002_user_profiles.sql` | 显示名称、首次改密和密码修改时间 |
| `003_dataset_availability.sql` | `data` 存储区、可用性和状态标签 |
| `004_dataset_trash.sql` | 数据集回收状态 |
| `005_robot_api_tokens.sql` | 机器人机器上传 Token |
| `006_dataset_family.sql` | 数据集增加 VLA/WAM 类别和类别索引 |
| `007_generic_datasets.sql` | 数据集类别扩展为 EGO，支持无 LeRobot `info_sha256` 的通用清单 |
| `008_ego_existing.sql` | 将旧 `generic` 记录兼容迁移为 EGO、不可用、待质检 |
| `009_quality_plan_templates.sql` | 质检方案绑定数据集类别、模板编号和模板版本 |

`001`–`009` 是当前代码支持的完整迁移链。服务器实际已执行到哪个版本必须查询其
`schema_migrations`，不能根据仓库文件或平台镜像标签推断。

## 执行机制

- 文件名必须匹配 `NNN_说明.sql`，并从 `001` 开始连续编号；
- 同一 Python 进程对每个数据库只初始化一次；
- 多个平台进程通过 MySQL `GET_LOCK` 串行迁移，锁等待上限为 30 秒；
- 执行每个迁移文件后写入版本和 UTC 时间，再提交事务；
- 数据库存在当前代码未知的更高版本时，平台拒绝启动；
- `schema_migrations` 中间缺号时，平台拒绝启动，不会猜测或自动补写历史；
- Compose 会等待 MySQL healthy 后再启动平台和执行迁移。

MySQL DDL 可能隐式提交，因此不要把一个迁移文件视为可完全自动回滚。正式库升级前
必须备份，并先在与正式库相同历史版本的副本上验证。

## 新增迁移规则

- 新结构使用更高编号的新文件；
- 已发布或可能已被其他环境执行的 SQL 不得修改、重命名或删除；
- 迁移必须能安全处理已有数据，先回填数据再增加无法满足的非空或检查约束；
- 不得假定正式库为空，也不得直接删除仍被仓储层使用的表、列、索引或外键；
- 当前执行器按分号拆分 SQL，不要在迁移中加入包含内部分号的存储过程、触发器或
  其他复合语句；
- 一个版本只承担一组明确的结构或数据升级，文件使用 UTF-8；
- 迁移目录不存放数据库文件、备份、数据集、密码或 Token；
- 表结构变更需同步 `app/db/` 仓储层、调用方、测试和相关文档；
- 正式部署前先备份 MySQL；
- 测试只在隔离 MySQL 和临时 storage 中运行迁移，绝不能连接正式数据库。

## 开发与验证

新增 `010_example.sql` 后至少验证：

1. 从空数据库连续执行 `001` 到最新版本；
2. 从上一正式版本升级，原有数据、编号和引用保持正确；
3. 重复运行初始化不会重复修改数据；
4. 缺号、未知高版本和不完整历史会安全失败；
5. 相关仓储层与完整 MySQL 集成测试通过。

本机或服务器平台容器会在重建启动时自动执行待应用迁移。也可以在保持同一项目名、
环境文件和 Compose 组合的前提下显式运行：

```bash
docker compose --env-file /path/to/server.env -p hkc-vla \
  -f compose.yaml \
  -f compose.server.yaml \
  -f deploy/compose.server-source.yaml \
  exec platform python -m app.cli.init_mysql
```

如果实际部署没有使用源码覆盖，应删除对应覆盖文件；启用了执行器覆盖时也应保留其
Compose 文件。检查服务器版本时进入 MySQL 容器并交互输入密码，再执行：

```sql
SELECT version, applied_at FROM schema_migrations ORDER BY version;
```

只有该查询结果以及容器启动日志能证明服务器迁移状态。不要在命令行、文档或聊天中
填写真实 MySQL 密码。

## 失败处理

- 迁移失败时不要手工伪造 `schema_migrations` 记录，也不要直接修改已执行 SQL；
- 先停止平台写入，保留错误日志并确认失败语句是否已经产生隐式提交；
- 从升级前备份恢复，或新增更高编号的修复迁移；
- 正式库采取哪种恢复方式必须根据实际表状态决定，不能只删除版本记录后重跑；
- 恢复完成后重新检查版本链、关键表、DS/RB 编号、用户登录和业务引用。
