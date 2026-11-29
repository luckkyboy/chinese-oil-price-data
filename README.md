# chinese-oil-price-data

提供中国成品油调价日历、各省零售价格与价区映射的静态 JSON 数据仓库。数据来自国家发展改革委和各省级发改委公开公告，支持按调价日期追溯、按省份和价区查询。

目前来源配置覆盖 31 个省级行政区，整理 89、92、95 号汽油和 0 号柴油的元/升价格。不同省份可能存在多个价区，具体市、县应使用对应价区的数据。价格以官方公告口径为准，不代表每座加油站的实际成交价。

> [!NOTE]
> 每个发生价格调整的日期对应一份价格快照。调价日北京时间 16:30 起检查公告，随后增量补齐各省数据；公告确认不作调整时跳过采集，不为该日期生成新的价格快照。

## 数据文件说明

所有路径均相对于仓库根目录，日期格式为 `YYYY-MM-DD`，省级行政区代码为六位字符串。字段约束见 [JSON Schema 说明](schema/README.md) 和 [schema/](schema/)。

| 文件 | 用途与主要字段 |
| --- | --- |
| [data/calendar/latest.json](data/calendar/latest.json) | 日历指针：`year`、`path`、`updated_at`，指向最近一次生成的年度日历，可能是下一年 |
| `data/calendar/{year}.json` | 年度调价窗口：`year`、`timezone`、`rule`、`generated_at`、`anchor_previous_adjustment_date`、`adjustment_dates`、`sources` |
| `data/holidays/{year}.json` | 日历生成所用的节假日、调休工作日与来源；`holidays` 条目通过 `type` 和 `range` 描述日期 |
| [data/prices/latest.json](data/prices/latest.json) | 价格指针：`latest`、`latest_summary`、`adjustment_date`、`status`、`updated_at` |
| `data/prices/{year}/{date}.json` | 某次调价的价格快照，按 `provinces → zones → items` 组织，并保存公告来源 |
| `data/prices/{year}/{date}.summary.json` | 配套采集汇总：目标日期、价格文件路径、覆盖状态、成功省份数及缺失省份代码 |
| [data/regions/regions.json](data/regions/regions.json) | 地区到价区的查询索引：`items` 中的 `region` 对应 `province_code`、`zone_code`，部分条目含 `locality` |
| `data/regions/{province}.json` | 多价区省份的区域规则；`province` 是 slug，如 `sichuan`、`shaanxi`，包含 `zones`、`areas`、说明和依据 |
| [data/sources/provinces.json](data/sources/provinces.json) | 省份与采集来源配置：行政代码、名称、slug、公告栏目、关键词、适配器、启用状态等 |

### 价格快照与完整性

快照顶层字段含义：

| 字段 | 说明 |
| --- | --- |
| `adjustment_date` | 调价窗口日期，也是文件名中的日期 |
| `effective_from` | 生效时间，当前生成逻辑为调价日次日 `00:00:00+08:00`，即公告常用的调价日 24 时 |
| `timezone` / `unit` / `currency` | `Asia/Shanghai` / `CNY/L`（元/升）/ `CNY` |
| `products` | 该快照实际包含的油品代码；`89`、`92`、`95` 为汽油，`0` 为柴油 |
| `provinces` | 省份数组，每项包含 `province_code`、`province_name`、`sources`、`zones` |
| `updated_at` | 快照内容更新时间，与调价日期、生效时间分别表示不同含义 |

以下为价区结构示例，价格仅用于展示字段：

```json
{
  "zone_code": "sichuan-1",
  "zone_name": "一价区",
  "items": {"89": 7.13, "92": 7.62, "95": 8.14, "0": 7.24},
  "missing_products": []
}
```

`items` 的键是字符串，值是数值。未取得的油品价格不填 `0`，而是省略该键并记入 `missing_products`，不能据此推断其价格。默认价区通常使用 `zone_code=default`；多价区省份通过价区代码关联区域规则。

省份的 `sources` 保存公告名称、URL，以及采集生成的 `notice_id`、`raw_sha256`、`adapter`、`parser_version`、`extracted_at`、公告日期和置信度等溯源信息。`confidence` 是解析结果的标记，原始公告链接用于进一步核对。

汇总文件的 `provinces_total` 来自来源配置，`provinces_success` 是快照中已有的省份数，`provinces_missing` 列出尚未收集到的省份代码：

- `status=complete`：来源配置中的所有省份均已包含。
- `status=partial`：已有可发布数据，但仍缺少省份，后续继续补抓。

