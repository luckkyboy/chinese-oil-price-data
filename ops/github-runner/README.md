# 北京时间 cron + GitHub self-hosted runner

一个 Docker 容器同时运行 cron 和 self-hosted runner：cron 按北京时间调用 GitHub `workflow_dispatch`；GitHub 的 `decide` 判断是否采集，任务由本容器的 `[self-hosted, oilprice]` runner 执行。GitHub 自带 `schedule` 已移除。

## 一键启动

先将本次 workflow 和 Python 修改推送到 GitHub 默认分支，并确保目标分支也包含修改。GitHub 默认分支必须包含支持 `workflow_dispatch` 的工作流。

在服务器上拉取仓库，进入目录并配置环境：

```bash
cd ops/github-runner
cp .env.example .env
chmod 600 .env
vi .env
```

`.env` 中有两种不同用途的凭据：

| 配置 | 用途 |
| --- | --- |
| `GITHUB_TOKEN` | fine-grained PAT，只选择目标仓库并授予 **Actions: Read and write**，用于长期调用 dispatch API |
| `GH_RUNNER_TOKEN` | 仓库 Settings → Actions → Runners → New self-hosted runner 获取的临时注册 token，仅首次注册需要 |

核对 `GITHUB_REPOSITORY` 和 `GITHUB_REF`（默认 `main`，其他分支需修改）。API 权限依据 [GitHub 官方说明](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)。`.env` 已被 Git 和 Docker 构建上下文排除。

配置好后，使用原脚本一条命令构建并启动唯一的容器：

```bash
bash github-runner.sh
```

脚本自动读取同目录 `.env`，默认同时启用 cron 和 runner。首次注册可在 `.env` 填写 `GH_RUNNER_TOKEN`，也可执行 `bash github-runner.sh <注册 token>`；已有 `actions-runner/.runner` 时无需再次提供注册 token。脚本先检查配置并构建镜像，再将旧容器改名保留并停止，启动新容器。默认等待最多 300 秒，要求新容器没有退出或重启、runner 和 cron 进程存活，且本次容器日志出现 `Listening for Jobs`，才报告成功并删除旧容器。可在 `.env` 设置 `STARTUP_TIMEOUT=600` 延长首次初始化等待时间。更新已有容器前请等当前采集任务结束。

创建失败或启动检查失败时，脚本先移除新容器，再将旧容器恢复原名并启动，命令返回失败状态。如果无法确认新容器已移除，会保留旧容器并停止自动回滚，避免两个 runner 共用数据目录；请按错误信息人工处理。首次安装没有旧容器可恢复。回滚恢复的是旧容器和镜像，不会回滚共享数据目录中的文件变更。启动检查确认本次已连接并有存活进程，不代表持续在线监控。

容器启动不再执行 `pip install --upgrade`；首次使用系统自带的 venv/ensurepip 创建环境，后续直接复用。采集 workflow 自身安装依赖的步骤仍保留。上述自动回滚由 `github-runner.sh` 提供，直接使用 Compose 不会执行该回滚流程。

也可使用 Compose，二选一管理同一个容器：

```bash
docker compose up -d --build
```

首次构建会下载现有 runner 镜像的浏览器、OCR 依赖和模型，耗时较长。容器重启会复用持久化目录；`restart: unless-stopped` 使其在 Docker 服务启动后恢复。服务器需持续开机、同步系统时钟，并允许访问 GitHub。

## 迁移已有 runner

沿用原来的容器名 `oilprice-github-runner` 和数据目录 `/docker/oilprice/github-runner`。如果旧容器由 `github-runner.sh` 创建，请先等正在运行的任务结束，再执行：

```bash
docker stop oilprice-github-runner
docker rm oilprice-github-runner
docker compose up -d --build
```

以上操作保留宿主机数据目录。若原来使用了其他目录，在 `.env` 中修改 `RUNNER_DATA_DIR`。已有注册信息时 `GH_RUNNER_TOKEN` 可以留空；清空注册目录后需重新获取。不要让多个容器共用同一 runner 数据目录，也不要同时保留其他 cron 调度实例。

持久化目录挂载到 `/runner-data`，包含：

- `actions-runner`：runner 二进制和注册信息。
- `_work`：工作目录。
- `home`、`venv`：缓存和 Python 环境。
- `binary`：CloakBrowser 与 PaddleOCR 模型。

