# 制版消息

- 底稿 `folio` 需给 `folio`, `run`, `shards`, `early`, `late`。每个 `fragment` 带相同的底稿号与校准轮，以及注册表中的 `shard` 和 `slots`。行的字段为 `record`, `line`, `source`, `sigma`, `sense`。线名为 `early` 或 `late`，空槽记为 JSON `null`。
- `report` 需要 `folio`, `run` 和 `limits`（`ordinate`, `separation`）。有限精度输入以整数或整数分数传输，输出分数写成字符串。普通台用单线估值作初步判断。签字台有独立的 `attest` 复核入口，提交 `stamp`, `folio`, `run`, `digest`, `reviewer` 和矩阵键 `early`, `late`, `cross`。查询可带 `stamp` 读相同证据上的签字结果。
- `requisition` 接受课单，样例见 `fixtures/lesson-job.json`。`proof` 通过 `job` 查询。`permit` 接受 `job`, `product`（`register` 或 `overlay`）, `face`（`face` 或 `reverse`）, `clock`，可带签字号 `stamp`。已签的课单留存许可，重发可读回原许可。
- `expose` 传 `job`, 许可 `token`, `station`, `clock`，返回实际针位及片材序号。`manifest` 按曝光件的 `label` 读取针位记录。`pickup` 传 `job`, `teacher`, `clock`，返回领片 `claim`。`read` 传 `job`, `claim`, `fixture`（`jig` 或 `stage`），叠片台可选传整数 `shift` 平移。
- 供应记录 `enroll` 用 `lot`, `kind`（`card` 或 `film`）, `count`, `deadline`。`stock` 按 `clock` 查看现存、用掉和报废数量，`lot-history` 按 `lot` 查看序号去向。所有时钟为本课的正整数工作拍，与系统时区无关。

HTTP 对所有操作使用 `application/json`。请求内容错误会返回带错误码的 JSON，服务错误可据此与不合公差、缺件等业务状态区分。

`source` 通过 `folio`, `run`, `source` 查看同源记录各在哪条线。`signed-proof` 根据 `job` 比对原许可及当前证据。印版可以在 `preview` 预览、由 `journey` 将 `label` 转为每次下针的步进指令，或由 `press-journal` 按闭合的工作拍区间 `first`、`last` 对账。整页领出后可用 `aperture` 在灯箱读指定格区间，字段为 `job`, `claim`, `low`, `high`。`compare-prints` 接受 `first`, `second` 两个 `read` 请求，对照实际透读。