`complete` 表示省份覆盖完整，不保证每个价区都有全部四种油品。`latest` 指向日期最新的已发布快照，**不保证它是完整快照，也不保证此刻已经生效**；消费数据时应检查 `status`、目标省份、油品和 `effective_from`。补采更早日期不会让价格指针倒退。

### 如何读取与关联

1. 读取 `data/prices/latest.json`，取得 `latest` 和 `latest_summary`。
2. 这两个路径相对于 `data/prices/`，例如 `2026/2026-11-26.json` 对应 `data/prices/2026/2026-11-26.json`。
3. 读取快照与汇总，检查所需省份是否存在、数据覆盖是否满足业务要求。
4. 按地区索引获得 `province_code + zone_code`，先定位快照中的省份，再定位价区，最后读取 `items`。

日历指针的 `path`、汇总中的 `price_file` 以 `/data/...` 开头，表示仓库根目录相对路径；与价格指针的相对路径格式不同。可以 clone 仓库本地读取，也可以通过 GitHub Raw 获取：

```text
https://raw.githubusercontent.com/luckkyboy/chinese-oil-price-data/main/data/prices/latest.json
https://raw.githubusercontent.com/luckkyboy/chinese-oil-price-data/main/data/regions/regions.json
```

`regions.json` 是地区名称查询索引，不是完整的行政区划编码表；其中 `province_code` 是省级代码，`zone_code` 是本项目的价格分区代码。消费端应处理同名地区，优先使用带省、市前缀的地区名称。多价区规则中的 `areas` 可包含 `level`、`name`、`parent` 和 `excludes`，用于描述市州覆盖和县区例外。

### 调价日历

`adjustment_dates` 中每项包含 `date`、`round`，还可以保存 `skip`、`ndrc_notice`、`result` 等元数据：

- `skip` 缺省：尚未完成国家发改委公告确认。
- `skip=true`：公告确认不作调整，workflow 跳过价格采集。
- `skip=false`：已确认调整，允许继续采集。
- `ndrc_notice`：保存确认依据的 `title`、`url`；历史手动设置的 `skip` 可以没有该字段。

日历列出的是调价窗口，并不意味着每个日期一定发生价格变动，也不意味着所有历史窗口都有价格快照。年度日历按 10 个工作日规则和仓库内节假日配置生成，公告判断由 workflow 后续补充。

## 代码逻辑与自动更新

### 调度与决策

GitHub Actions 自带 `schedule` 已移除。一个 Docker 容器同时运行 cron 和 self-hosted runner：cron 使用 `Asia/Shanghai`，通过 `workflow_dispatch` 发送当前北京时间 `triggered_at`，格式为 `YYYY-MM-DD HH:mm:ss`；GitHub 上的 `decide` 任务再判断是否采集。

| 北京时间 | 调价日 D 当天 | 最近调价日的 D+1～D+5 |
| --- | --- | --- |
| 11:00 | 跳过 | 检查并补抓 |
| 16:30、17:30 | 检查并采集 | 跳过 |
| 19:00 | 检查并采集 | 检查并补抓 |
| 21:00、23:30 | 检查并采集 | 跳过 |

时点匹配到分钟，允许秒数 `00～59`。例如 `2026-11-27 11:00:01` 符合 `2026-11-26` 的 D+1 补抓条件；`11:01:00` 不符合。判断使用传入的触发时间，不使用 runner 实际开始执行的时间。容器按时发起请求，GitHub 接受请求和任务启动仍可能有延迟。

决策顺序如下：

1. 按触发年份读取 `data/calendar/{year}.json`，选择不晚于触发日期的最近调价日，不依赖 `calendar/latest.json`。1 月 1～5 日额外读取可用的上一年日历处理跨年补抓；自动运行缺少当前年份日历或日历内容错误时失败。
2. 判断日历是否明确不调整、汇总是否完整，以及是否超过 D+5。没有到期窗口、已完整或已过补抓期限时跳过，不回头补更早的其他窗口。
3. 需要采集时检查触发时分。不在允许时点时返回 `outside_fetch_schedule`。
4. 若日历缺少 `skip`，查询国家发改委对应日期的公告；确认后将 `skip` 和 `ndrc_notice` 回写日历，workflow 提交到仓库。公告尚未找到时返回 `ndrc_notice_not_found`，不回写；查询失败则任务失败。已保存的判断直接复用。
5. 无汇总或汇总字段不能支持有效判断时使用 `mode=force`；有缺失省份时使用 `mode=missing`，采集命令根据汇总跳过已完成省份；无需采集时使用 `mode=skip`。汇总 JSON 无法读取等错误会直接失败。