## 北京时间和运行规则

镜像安装 `tzdata`，将 `TZ`、`/etc/localtime` 和 `/etc/timezone` 都设为 `Asia/Shanghai`。cron 和 runner 使用北京时间，与宿主机显示的时区无关。

| 每日触发时点（北京） | 调价日当天 | 最近调价日 D+1～D+5 |
| --- | --- | --- |
| 11:00 | 跳过 | 检查并补抓 |
| 16:30 | 检查并抓取 | 跳过 |
| 17:30 | 检查并抓取 | 跳过 |
| 19:00 | 检查并抓取 | 检查并补抓 |
| 21:00 | 检查并抓取 | 跳过 |
| 23:30 | 检查并抓取 | 跳过 |

cron 发送请求时读取当前北京时间，格式如下：

```json
{"ref":"main","inputs":{"triggered_at":"2026-11-27 11:00:01"}}
```

Python 使用传入日期的年份读取 `data/calendar/{year}.json`，选择不晚于该日期的最近调价日。1 月 1～5 日额外兼顾上一年日历，以处理跨年补抓。当前年份日历缺失或内容错误会报错；没有已到期调价日、超过 D+5、时点不符、无需调价或数据完整时，沿用现有原因跳过。

时点匹配到分钟，允许秒数 00～59：上例符合 2026-11-26 的 D+1、11:00 补抓，11:01 则不符合。runner 排队到稍后甚至跨日启动，也使用原始触发时间判断。没有有效汇总时全量抓取，有缺失省份时只补抓缺失省份；公告确认和日历回写逻辑保留。

人工运行可不填 `triggered_at`，沿用原有逻辑；显式 `date` 可以恢复历史日期。`date` 和 `triggered_at` 同时填写会报错。工作流摘要记录传入的北京时间、实际决策北京时间和跳过原因。

## 日志、检查和升级

```bash
# 验证北京时间及六个 cron 时点，不会发出请求
docker compose exec runner date '+%Y-%m-%d %H:%M:%S %Z'
docker compose exec runner cat /etc/cron.d/oilprice-workflow

# 查看启动、runner 和 dispatch 日志
docker compose logs -f --tail=100

# 更新代码后重建
docker compose up -d --build

# 更换 .env 中的 token 后重新创建
docker compose up -d --force-recreate

# 停止（保留宿主机数据）
docker compose down
```

cron 的最小环境不直接继承容器配置。启动时只将 dispatch 必需的配置写入 `/run/oilprice-cron/environment.json`，目录权限 0700、文件权限 0600，由 root cron 读取，token 不写入镜像或日志。runner 继续使用非 root 用户。cron 或 runner 任一进程退出时，入口脚本会停止另一进程并退出，交由 Docker 重启；容器停止时会终止两者。

每次触发前，cron 查询该 workflow 在所有分支上的 `in_progress`、`queued`、`requested`、`waiting`、`pending` 状态。发现任何未完成任务就记录 `workflow_busy` 并跳过本次触发，不等待、不补排队。检查失败则不发送 dispatch；状态查询的网络错误、HTTP 429 和部分 5xx 最多尝试 3 次。容器内使用非阻塞文件锁避免两个 cron 调用同时检查和发送。

dispatch POST 只发送一次；超时或服务端错误时不自动重发，因为 GitHub 可能已经接受请求。workflow 保留跨分支统一的 concurrency 保护，确保同一 workflow 不会同时执行多个运行，不启用 `queue: max`。检查与发送是两个 API 操作，人工触发或其他调度实例恰好在两者之间提交时仍有竞争窗口，GitHub 自身可能产生 pending；请仅部署一个 cron 实例。API 接受请求不代表采集成功，结果请查看 Actions。容器停机或忙碌跳过的时点不会补发，PAT 到期需更换。

## 仅运行 runner

`github-runner.sh` 默认同时启动 cron 和 runner；如需只运行 runner，在 `.env` 中设置 `ENABLE_WORKFLOW_CRON=false` 后重新运行脚本。Compose 的配置固定启用 cron。不要交替使用两种方式接管同名容器；脚本创建的容器用 `docker logs -f oilprice-github-runner` 查看日志、用 `docker stop oilprice-github-runner` 停止。

`.env` 同时供 Bash 脚本使用，请使用普通 `KEY=value` 写法，包含空格的值加引号；只加载自己维护的可信文件。
