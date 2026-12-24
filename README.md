# 🐑 羊毛情报局 · Yangmao Deal Radar

免费福利情报站：收录 AI 会员、免费 API / Token、服务器、域名、正版软件、游戏与各类会员福利，**优先核实官方活动页**，按价值分级，并把绑卡、实名、自动续费等门槛说清楚。

[English README](README.en.md)

## 功能

- **六个专区**：今日新增、重磅福利、即将过期、永久免费、已领取、我的收藏
- **搜索与筛选**：关键词搜索、分类筛选、等级筛选，S 级优先展示
- **福利卡片**：产品、福利内容、原价、领取条件、截止时间与剩余倒计时、官方链接
- **风险标签**：是否绑卡 / 实名 / 自动续费 / 地区限制 / 仅新用户，未知一律标“待确认”，不默认写成不需要
- **核实状态**：已核实官方页的显示“官方领取”；未核实的显示“查看来源”，不冒充官方承诺
- **本地持久化**：收藏与已领取状态保存在浏览器 `localStorage`，刷新不丢失
- **手机适配**：卡片式布局，窄屏单列
- **数据工具**（Python 标准库，零依赖）：数据校验、Markdown 福利日报生成
- **自动抓取与核实流水线**：多源抓取（Epic 官方接口 / Hacker News / GitHub / RSS）、去重、S/A/B/C 初评、风险标签提取、官方域名核实，默认 dry-run 生成候选报告，见 [docs/pipeline.md](docs/pipeline.md)

## 分级标准

按价值、实用性、稀缺程度与领取难度分级：

| 等级 | 含义 |
| --- | --- |
| 🔴 S级 | 高价值会员、永久授权、大额算力、免费服务器 |
| 🟠 A级 | 高价值限免、付费软件、长期免费资源 |
| 🟢 B级 | 普通会员试用、小额积分、游戏礼包 |
| ⚪ C级 | 价值较低或领取门槛较高的福利 |

## 快速开始

直接双击打开 `index.html` 即可看到示例数据（内置 fallback）。
想读取真实的 `data/deals.json`，起一个本地服务器：

```bash
python3 -m http.server 8000
# 打开 http://localhost:8000
```

校验数据与生成日报：

```bash
python3 tools/validate.py data/deals.json
python3 tools/report.py data/deals.json            # 输出到终端
python3 tools/report.py data/deals.json -o report.md
python3 -m unittest discover -s tests -v           # 运行测试
```

自动抓取与核实流水线（默认 dry-run，只生成候选报告不动数据）：

```bash
python3 tools/pipeline.py                    # 抓取全部启用源，生成 candidates.json/.md
python3 tools/pipeline.py --source epic      # 只跑某个源
python3 tools/pipeline.py --offline-fixture  # 离线样例跑通全流程
python3 tools/pipeline.py --apply            # 合并已核实候选并归档过期条目
```

## 数据格式

见 [docs/data-format.md](docs/data-format.md) 与 `data/schema.json`。
仓库内的 `data/deals.json` 是**真实收录数据**（同步自羊毛情报局的每日收录，已移除个人状态）；标注「未核实」的条目来自第三方来源，领取前请以官方页面为准。双击打开 `index.html` 时看到的是内置示例 fallback。

## 安全边界

本项目只做信息整理：**不代付、不绑卡、不提交个人信息、不代注册/领取/开通任何福利**。
所有领取动作由用户在官方页面自行决定和操作。
收录时过滤钓鱼网站、仿冒域名、虚假优惠与来源不明的兑换码；官方领取链接必须是官方域名。

## 贡献

欢迎提交新福利、报告失效福利或改进代码，见 [CONTRIBUTING.md](CONTRIBUTING.md)。
提交福利时请附官方活动页链接，并如实填写风险标签（不确定填 `unknown`）。

## 路线图

- [x] 静态网页（六专区、筛选、收藏/已领取持久化）
- [x] 数据格式 + JSON Schema + 校验工具 + 日报生成
- [x] 自动抓取与官方页核实流水线（Epic 官方接口 / Hacker News / GitHub / RSS，含去重、初评、风险标签与官方域名核实）
- [ ] 更多来源与三语搜索（X / Reddit / 论坛 / 官网，中英日）
- [ ] 有效性巡检：24 小时截止提醒、失效自动归档（流水线 --apply 已支持过期归档）
- [x] 定时抓取与候选报告（GitHub Actions，每天北京时间 08:00/12:00/20:00 dry-run）
- [ ] 手动添加福利的表单界面

## 许可证

[MIT](LICENSE)
