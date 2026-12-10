# 教学星盘制版台

使用 Python 3.11，可直接跑单测、制版演示和批量探测。

```bash
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m meridian --db /tmp/meridian-demo.sqlite demo
python3 -m meridian bench --runs 30 --rows 61
python3 -m meridian fuzz --rounds 100 --seed 71
```

`demo` 在制版台提交普通课单，使用厚质整页压印两条星时刻线和定位标。教师领片后能在定向夹具上读出两条刻线坐标。输出还含实际印版刻痕、领片凭证及当时的库存。

## 工作台

```bash
python3 -m meridian --db /tmp/meridian-case.sqlite stock-room
python3 -m meridian --db /tmp/meridian-case.sqlite load fixtures/common.json
python3 -m meridian --db /tmp/meridian-case.sqlite desk report '{"folio":"common","run":"winter-pass","limits":{"ordinate":"10","separation":"4"}}'
python3 -m meridian --db /tmp/meridian-case.sqlite desk requisition < fixtures/lesson-job.json
python3 -m meridian --db /tmp/meridian-case.sqlite serve --port 19380
```

`GET /healthz` 检查本地证据台。`GET /routes` 列出所有 JSON 入口。`desk <action>` 与 `POST /desk/<action>` 使用同一消息。步骤和样例字段见 [接口约定](docs/SPEC.md)。重复运行普通演示可读回同一领片凭证。如要模拟另一班次，可指定另一个数据库文件。

## 容器启动

`docker compose up --build` 启动一个工作台，监听本机端口 19380，台账保存在命名卷上。无需外部服务。
