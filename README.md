# 影印灯箱校准台

档案翻拍前，设备采集程序把左右灯条各区域的灯面读数分批写入。校准台核对复采覆盖，查看边际读数的亮暗分布，打印挡位卡，再登记控制器读回和扫描工位的领单记录。

## 本机运行

Python 3.11 标准库。请在工程根目录执行。

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v
python3 -m copystand demo
python3 -m copystand bench --draws 256 --batch 127
python3 -m copystand fuzz --rounds 30 --seed 1546
```

`demo` 在临时库重放两片采样，输出边际预览和当班领单。`bench` 输出入库、归约和诊断各段的实际耗时。`fuzz` 用局部随机种子抽查相同读数在排序、分块及重放变化后的投影一致性。

## 站内操作

```sh
python3 -m copystand --db north.sqlite init examples/survey.json
python3 -m copystand --db north.sqlite inspect-shard desk-17 examples/head.ndjson
python3 -m copystand --db north.sqlite ingest desk-17 examples/head.ndjson
python3 -m copystand --db north.sqlite ingest desk-17 examples/foot.ndjson
python3 -m copystand --db north.sqlite coverage desk-17
python3 -m copystand --db north.sqlite close desk-17
python3 -m copystand --db north.sqlite preview desk-17 1 0
python3 -m copystand --db north.sqlite issue desk-17 1 0
```

从 `issue` 输出的 `card` 字段取卡号。控制器有文件时可直接登记，也可以分别键入两路挡位。

```sh
python3 -m copystand --db north.sqlite readback-file CARD examples/controller.json
python3 -m copystand --db north.sqlite receipt CARD
python3 -m copystand --db north.sqlite claim CARD detail scanner-day
python3 -m copystand --db north.sqlite slip CARD detail
```

`characterize` 查看偏离和采样支撑，`exposure` 查看单路调挡影响，`walk` 比较相邻挡位的边际表现，`physical` 显示物理余量。`board` 展示扫描任务与复校工作。`preview` 是左右各自排序后的边际诊断，输出标记 `basis: rank`。

数据字典和端点见 [docs/SPEC.md](docs/SPEC.md)。存储和行为说明见 [docs/DESIGN.md](docs/DESIGN.md)。

## 可选 Docker Compose

```sh
docker compose up --build -d
curl http://127.0.0.1:21720/healthz
curl http://127.0.0.1:21720/routes
```

服务使用已缓存的 `python:3.11-slim` 基础镜像即可离线构建。宿主端口为 `21720`，卷 `bench-data` 保存 SQLite 数据。