常见跳过原因还有 `already_complete`、`retry_window_expired`、`not_adjustment_date`、`no_due_adjustment_date`、`ndrc_no_price_adjustment`、`calendar_no_change`。Actions 摘要记录目标日期、模式、原因、缺失省份、触发时间和实际决策时间。

每次 cron 触发前会检查该 workflow 所有分支的 `in_progress`、`queued`、`requested`、`waiting`、`pending` 状态；发现未完成运行就跳过，不等待、不补发。查询失败时不发送 dispatch；本地文件锁防止重复触发，POST 请求不自动重发。workflow 另有统一 concurrency 保护。检查和发送并非原子操作，独立人工触发仍可能产生竞争，因此只应部署一个 cron 实例。

### 采集、解析与发布

`extract` 在一个共享 CloakBrowser 会话中逐省执行完整流程：

```text
来源配置 → 发现目标日期公告 → 下载正文和附件 → 解析/OCR
        → 生成省份价格候选 → 日期、价区和价格校验
        → 合并已发布省份 → 写入价格、汇总、latest 与公告索引
```

HTML、表格、PDF、图片等内容由相应适配器处理，图片公告按需使用 PaddleOCR；OCR 在当前进程中复用。仅有月日的线索可用于发现候选，发布价格需要完整日期证据。解析器区分售价和调价幅度，冲突或无法确认的价格不会猜测填充。

每省候选独立校验：配置了多价区的省份必须覆盖声明的价区代码和名称；同一日期重新采集时，如果丢失此前已经发布的油品价格，会拒绝替换该省，保留原价格与来源。部分省份失败时仍可发布其他成功省份；所有目标省份失败时命令报错，并保留原有价格和索引。发布文件采用批量原子写入及失败回滚。

采集索引默认在 `tmp/notices/{date}/index.json`，独立运行目录位于 `tmp/notices/{date}/runs/`。用索引中的 `raw_path`、`extracted_path` 和附件路径定位原文件；`status`、`errors` 用于排障。这些临时文件不是对外数据契约，失败运行的产物会保留，便于检查公告或 OCR 结果。

| 代码入口 | 职责 |
| --- | --- |
| [oilprice/cli.py](oilprice/cli.py) | CLI 命令与参数 |
| [oilprice/workflow_decision.py](oilprice/workflow_decision.py) | 日期、时点、日历和汇总决策 |
| [oilprice/ndrc.py](oilprice/ndrc.py) | 国家发改委公告确认 |
| [oilprice/pipeline.py](oilprice/pipeline.py) | 完整采集流程与本地价格查询 |
| [oilprice/discovery_pipeline.py](oilprice/discovery_pipeline.py)、[oilprice/fetch_pipeline.py](oilprice/fetch_pipeline.py) | 公告发现与下载 |
| [oilprice/parsers/](oilprice/parsers/) | 省份公告解析 |
| [oilprice/prices.py](oilprice/prices.py)、[oilprice/normalize/price_snapshot.py](oilprice/normalize/price_snapshot.py) | 价格构建、校验、合并和汇总 |
| [oilprice/regions.py](oilprice/regions.py) | 本地市县名称到价区的匹配 |
| [.github/workflows/daily-fetch.yml](.github/workflows/daily-fetch.yml) | 决策、采集、校验和提交数据 |
| [ops/github-runner/](ops/github-runner/) | Docker cron + runner 部署与 dispatch |

## CLI 使用

### 安装与帮助

建议使用 Python 3.12，在仓库根目录执行命令。完整采集需要浏览器和 OCR 依赖：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m oilprice.cli --help
python -m oilprice.cli extract --help
```

Windows 可用 `py -3.12 -m venv .venv` 创建环境，再执行 `.venv\Scripts\Activate.ps1`。仅做 JSON 校验、日历生成或读取本地价格时，可安装较轻的 `requirements-core.txt`。浏览器及 OCR 初次使用可能需要下载运行文件或模型。

### 完整采集与补采

```bash
# 按已有汇总跳过已完成省份，补采缺失省份
python -m oilprice.cli extract 2026-11-26 --timeout 90

# 强制重新采集全部配置省份
python -m oilprice.cli extract 2026-11-26 --force --timeout 90

# 强制重新采集陕西，或同时选择多个省份
python -m oilprice.cli extract 2026-11-26 --province-code 610000 --force --timeout 90
python -m oilprice.cli extract 2026-11-26 --province-code 610000,510000 --force --timeout 90

