# 数据定义（Schema 编辑器）

`/semantics/` 用于检查和扩展已登记 VLA/WAM/EGO LeRobot v3 数据集结构。可用和
不可用 DS 都可作为源数据集。它不是旧受控词表页面，也不读写 `semantic_definitions`
兼容表。

## 扫描

页面读取：

- `meta/info.json`；
- 全部 Episode 元数据 Parquet；
- 全部 frame Parquet；
- `info.json.features` 声明与 Parquet 物理列；
- 字段 dtype、shape、names、来源、空值完整率和是否阻断训练。

Episode 或 frame Parquet 分片结构不一致、缺少必需 Parquet 或 `info.json` 无法读取时，
平台不会继续修改。

## Episode 字段

平台扩展定义写入：

```text
info.json["hkc_extensions"]["episode_features"]
```

实际值写入所有 Episode 元数据。支持：

- `string`；
- `int64`；
- `float64`；
- `bool`；
- 只支持标量 `shape=[1]`；
- 全部 Episode 统一值或统一空值；
- `nullable=false` 时必须提供统一值。

## 逐帧字段

支持 `int32`、`int64`、`float32`、`float64` 和 `bool` 标量或定长向量：

- 同时更新 `info.json.features` 和全部 frame Parquet；
- 可建立允许空值的全空占位，但不能在创建占位时伪造默认数值；
- 可从 CSV/Parquet 按 `episode_index + frame_index` 导入；
- shape 最多 4 维，元素总数最多 65536；
- 提供 `names` 时，数量必须等于 shape 元素总数，且名称不能为空或重复；
- 全空或部分为空会标记为“不满足训练要求”，不会自动填 0。

导入文件只允许 `.csv`、`.parquet` 或 `.pq`，最大 512 MB。导入时：

- `episode_index` 和 `frame_index` 不能为空或重复；
- 导入中不存在于源 DS 的帧会拒绝整次操作；
- 向量同一帧只能全部有值或全部为空，不允许仅部分元素为空；
- 未在导入文件中出现的数据集帧保持空值；
- 平台根据非空导入值更新 `meta/stats.json` 中该字段的统计。

图像和视频媒体字段目前只读，不能创建或删除媒体内容。

## 发布与删除

所有修改都在 `staging/schema/<事务>/` 构建源 DS 完整副本，重新打开 JSON 和全部
Parquet 校验后才发布到 `storage/data/<新 DS>/`。源数据集不变，失败时清理临时目录和
未完成登记。

新 DS 继承源数据集的 `dataset_family` 和符合条件的机器人关联，并在
`system/dataset-versions/` 记录版本名称、描述、操作和源 DS。

核心索引和定位字段禁止删除；其他官方字段需要明确确认警告；平台新增字段
可以删除。删除 frame Feature 时同时移除 `info.json.features`、全部 Parquet 列和
`meta/stats.json` 中对应统计。

发布结果默认不可用、待质检，必须重新审核。
