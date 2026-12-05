# 溪桥社区跑会分段计时

路线员交门表，裁判开场和维护赛钟，门岗保存实际过门。计时员核齐裁判记录后签分，终点员凭全线正式分段交完赛件。选手和赛后核对员可按原号查件。停表和裁判交接中断期间，门岗照常记实过门。

## 运行

使用 Python 3.11 标准库。从项目根目录执行完整回归和固定时钟 HTTP 演示。回归入口由运行环境提供。回归与演示各自启动两个回环 HTTP 服务，使用自动清理的临时 SQLite 文件。

```sh
python3 -B check_project.py
python3 -B -m examples.http_day
```

手工运行时，先在仓库外建立工作目录，再在两个终端启动服务。两端都使用同一主机的整数秒钟。重开时指向原来的数据库路径。

```sh
python3 -B -m race.timing_http --db /tmp/xiqiao-training-timing.sqlite --port 8765
python3 -B -m race.referee_http --db /tmp/xiqiao-training-referee.sqlite --port 8766
```

## 计时端 API

写入使用 `Content-Type: application/json`，读取用查询参数。字符串标识须非空、可打印且无首尾空白。声明的字段须全部提供。成功和合法待核均返回 HTTP 200，错误返回含 `error` 的 JSON 对象。下列编号在所属数据库、记录类型或场次内使用。

| 调用 | 字段 | 结果 |
| --- | --- | --- |
| `POST /initialize` | `{}` | `added_courses` 列出此次补录的示例号。占用同号的用户路线、已有场次及业务记录保留。 |
| `POST /courses` | `course_id, gates` | 保存由至少两个唯一门号组成的字符串数组，返回带位置的门表。 |
| `POST /meetings` | `meeting_id, course_id` | 返回 `status=open`、冻结门表与 `opening_tick`。将返回的场次号和起点交给裁判。 |
| `GET /meetings` | `meeting_id` | 原开场记录及门表。 |
| `POST /entries` | `meeting_id, runner_id` | `entry_id` 及原登记。同场同选手复领。 |
| `POST /crossings` | `meeting_id, entry_id, request_id, gate_id` | `crossing_id`、实际 `second`、门及位置。请求号按场次作用。同参复领，改门或改参跑号冲突。 |
| `GET /crossings` | `meeting_id, entry_id` | 按冻结门序读原过门执，可在待核时读取。 |
| `POST /clock/notices` | 裁判输出的单条动作对象 | 核收并返回原事实。 |
| `POST /clock/coverage` | 裁判输出的截止依据对象 | 核收并返回原依据。 |
| `POST /splits` | `meeting_id, entry_id, from_gate, to_gate` | 查询相邻门对，核齐时固定首签。返回 `status, seconds, signoff_id, crossing_ids` 和使用的裁判截止及动作号。 |
| `GET /splits` | `signoff_id` | 按正式签分号读原签分。 |
| `POST /finishes` | `meeting_id, entry_id` | 待核返回 `status=pending` 和空 `finish_id`。齐备时返回 `status=finished`、完赛号、冻结门序、原过门号及有序签分明细。 |
| `GET /finishes` | `finish_id` | 按原完赛号读固定件。 |
| `POST /shift-records` | `meeting_id, request_id` | 试用场首签或同参复领欠交单，返回已签、实收、欠交三栏原件；共同截点证据不足返 202。详见 SHIFT_RECORDS.md。 |
| `GET /shift-records` | `meeting_id, request_id` | 按已签请求号读原欠交单，不触发跨端交接。 |

门对必须正向相邻。两笔过门或裁判依据欠缺时，分段返回 `pending`，`seconds` 和 `signoff_id` 为 `null`。已有过门号仍返回。相同实过秒形成空区间，净时确定为零。`signed` 状态的 `seconds=0` 是正式成绩。完赛入口用同一签分规则，并保留已具备签分条件的分段。原号查询返回存档。

非法门表、字段和门对返回 400。未知路线、场次、参跑、签分号和完赛号返回 404。跳门、已经走完全线后再报新门、时钟状态冲突、受理秒倒退以及同号异参返回 409。报错的过门不产生原执或推进位置。

## 裁判 API 和两端交接

| 调用 | 字段 | 结果 |
| --- | --- | --- |
| `POST /clock/meetings` | `meeting_id, opening_tick`，试用场另传布尔 `shift_records` | 登记开场响应中的共享起点；试用场应答另带 `shift_records: true`。同参可重送，起点或试用选项冲突返回 409。 |
| `GET /clock/meetings` | `meeting_id` | 读已登记开场；试用场应答另带 `shift_records: true`，普通场沿用原格式。 |
| `POST /clock/actions` | `meeting_id, request_id, kind` | 返原动作及生效秒。`kind` 为 `stop` 或 `resume`。同场同请求号同参复领。 |
| `GET /clock/notices` | `meeting_id` | 返回正式动作对象数组，每条有 `meeting_id, action_id, kind, second`。 |
| `POST /clock/coverage` | `meeting_id, through` | 返回 `meeting_id, through, prefix_count`，承诺 `through` 之前的动作恰为动作号从 1 到 `prefix_count` 的前缀。试用场的每份应答同时存档为可补送原件。 |
| `GET /clock/coverage` | `meeting_id` | 试用场返回按 `through` 升序的已签截止依据原件数组；普通场为空数组。 |

开场时先取计时端冻结起点，再登记裁判侧。裁判动作号是场次内受理顺序。第一笔必须停表，生效的整数秒不倒退，同秒动作仍有独立原号。裁判只能确认已到的秒界，承诺后也不得受理生效在该秒界之前的新动作。恰在秒界生效的动作可以随后受理。交接方逐条把动作对象和裁判返回的截止依据发往计时端，可扣留、乱序转交或重送。两个服务各自持久化，请在可信本机使用交接入口。计时进程用环境变量 `POINTWISE_REFEREE_URL` 定位裁判服务，欠交单的跨端办理见 SHIFT_RECORDS.md。

核定出段秒 `b` 时，让裁判确认到 `b`，并交接其动作前缀。迟到通知涉及的生效秒晚于或等于 `b` 时可以排除。更宽的截止依据也可使用，计时端在连续实收动作到达该段终点时可确定前面的事实。更宽依据里如果仍有无法定位到终点之后的缺件，可向裁判申请 `b` 的精确截止，无须等候终点后的通知。重复传递同一对象不会更改先前记录。计时员用实过秒差扣除 `[a,b)` 中正式停表秒数。仍在停表且依据齐备时，扣到 `b`。例如 10 秒入段、12 秒停、18 秒复、20 秒出段，正式签 4 秒。先送复表时保留两个实过执，补齐之前无正式成绩或完赛号。

`examples/http_day.py` 提供逐条 HTTP 调用。它在固定赛钟下走完上述乱序、核齐、签分和按完赛号查件的链路。