# 全局日志开关必须放在子命令前
python -m oilprice.cli --verbose extract 2026-11-26 --province-code 610000 --timeout 90
```

成功后更新对应日期的价格、汇总和公告索引，并按日期决定是否更新 `data/prices/latest.json`。`--force` 取消增量跳过，不会绕过日期、价区和价格退化校验，也不会删除其他省份已有数据。

CLI `extract` 本身不执行 workflow 的时点、D+5 和国家发改委 `skip` 决策，可用于直接维护历史日期；调用前应确认目标调价日期。不要把 CLI 的 `--force` 与人工 workflow 的 `date` 混为一谈。

| 参数 | 适用命令 | 含义 |
| --- | --- | --- |
| `--province-code` / `--provinceCode` | `discover`、`fetch`、`extract`、`price` | 六位省份代码，多个代码用英文逗号分隔 |
| `--force` | `discover`、`fetch`、`extract` | 忽略汇总中的增量跳过规则 |
| `--timeout` | `discover`、`fetch`、`extract` | 请求/浏览器超时秒数，默认 20；不是整个任务的总时限 |
| `--sources` | `discover`、`extract` | 来源配置路径，默认 `data/sources/provinces.json` |
| `--output` | `discover` | 自定义输出公告索引路径 |
| `--index` | `fetch`、`extract`、`price` | 自定义公告索引路径，默认按目标日期推导 |
| `--verbose` | 全局，置于子命令前 | 开启 DEBUG 日志 |

### 分步排障与重新构建

```bash
# 发现公告，写入索引
python -m oilprice.cli discover 2026-11-26 --province-code 610000 --force --timeout 90

# 按索引下载原始正文和附件
python -m oilprice.cli fetch 2026-11-26 --province-code 610000 --force --timeout 90

# 已有成功解析的 extracted_path 时，重新构建/合并价格文件
python -m oilprice.cli price 2026-11-26 --province-code 610000
```

`discover` 和 `fetch` 不会完成价格解析；`price` 只读取索引引用的已解析公告，不会对下载文件重新 OCR。首次采集或修改解析器后，应运行完整的 `extract`。没有单独的“仅解析”CLI 子命令。

### 查询市、县价格

`lookup-price` 查询本地已有快照，不访问在线 API。`--province` 使用来源配置中的 slug，`--adjustment-date` 使用快照日期：

```bash
python -m oilprice.cli lookup-price 武汉市 --province hubei --adjustment-date 2026-11-26
python -m oilprice.cli lookup-price 西安市 --province shaanxi --adjustment-date 2026-11-26 --product 92
python -m oilprice.cli lookup-price 汉台区 --parent 汉中市 --province shaanxi --adjustment-date 2026-11-26
```

多价区省份先匹配县/市名称，必要时用 `--parent` 指定所属市州，并检查排除规则。没有独立价区映射且快照仅有一个价区的省份，直接返回该价区，CLI 不会验证输入地名是否真实属于该省；它也不使用 `regions.json` 做全国模糊搜索。

输出含 `province_name`、`area`、`zone_code`、`zone_name` 和完整 `prices`。`--product` 可选 `89`、`92`、`95`、`0`，会额外返回单项 `price`，油品缺失时为 `null`。

**请显式传入省份和调价日期。** 当前 CLI 默认值为 `--province sichuan`、`--adjustment-date 2026-04-21`，不会自动跟随 `latest.json`；查询最新价格前应先读取价格指针。目标快照、省份或价区不存在时命令报错。

### 校验与测试

```bash
# 校验全部受控数据及跨文件约束
python -m oilprice.cli validate-json

# 指定受控文件或目录
python -m oilprice.cli validate-json data/prices/2026/2026-11-26.json

# 运行单元测试
python -m unittest discover -s tests -v
```

### 生成年份日历

先准备并核对 `data/holidays/{year}.json`，再运行：

```bash
python script/generate_calendar.py 2027

