# 贡献指南

感谢你愿意帮忙维护羊毛情报局！

## 提交新福利

1. 先确认官方活动页仍然有效，记下截止时间与领取条件。
2. 在 `data/deals.json` 里按 [docs/data-format.md](docs/data-format.md) 添加一条记录：
   - `claimUrl` 必须是官方域名；无法核实官方页的，`verificationStatus` 填 `unverified`。
   - 风险标签（绑卡/实名/自动续费/地区/新用户）不确定就填 `unknown`，不要猜 `no`。
   - 同一活动不要重复收录。
3. 运行校验：`python3 tools/validate.py data/deals.json`
4. 提 PR 时说明来源与核实情况。

不收录：钓鱼站、仿冒域名、要求提交账号密码的页面、付费购买的卡密、来源不明的兑换码。

## 报告失效福利

开一个 Issue（用“报告失效福利”模板），附上条目 id 与你核实到的情况（官方页已下线/已截止/条件变化）。

## 代码贡献

- 前端是原生 HTML/CSS/JS，无构建步骤；Python 工具只用标准库。
- 改工具逻辑请同步补测试，并确保通过：
  `python3 -m unittest discover -s tests -v`
- 安全边界不可突破：项目不代付、不绑卡、不提交个人信息、不代注册/领取。

## 行为准则

见 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
