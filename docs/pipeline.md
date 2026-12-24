# 自动抓取与核实流水线

`tools/pipeline.py` 把「搜索 → 核实 → 分级 → 收录」做成可重复运行的流水线，
Python 标准库零依赖。**安全边界：只抓取公开信息，不登录、不提交表单、
不领取、不代付、不绑卡。** 领取永远由用户在官方页面自行操作。

## 架构与数据流

```
config/sources.json          信息源配置（可开关）
        │
        ▼
fetch      按源抓取公开 API / RSS（超时、UA、失败跳过并报告，不崩溃）
        │
        ▼
parse      Epic / Hacker News / GitHub / RSS → 统一候选结构
        │
        ▼
normalize  URL 归一化（去 utm_* 等 tracking 参数、去 fragment、统一大小写）
dedupe     与 data/deals.json 及本轮候选内部去重（URL + 标题）
        │
        ▼
grade      关键词与价值信号启发式初评 S/A/B/C + 分数 + 依据
risks      提取绑卡/实名/自动续费/地区/新用户线索，未知标 unknown（待确认）
        │
        ▼
verify     轻量核实：HTTP 状态、最终域名、页面 free/免费关键词
        │
        ▼
report     candidates.json + candidates.md（默认 dry-run，不动数据文件）
apply      --apply 才合并已核实候选进 data/deals.json 并归档过期条目
```

## 信息源

见 `config/sources.json`，每个源有 `name/type/url/queries/enabled/official/
category/official_domains` 字段：

| 源 | 类型 | 官方 | 说明 |
| --- | --- | --- | --- |
| `epic-free-games` | epic | ✅ | Epic 官方免费游戏接口（zh-CN/CN），只收当前免费的游戏 |
| `hacker-news` | hackernews | ❌ | HN Algolia 搜索（free tier / free credits 等关键词） |
| `github-search` | github | ❌ | GitHub 仓库搜索（topic:free-tier 等，未认证有限流） |
| `hn-rss` | rss | ❌ | Hacker News RSS |
| `reddit-freebies` | rss | ❌ | Reddit r/Freebies RSS，默认关闭（常被限流/拦截） |

### 加新源

1. 在 `config/sources.json` 加一条：选已有 `type`（epic/hackernews/
   github/rss）即可复用解析器；RSS 源只要填 URL。
2. 官方源必须如实标 `official: true` 并填写 `official_domains`
   （核实时校验最终域名）；第三方源保持 `false`。
3. 新的 API 形态需要新解析器：在 `tools/pipeline.py` 写
   `parse_<type>(payload, source)` 返回统一候选结构，注册进 `PARSERS`，
   并在 `tests/fixtures/` 加一份最小样例 + 测试。

## 核实规则

- 只有 `official: true` 的源**才可能**核实通过；第三方源一律
  `verified=false`，理由写明「需人工打开官方页确认」。
- 官方源还需同时满足：HTTP 状态 < 400、重定向后的最终域名属于
  `official_domains`（含子域名）、页面文本含 free/免费等关键词。
- 核实失败**不删除**候选，只降级标注并写明原因（防钓鱼/仿冒域名：
  最终域名不是官方域名会明确标出）。

## 分级启发式

基础分 + 官方源加成 + 信号词（免费服务器/永久授权/开源额度/免费额度/
长期免费层/限时免费/试用/折扣扣分）+ 金额信号（$100+、$20+）+
GitHub 热度。阈值：≥70 S、≥50 A、≥30 B、其余 C。每条候选都带
`score_reasons` 说明依据。

风险标签从标题/摘要提取线索（如 "no credit card" → 绑卡:否；
"auto-renews" → 自动续费:是），**没有线索一律 unknown（待确认）**，
绝不默认写成不需要。

## 用法

```bash
python3 tools/pipeline.py --help
python3 tools/pipeline.py                      # dry-run，生成 candidates.json/.md
python3 tools/pipeline.py --source epic        # 只跑某个源
python3 tools/pipeline.py --offline-fixture    # 离线用 tests/fixtures 样例跑通
python3 tools/pipeline.py --apply              # 合并已核实候选 + 归档过期
python3 tools/pipeline.py --apply --min-score 70   # 额外合并高分未核实候选（慎用）
```

`--apply` 合并前会用现有校验逻辑（`tools/validate.py`）校验整份数据，
校验不过不写文件；已过期且非永久的条目自动归档移除并在报告中说明。

GitHub Actions（`.github/workflows/pipeline.yml`）每天北京时间
08:00/12:00/20:00 定时 dry-run 并把报告存为 artifact，**不自动提交
未核实数据到 main**；改成自动合并已核实条目的方法写在该文件注释里。

## 局限

- 分级与风险标签是**关键词初评**，会误判，必须人工复核官方页后再收录。
- 第三方源（HN/GitHub/RSS）默认未核实，标题党、过期帖、仿冒链接都可能混入；
  流水线只负责把候选排好序、标清状态，不替人做判断。
- 轻量核实只看状态码/域名/关键词，不执行 JS、不登录，SPA 页面可能核实失败；
  Epic 商店页等站点会对机器人返回 403，此时官方候选也会被降级为未核实
  并写明原因，需人工打开确认（2026-12-24 实测如此）。
- 关键词搜索噪声大，无任何福利信号的候选会被过滤并在报告中列出。
- GitHub 搜索未认证有速率限制；Reddit 等源可能拦截抓取，失败会在报告中如实列出。
- 候选的截止时间只有 Epic 等结构化源提供，其余需人工补全。