# 在临时目录预览结果，不覆盖正式日历
python script/generate_calendar.py 2027 --output-dir tmp/calendar-preview
```

脚本从仓库读取节假日并按 Schema 校验，不在线下载第三方数据。默认使用上一年日历最后一个调价日作为计算起点（2026 年有内置起点），也可用 `--anchor YYYY-MM-DD` 指定；`--today YYYY-MM-DD` 控制生成日期。

生成时保留输出目录中同年日历已保存的 `skip`、`ndrc_notice`、`result` 等元数据；若新计算结果会删除带有元数据的旧日期，则报错并保留原文件。年度文件和同目录的 `latest.json` 一起发布，失败时回滚。日历指针指向本次生成的年份，自动采集仍按触发年份读取年度文件。

## Docker cron + self-hosted runner

完整配置、凭据说明、迁移、回滚和 Compose 用法见 [部署文档](ops/github-runner/README.md)。快速入口：

```bash
cd ops/github-runner
cp .env.example .env
chmod 600 .env
# 编辑 .env，填写仓库、PAT 和首次注册所需的 runner token
bash github-runner.sh

docker logs -f oilprice-github-runner
```

`GITHUB_TOKEN` 是拥有目标仓库 Actions 读写权限的 PAT，用于检查状态和触发 workflow；`GH_RUNNER_TOKEN` 是首次注册 runner 的临时 token。已有持久化注册信息时无需重新注册。默认容器名为 `oilprice-github-runner`，数据目录为 `/docker/oilprice/github-runner`。

在 GitHub Actions 页面人工运行时：

- 两个输入均留空：按实际北京时间选择最近调价日，保留 D+5 限制，但不检查六个 cron 时点。
- 仅填写 `date`：维护指定历史调价日，绕过自动补抓期限和时点限制；仍遵守日历不调整、汇总完整等判断，不等于强制重抓。
- 仅填写 `triggered_at`：按传入北京时间走自动决策，主要供 cron 使用。
- 同时填写 `date` 与 `triggered_at`：报错。

## 数据来源

> Big thanks to 国家发改委和各省级发改委持续、公开、规范地发布成品油价格公告，为本项目的数据建设提供了可靠基础。

- 国家发改委
  - [国家发展改革委关于进一步完善成品油价格形成机制的通知](https://zfxxgk.ndrc.gov.cn/upload/images/202210/202210239453391.pdf)
- 各省级发改委（按 `province_code` 升序）
  - [北京市发展和改革委员会](https://fgw.beijing.gov.cn/gzdt/tztg/)
  - [天津市发展和改革委员会](https://fzgg.tj.gov.cn/xxfb/tzggx/)
  - [河北省发展和改革委员会](https://hbdrc.hebei.gov.cn/jhlm/jhgggs/)
  - [山西省发展和改革委员会](https://fgw.shanxi.gov.cn/tzgg/)
  - [内蒙古自治区发展和改革委员会](https://fgw.nmg.gov.cn/ywgz/jfgz/cpyjg/)
  - [辽宁省发展和改革委员会](https://fgw.ln.gov.cn/fgw/index/tzgg/index.shtml)
  - [吉林省发展和改革委员会](https://jldrc.jl.gov.cn/zl/zycpjg/)
  - [黑龙江省发展和改革委员会](https://drc.hlj.gov.cn/drc/c111450/common_zfxxgk_fgw.shtml?tab=zdgknr)
  - [上海市发展和改革委员会](https://fgw.sh.gov.cn/fgw_zxxxgk/index.html)
  - [江苏省发展和改革委员会](https://fzggw.jiangsu.gov.cn/col/col284/index.html)
  - [浙江省发展和改革委员会](https://fzggw.zj.gov.cn/col/col1632199/cpyjg/index.html)
  - [安徽省发展和改革委员会](https://fzggw.ah.gov.cn/ywdt/tzgg/index.html)
  - [福建省发展和改革委员会](https://fgw.fujian.gov.cn/zwgk/gsgg/)
  - [江西省发展和改革委员会](https://drc.jiangxi.gov.cn/jxsfzhggwyh/col/col14590/index.html)
  - [山东省发展和改革委员会](http://fgw.shandong.gov.cn/col/col91082/index.html)
  - [河南省发展和改革委员会](https://fgw.henan.gov.cn/xwzx/tzgg/cpydj/)
  - [湖北省发展和改革委员会](https://fgw.hubei.gov.cn/fbjd/zc/zcwj/)
  - [湖南省发展和改革委员会](https://fgw.hunan.gov.cn/fgw/jggb11/newxxgklist.html)
  - [广东省发展和改革委员会](https://drc.gd.gov.cn/ywgg/index.html)
  - [广西壮族自治区发展和改革委员会](http://fgw.gxzf.gov.cn/xwzx/xwfb/)
  - [海南省发展和改革委员会](https://plan.hainan.gov.cn/sfgw/gzdt/list3.shtml)
  - [重庆市发展和改革委员会](https://fzggw.cq.gov.cn/zwgk/zfxxgkml/jgxx/)
  - [四川省发展和改革委员会](https://fgw.sc.gov.cn/sfgw/tzgg/olist.shtml)
  - [贵州省发展和改革委员会](https://fgw.guizhou.gov.cn/fggz/tzgg/)
  - [云南省发展和改革委员会](https://yndrc.yn.gov.cn/html/zhengwugongkai/fadingzhudonggongkaineirong/jiageyushoufei/)
  - [西藏自治区发展和改革委员会](https://drc.xizang.gov.cn/fgdt/jggl/)
  - [陕西省发展和改革委员会](https://sndrc.shaanxi.gov.cn/sy/xwxx/gggg/)
  - [甘肃省发展和改革委员会](https://fzgg.gansu.gov.cn/fzgg/zfdj/list.shtml)
  - [青海省发展和改革委员会](http://fgw.qinghai.gov.cn/xwzx/tzgg/)
  - [宁夏回族自治区发展和改革委员会](https://fzggw.nx.gov.cn/tzgg/)
  - [新疆维吾尔自治区发展和改革委员会](https://xjdrc.xinjiang.gov.cn/xjfgw/c108396/common_list.shtml)

## 致谢

感谢 [bastengao/chinese-holidays-data](https://github.com/bastengao/chinese-holidays-data)。本项目 `data/holidays/{year}.json` 中节假日与调休工作日的数据结构借鉴了该项目。

## 推荐：市、县油价查询 API

如果希望直接通过 HTTP 查询具体市、县的油价，推荐我维护的 [chinese-common-api](https://github.com/luckkyboy/chinese-common-api)。它基于本项目的价格快照，结合地区到价区的映射，返回所查询地区适用的油价，适合网站、小程序、机器人等应用接入。

项目采用 TypeScript + Hono，支持 Cloudflare Workers 和 Node/Docker 部署。

**API 服务地址：[https://api.luckkyboy.workers.dev](https://api.luckkyboy.workers.dev)**

油价查询路径为 `/oil-price`，支持 GET 查询参数和 POST JSON：

```bash
# 查询城市
curl -G 'https://api.luckkyboy.workers.dev/oil-price' --data-urlencode 'query=北京'

