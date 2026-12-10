# 影印灯箱校准台接口

## 班次、分片及单位

`examples/survey.json` 给出一次校准班次。`key` 标识班次，`station` 标识唯一翻拍台。`draws` 是采集工位复采记录的字符串 ID。同一个 ID 可出现在左右两路和它们各自的所有区域。`patches` 指定每路应到区域，完整性按路、区域、复采 ID 检查。

采集程序传 NDJSON。单行包含 `head`、`patch`、`draw`、整数 `signal` 和整数 `area`。`signal` 的单位为毫勒克斯乘有效面积单位。面积为零表示遮挡区，必须上报零分子，填补覆盖格但不增加面积。闭合录入只检查是否齐备。分母为零的路和复采格无法归约成读数。班次含 2 至 4096 个复采 ID，每路 1 至 32 个区域。

同班次同一个三元地址只能保存一条读数。原样重放可用于不确定写入是否成功的情况。更改任一读数值需要重新建立班次。`close` 后才可访问灯面诊断。读取分数以 `[分子, 分母]` 表示有效面积加权照度。

`target_low` 和 `target_high` 为扫描照度闭区间，`seam_max` 为跨缝照度差上限，单位均为毫勒克斯。`detail_min`、`seam_min` 为对应任务的最低有效复采组数。`step` 为每挡照度增量，`budget` 为共用余量，可用挡位的左右和最多达到该数。挡位自零起，为无符号整数。

## 站内操作状态

`preview` 给出基于边际排序的估计。`issue` 记下计划挡位和当时预览，重复签发同一卡可读取既有状态。`readback` 保存卡号所登记的工位和物理挡位。`readback-file` 接受 `copy-controller/1` 的本地 JSON，见样例。`claim` 记录任务种类 `detail` 或 `seam` 的领单人。`receipt` 显示实际读回与计划的偏差及工作队列，`slip` 查看对应领单，`timeline` 列出当前可查的事件组。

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
| `POST /preview` | `survey`、`left`、`right` |
| `POST /issue` | `survey`、`left`、`right` |
| `POST /readback` | `card`、`station`、`left`、`right` |
| `POST /claim` | `card`、`kind`、`worker` |
| `GET /card?card=…` | 卡片详情 |
| `GET /receipt?card=…` | 挡位卡收据 |
| `GET /coverage?survey=…` | 采样覆盖 |
| `GET /board?station=…` | 可选工位筛选 |

HTTP 请求体最多 2 MiB，单次最多 8192 条观测。操作失败返回 JSON `error`，入库行随相应请求回滚。CLI 使用相同业务层和库文件，可在 HTTP 关闭后继续查看或操作。
