# MySQL 数据访问层

`app/db/` 只保存 MySQL 访问代码，不保存数据库文件或 VLA/WAM/EGO 数据集。

## 运行方式

平台使用 MySQL 8.4/InnoDB。连接信息来自环境变量：

- `HKC_MYSQL_HOST`、`HKC_MYSQL_PORT`；
- `HKC_MYSQL_DATABASE`；
- `HKC_MYSQL_USER`、`HKC_MYSQL_PASSWORD` 或 `HKC_MYSQL_PASSWORD_FILE`。

`app/db/mysql.py` 提供连接、事务、迁移锁和一次性 Schema 初始化。仓储操作成功后
提交，异常时回滚。缺少 MySQL 时平台不会回退 SQLite；旧 `platform.sqlite` 不自动
导入，也不再读取。

## 仓储职责

| 文件 | 职责 |
| --- | --- |
| `mysql.py` | MySQL 连接、事务、迁移顺序、分布式建表锁和 `schema_migrations` |
| `datasets.py` | DS 编号、目录映射、VLA/WAM/EGO 类别、摘要、可用性、标签、来源和回收状态 |
| `dataset_robots.py` | DS 与机器人关联、解除和派生继承 |
| `robots.py` | RB 编号和机器人档案 |
| `robot_tokens.py` | 每台机器人唯一上传 Token、前缀、最后使用时间和认证 |
| `quality.py` | 分类质检方案、模板版本、任务快照、VLM 运行控制和人工审核 |
| `conversions.py` | CV 转换任务 |
| `training.py` | VLA/LaWAM 的 TR 训练、评估、模型包引用、删除请求和回收站元数据 |
| `users.py` | 用户、密码摘要和服务端会话 |
| `semantics.py` | 旧词表兼容表；当前 Schema 页面不依赖它 |

数据集显示名称和活跃质检方案名称必须唯一；比较时忽略首尾空格和英文大小写。
回收站中的 DS 仍占用名称，永久清除后才释放。质检方案同时固定绑定
`dataset_family` 和 `robot_type`。

## 表结构变更

所有结构升级放入 `migrations/mysql/`，文件必须从 `001` 开始连续编号。当前代码包含
`001`–`009`；应用通过 MySQL `GET_LOCK` 串行升级，并在 `schema_migrations` 记录已执行版本。
每个迁移只执行一次，不应手工重放已记录的 SQL。已发布迁移不得改写，表结构变化
必须新增更高编号迁移。详见 `migrations/README.md`。

## 边界

- MySQL 只保存管理元数据；视频、Parquet、报告正文、导出包、训练输出和模型包仍位于
  `storage/`；
- 数据集真实路径必须经过统一 DS 解析，不能自行拼接用户输入；
- `storage_area` 只表示物理目录，不能代替 `availability`、`dataset_family` 或实际文件校验；
- Token、密码和连接字符串不得写入源码、测试样本或文档；
- 测试必须使用隔离 MySQL，禁止连接正式数据库。