# 查询县区，带省市前缀有助于减少同名歧义
curl -G 'https://api.luckkyboy.workers.dev/oil-price' --data-urlencode 'query=陕西汉中汉台'

curl 'https://api.luckkyboy.workers.dev/oil-price' \
  -H 'Content-Type: application/json' \
  -d '{"query":"陕西汉中汉台"}'
```

可以直接打开 [北京油价查询示例](https://api.luckkyboy.workers.dev/oil-price?query=%E5%8C%97%E4%BA%AC)：

```http
GET https://api.luckkyboy.workers.dev/oil-price?query=北京
```

返回结果示例（对应 `2026-11-26` 调价数据，实际价格和更新时间会随数据更新）：

```json
{
  "code": 200,
  "message": "获取成功！项目可以私有化部署，项目地址：https://github.com/luckkyboy/chinese-common-api",
  "data": {
    "region": "北京",
    "province_code": "110000",
    "zone_code": "default",
    "province_name": "北京市",
    "zone_name": "默认价区",
    "items": [
      {
        "code": "0",
        "name": "0#柴油",
        "price": "7.74"
      },
      {
        "code": "89",
        "name": "89#汽油",
        "price": "7.5"
      },
      {
        "code": "92",
        "name": "92#汽油",
        "price": "8.02"
      },
      {
        "code": "95",
        "name": "95#汽油",
        "price": "8.54"
      }
    ],
    "unit": "CNY/L",
    "currency": "CNY",
    "adjustment_date": "2026-11-26",
    "effective_from": "2026-11-27T00:00:00+08:00",
    "missing_products": [],
    "latest_updated_at": "2026-11-29T16:50:16+08:00"
  }
}
```

响应包含匹配地区、省份、价区、各油品价格、单位、调价日期、生效时间和缺失油品。API 的 `items` 是数组，其中 `price` 为字符串；本仓库快照的 `items` 则是以油品代码为键、数值价格为值的对象。

市县价格来自其所属价区；查询结果是否可用取决于地区映射和本项目对应快照的数据覆盖。API 有自身缓存刷新周期，不保证与每次仓库提交即时同步。

接口详情和部署方式请查看 [chinese-common-api README](https://github.com/luckkyboy/chinese-common-api#readme)。欢迎使用，也欢迎为两个项目提交 Issue 或 PR。
