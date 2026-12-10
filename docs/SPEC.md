# 影印灯箱校准台接口

## 班次、分片及单位

`examples/survey.json` 给出一次校准班次。`key` 标识班次，`station` 标识唯一翻拍台。`draws` 是采集工位复采记录的字符串 ID。同一个 ID 可出现在左右两路和它们各自的所有区域。`patches` 指定每路应到区域，完整性按路、区域、复采 ID 检查。

采集程序传 NDJSON。单行包含 `head`、`patch`、`draw`、整数 `signal` 和整数 `area`。`signal` 的单位为毫勒克斯乘有效面积单位。面积为零表示遮挡区，必须上报零分子，填补覆盖格但不增加面积。闭合录入只检查是否齐备。分母为零的路和复采格无法归约成读数。班次含 2 至 4096 个复采 ID，每路 1 至 32 个区域。

同班次同一个三元地址只能保存一条读数。原样重放可用于不确定写入是否成功的情况。更改任一读数值需要重新建立班次。`close` 后才可访问灯面诊断。读取分数以 `[分子, 分母]` 表示有效面积加权照度。

`target_low` 和 `target_high` 为扫描照度闭区间，`seam_max` 为跨缝照度差上限，单位均为毫勒克斯。`detail_min`、`seam_min` 为对应任务的最低有效复采组数。`step` 为每挡照度增量，`budget` 为共用余量，可用挡位的左右和最多达到该数。挡位自零起，为无符号整数。

## 当班资格（同次复采配对）

当班资格与边际诊断是两条独立通道。`preview`（`basis: rank`）只把左右各自的照度向量排序后比较，会把不同复采的读数凑到一起，仅供边际分布查看；它不能作为放行依据。

`qualify`（`basis: draw`）按复采 ID 配对：每个 `draw` 下先对该路全部区域的 `signal`、`area` 分别求和再相除，得到该路该次复采的精确照度，再加上 `挡位 * step`。细线扫描只统计左右都落在闭区间 `[target_low, target_high]` 的复采组；跨缝拼接只统计同组左右绝对差不超过 `seam_max` 的组。两者分别与 `detail_min`、`seam_min` 比较，全部比较保留 `Fraction` 精确值，门限按闭区间包含。

遮挡区以零面积、零信号记载；某路某次复采总面积为零（整组遮挡）或缺片时，该 `draw` 进入 `invalid_draws` 并给出 `zero_effective_area` 或 `missing_head` 原因，不计入任何合格组，结论仍可追溯到该复采 ID。分片到达顺序、分块、重复导入和进程重开都不改变结论。

`strategy` 穷举预算内全部可执行挡位对，返回每对的两类计数及当班策略：一对挡位同时过两门限则 `release_both`；不能兼得时按 `detail_first_single_setup` 优先保住细线承诺（`protect_detail`），跨缝进入 `recheck` 复校/待办并记录其推荐挡位；无任何可执行且达标配置时为 `blocked`，不发卡并保留原因。`dispatch` 执行该策略并签发所选挡位卡。

## 站内操作状态

`preview` 给出基于边际排序的估计（独立诊断，不放行）。`qualify` 给出同次复采配对的当班质检，`strategy`/`dispatch` 给出并执行单挡位当班策略。`issue` 记下计划挡位和当时的配对质检（`basis: draw`），重复签发同一卡可读取既有状态。`readback` 保存卡号所登记的工位和物理挡位。`readback-file` 接受 `copy-controller/1` 的本地 JSON，见样例。

领单采用双门限：某类任务必须既在计划质检中放行、又在已保存的控制器读回挡位数下重新通过配对门限，才可 `claim`。计划达标但读回后不达标的任务状态为 `blocked`；计划未放行的任务即使读回恰好达标也保持 `review`，不会静默获得原卡授权。`claim` 记录任务种类 `detail` 或 `seam` 的领单人，未通过的尝试随事务回滚，不留下领单。复校/待办（`review`）不是已放行扫描，`slip` 对其报错。`receipt` 显示实际读回与计划的偏差、每类任务的计划/读回计数与处置原因，`slip` 查看对应领单，`timeline` 列出当前可查的事件组，`board` 按工位和状态展示扫描任务与复校工作。

## 本机 JSON HTTP

```sh
PYTHONPATH=src python3 -m copystand --db north.sqlite serve --port 8080
curl http://127.0.0.1:8080/routes
```

| 方法及路径 | 输入 |
| --- | --- |
| `GET /healthz` | 进程探测 |
| `GET /routes` | 路由目录 |
| `POST /surveys` | 班次对象 |
| `POST /ingest` | `survey`、`observations` |
| `POST /close` | `survey` |
| `POST /preview` | `survey`、`left`、`right`（边际诊断，`basis: rank`） |
| `POST /qualify` | `survey`、`left`、`right`（同次复采配对，`basis: draw`） |
| `POST /strategy` | `survey` |
| `POST /dispatch` | `survey` |
| `POST /issue` | `survey`、`left`、`right`（按配对质检发卡） |
| `POST /readback` | `card`、`station`、`left`、`right` |
| `POST /claim` | `card`、`kind`、`worker` |
| `GET /card?card=…` | 卡片详情 |
| `GET /receipt?card=…` | 挡位卡收据 |
| `GET /coverage?survey=…` | 采样覆盖 |
| `GET /board?station=…` | 可选工位筛选 |

HTTP 请求体最多 2 MiB，单次最多 8192 条观测。操作失败返回 JSON `error`，入库行随相应请求回滚。CLI 使用相同业务层和库文件，可在 HTTP 关闭后继续查看或操作。
