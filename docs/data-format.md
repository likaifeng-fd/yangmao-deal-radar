# 数据格式

福利数据保存在 `data/deals.json`，结构为 `{ "version": 1, "updatedAt": "...", "deals": [...] }`。
机器可读的约束见 `data/schema.json`，提交前请运行 `python3 tools/validate.py data/deals.json`。

## 字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 唯一标识，小写字母、数字与连字符，如 `devin-chatgpt-2026` |
| `product` | string | 产品名称 |
| `benefit` | string | 福利内容，写清额度/时长 |
| `originalPrice` | string | 原价或等值说明，不确定时写“以官方页为准” |
| `category` | enum | `ai-membership` / `api-credits` / `servers` / `domains` / `software` / `games` / `memberships` / `other` |
| `tier` | enum | `S` / `A` / `B` / `C`，分级标准见 README |
| `claimUrl` | string | 领取链接；已核实条目必须是官方域名 |
| `sourceUrl` | string | 信息来源链接 |
| `verificationStatus` | enum | `verified`（已核实官方页）/ `unverified`（未核实，界面显示“查看来源”） |
| `discoveredAt` | string | 收录日期，`YYYY-MM-DD` |
| `expiresAt` | string \| null | 截止时间，ISO 8601 带时区；无公布截止日填 `null` |
| `permanent` | boolean | 是否长期/永久免费档 |
| `conditions` | string | 领取条件 |
| `risks` | object | 风险/资格标签，见下 |
| `sample` | boolean | 可选，示例数据标记 |

## risks 风险标签

五个键都必须填写，取值 `yes` / `no` / `unknown`。**不确定就填 `unknown`（界面显示“待确认”），不要默认填 `no`。**

- `cardRequired`：是否需要绑卡
- `realNameRequired`：是否需要实名认证
- `autoRenew`：是否会自动续费
- `regionRestriction`：是否有地区限制
- `newUserOnly`：是否仅限新用户

## 收录原则

- 优先核实官方活动页；官方页无法确认的标 `unverified`，不要把第三方说法写成官方承诺。
- 不收录钓鱼站、仿冒域名、要求提交账号密码、付费购买卡密或来源不明的兑换码。
- 同一活动跨语言/跨来源只保留一条（校验工具按 `id` 与“产品+领取链接”查重）。
- 已失效条目应移除或在日报中归档说明，不要让过期信息冒充当前有效。
