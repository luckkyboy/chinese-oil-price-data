# chinese-oil-price-data

提供中国成品油调价日历、各省零售价格与价区结构化数据的静态数据仓库。

> [!NOTE]
> 近来油价的变化牵动人心，而其他第三方数据更新延迟很大，因而有了这个项目。每个成品油调价日对应一份价格数据json文件。调价日北京时间16:30开始检查公告，随后根据各省的数据更新情况增量更新价格数据json文件。

## 数据说明

| 项目           | json                               |
|:-------------|:-------------------------------------|
| 中国油价调价日数据指针  | data/calendar/latest.json      |
| 中国油价调价日数据      | data/calendar/{year}.json      |
| 中国油价数据指针        | data/prices/latest.json        |
| 中国油价数据            | data/prices/{year}/{date}.json |
| 中国行政区划对应分区数据   | data/regions/regions.json      |
| 中国油价分区数据          | data/regions/{province}.json   |
| 各省发改委地址            | data/sources/provinces.json    |

Workflow 的 decide 阶段会在需要拉取价格且调价日缺少 `skip` 字段时，检查[国家发改委新闻发布栏目](https://www.ndrc.gov.cn/xwdt/xwfb/)中对应日期的成品油价格公告，并将结果写入、提交到 `data/calendar/{year}.json`。标题包含“不作调整”时写入 `skip=true`，跳过价格抓取，reason 为 `ndrc_no_price_adjustment`；确认需要调整时写入 `skip=false`，继续抓取。后续定时运行或手动指定该日期均使用已保存的结果，不再查询发改委。字段缺省表示尚未确认；公告尚未找到时暂缓抓取，后续运行重试，不回写 `skip`。查询失败时 decide 报错，价格抓取不会启动。

确认公告后，`skip` 与 `ndrc_notice` 一起回写；`ndrc_notice.title` 保存公告标题，`ndrc_notice.url` 保存公告链接。历史上手动标记的 `skip` 可以不带公告信息，后续运行仍直接使用已保存的判断。

定时运行按 Docker 传入的北京时间 `triggered_at`（`yyyy-MM-dd HH:mm:ss`）选择最近的调价日，并兼顾跨年窗口；手动指定日期时按该日期的年份读取日历。调价日当天在16:30、17:30、19:00、21:00、23:30检查公告；仍有缺失省份时，之后第1至第5天每天11:00、19:00补抓，补齐后跳过。例如12日调价，最后一个自动补抓时点是17日19:00，18日起停止；手动指定日期仍可恢复抓取。没有有效汇总时执行全量抓取，已有有效汇总时只抓缺失省份。

自动决策直接使用传入北京时间的年份读取 `data/calendar/{year}.json`，从中选择不晚于触发日期的最近一个调价日，不读取 `data/calendar/latest.json`。每年1月1日至5日额外读取上一年日历，以处理跨年补抓；当前年份日历缺失时报错。`latest.json` 作为对外数据指针，由日历生成脚本维护。

GitHub Actions 自带 cron 已移除，改由 [self-hosted runner 容器内的 cron](ops/github-runner/README.md) 使用 `Asia/Shanghai` 时区，每天11:00、16:30、17:30、19:00、21:00、23:30调用 `workflow_dispatch`。工作流根据传入的日期和时分判断是否运行，允许该分钟内任意秒数；即使Runner排队跨日，也不改变原始触发时间的判断。摘要同时记录传入北京时间、实际决策北京时间和跳过原因。人工运行可留空 `triggered_at` 保留原有行为；不能同时填写 `date` 和 `triggered_at`。发改委同一天的新闻跨页时，会继续扫描并核对公告是否冲突。

重新生成年度日历时，按日期保留已有 `skip`、`ndrc_notice`、`result` 等元数据。如果新的日期计算会删除带有这些信息的旧调价日，脚本会报错并保留原文件，需要先核对日期变化。

年度日历生成脚本读取仓库内的 `data/holidays/{year}.json`，按 `schema/holidays.schema.json` 校验节假日与调休数据，不再下载第三方节假日文件。生成日历的 `sources` 会包含该文件中的来源信息；默认使用上一年日历的最后一个调价日作为计算起点。

生成年度日历时同步更新输出目录中的 `latest.json`：`year` 为本次生成的年份，`path` 为 `/data/calendar/{year}.json`，`updated_at` 与年度日历的 `generated_at` 一致。两个文件作为同一批次写入，写入失败时回滚；使用 `--output-dir` 时指针也写入指定目录。

```bash
python script/generate_calendar.py 2027
```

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

## 本地测试

### 安装依赖

项目使用 Python 3.12。建议在虚拟环境中安装完整抓取依赖：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Windows PowerShell 激活命令为：

```powershell
.venv\Scripts\Activate.ps1
```

### 抓取并生成价格数据

`extract` 是日常使用的完整命令，会在同一个 CloakBrowser 会话中依次执行公告发现、页面及附件下载、内容解析和价格文件生成。

```bash
# 强制重新抓取指定调价日的全部省份；政府站点较慢时建议使用 90 秒超时
python -m oilprice.cli extract 2026-07-31 --force --timeout 90

# 仅重试尚未完成的省份
python -m oilprice.cli extract 2026-07-31 --timeout 90

# 只抓取一个或多个省份（多个代码用逗号分隔）
python -m oilprice.cli extract 2026-07-31 --province-code 420000 --force --timeout 90
python -m oilprice.cli extract 2026-07-31 --province-code 420000,540000 --force --timeout 90
```

生成结果位于：

```text
data/prices/2026/2026-07-31.json
data/prices/2026/2026-07-31.summary.json
data/prices/latest.json
```

### 运行产物与兼容性

采集过程中的总索引仍位于 `tmp/notices/{date}/index.json`。每次完整采集会在
`tmp/notices/{date}/runs/` 下创建独立运行目录；下载、提取及 OCR 产物也使用独立目录。
索引中的 `raw_path`、`extracted_path` 和附件路径是定位文件的依据。发布失败时保留旧索引
及其引用的文件，新产生的目录保留供排障，不会自动删除。

新发现的公告 ID 使用省份标识和完整 URL 的哈希，避免不同 URL 的标点或长路径导致冲突。
已有 ID 和文件路径仍可读取；重新采集成功后，才会更新相应省份的索引与价格来源信息。

价格候选逐省校验。某省抓取、解析或价区校验失败时，其他成功省份仍可发布；部分备用栏目失败但已有有效公告时继续处理。索引中的 `status` 和 `errors` 记录本轮结果；如果所有目标省份均失败，命令以失败状态结束，并保留已有价格和索引。对同一天的重新采集，如果结果缺少此前已发布的商品价格，会拒绝替换该省完整结果及其来源信息；这不会要求实际不销售的油号必须存在。

OCR 由完整采集命令在实际需要时初始化，并在当前进程复用，workflow 不再另启进程预热。浏览器请求响应读取后及时释放。HTTP 附件下载的响应头、正文和重定向共享总时限，持续缓慢传输也会中止；操作系统的同步 DNS 解析仍由系统控制，解析返回后检查剩余时间。

只有月日的公告线索可以用于发现候选；价格发布需要完整日期证据。
解析器会区分售价与调价幅度，表格中的冲突价格会报错，无法确认的价格不作猜测。

### 校验与测试

```bash
# 校验 data/ 和 schema/ 下受控 JSON 的 Schema 及跨文件约束
python -m oilprice.cli validate-json

# 运行完整单元测试
python -m unittest discover -s tests -v
```

### 分步调试

通常直接使用 `extract` 即可。需要定位问题时，可单独执行公告发现、原始文件下载，或根据已经解析的公告重建价格文件：

```bash
python -m oilprice.cli discover 2026-07-31 --force --timeout 90
python -m oilprice.cli fetch 2026-07-31 --force --timeout 90
python -m oilprice.cli price 2026-07-31
```

### 查询价格

```bash
python -m oilprice.cli lookup-price 武汉市 --province hubei --adjustment-date 2026-07-31
python -m oilprice.cli lookup-price 武汉市 --province hubei --adjustment-date 2026-07-31 --product 92
```

## 致谢

感谢 [bastengao/chinese-holidays-data](https://github.com/bastengao/chinese-holidays-data)。本项目 `data/holidays/{year}.json` 中节假日与调休工作日的数据结构借鉴了该项目。
