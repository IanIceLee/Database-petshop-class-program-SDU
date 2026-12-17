# 基于 SeekDB 的智能宠物店管理系统

B/S 架构，Flask + Jinja2 + SeekDB 单库（pylibseekdb 嵌入式实例 + PyMySQL 原生 SQL）+ 本地 CLIP 以图搜图。

## 一、环境与依赖

| 项 | 要求 |
| --- | --- |
| 平台 | macOS 15.7.3 / Apple Silicon (arm64) |
| **解释器** | **必须用 Python 3.13**：`/Users/liyanbing/.workbuddy/binaries/python/envs/default/bin/python3`（终端默认的 3.10 不满足 `pyseekdb` 要求） |
| 数据库 | SeekDB 嵌入式（由 `pylibseekdb` 拉起，PyMySQL 经 Unix socket 执行原生 SQL） |
| 模型 | `openai/clip-vit-base-patch32`（512 维），首次下载约 600MB |

安装依赖：

```bash
PY=/Users/liyanbing/.workbuddy/binaries/python/envs/default/bin/python3
$PY -m pip install -r requirements.txt
```

`requirements.txt` 内容：`flask>=3.0`、`pymysql>=1.1`、`pylibseekdb==1.4.0.post1`、`torch==2.7.1`、`torchvision==0.22.1`、`transformers==4.51.3`、`pillow`、`pyarrow`（仅数据准备用）、`werkzeug`。

> 若 HuggingFace 官方下载慢，设置 `HF_ENDPOINT=https://hf-mirror.com`；若 xet 报错，设置 `HF_HUB_DISABLE_XET=1`（本环境的可用组合）。

## 二、启动（可重复运行）

```bash
cd petshop
PYTHONPATH=. HF_HUB_DISABLE_XET=1 $PY seed.py     # 建库 + 测试数据 + CLIP 向量（幂等，可重跑）
PYTHONPATH=. HF_HUB_DISABLE_XET=1 $PY app.py      # 启动 Web 服务
```

浏览器打开 **http://127.0.0.1:5001**（macOS 的 AirPlay 接收器占用了 5000，故用 5001；端口可在 `config.py` 的 `PORT` 修改）。

> `seed.py` 每次会 DROP 并重建业务表，因此重复运行不会累积重复数据；它会把关系数据导出到 `sql/init_data.sql`，向量由图片重新计算。

## 三、测试账号

| 用户名 | 密码 | 角色 | 说明 |
| --- | --- | --- | --- |
| `admin` | `admin123` | ADMIN | 全部权限，可删除宠物 |
| `staff` | `staff123` | STAFF | 管理宠物/订单，不可删除 |
| `alice` | `123456` | CUSTOMER | 普通客户，可下单、看自己订单 |
| `bob` / `carol` | `123456` | CUSTOMER | 有历史有效订单（演示权限隔离） |

客户也可**自助注册**：导航栏「注册」→ 用户名 2~20 位且仅限英文字母和 `_ - .`（不含数字/中文）、密码≥6 位、电话选填 6~20 位数字 → 注册成功自动登录。注册用户会被 `seed.py` 清空，演示时请现场注册。

## 四、目录结构

```
petshop/
├── app.py                 # Flask 应用工厂
├── config.py  db.py       # 配置 / 连接与事务封装
├── embed.py  errors.py  security.py  validators.py
├── seed.py                # 幂等初始化 + 向量生成 + 导出 SQL
├── sql/{schema,init_data,queries}.sql
├── scripts/
│   ├── probe_m0.py        # M0 能力探针
│   ├── probe_m1.py        # M1 约束与执行计划
│   ├── prepare_from_parquet.py  # Oxford → 30 只宠物（HF parquet 镜像，快速）
│   ├── prepare_oxford.py  # 原站 tar.gz 路径（备用）
│   ├── verify_m2.py       # 数据与映射自检
│   ├── verify_register.py # 注册与客户录入 16 项
│   ├── verify_app.py      # 端到端 19 项
│   └── verify_recall.py   # 检索命中率 + 并发下单
├── blueprints/            # auth / public / orders / search / admin
├── services/ repo/        # 业务层 / 数据层
├── templates/ static/     # 页面与图片
├── docs/                  # 5 份设计文档 + 证据
└── data/                  # 数据集（不入包）、测试图、SeekDB 实例
```

## 五、验收演示顺序（5 分钟）

1. 首页 → 宠物列表（品种/分类/价格/年龄/状态筛选）
2. `alice` 登录 → 以图搜图上传图片 → 结果含品种/价格/状态/距离 → 点结果进详情 → 下单
3. 终端查 `orders` 与 `pet.status`，确认落库
4. `alice` 访问 `bob` 的订单详情 URL → 403；后台 URL → 403
5. 取消刚下的单 → 旧单仍在、宠物回在售 → 再次下单成功
6. 对已售宠物下单 → E1002；后台直改「已售」→ E1008
7. `admin` 登录 → 后台 CRUD + 统计看板
8. 终端跑 `sql/queries.sql` 的 JOIN 与聚合；展示 ER 图与索引执行计划

> 若被问及注册：现场注册一个新账号（自动登录后可直接下单），演示完重跑 `seed.py` 复位。

## 六、常见问题

- **`ModuleNotFoundError: No module named 'torch'`**：用了终端默认 python3，改用 3.13 全路径。
- **CLIP 下载卡住**：设 `HF_HUB_DISABLE_XET=1`，或换 `HF_ENDPOINT=https://hf-mirror.com`。
- **`pylibseekdb` 起不来**：删掉 `data/seekdb/` 后重跑 `seed.py`。
- **端口占用**：改 `config.py` 的 `PORT`。

完整设计见 `docs/01_需求分析.md` ~ `docs/05_测试报告.md`。
