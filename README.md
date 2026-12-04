# 🔍 A股简易选股器

一个**零依赖、免 key、一条命令跑起来**的本地小工具：全市场约 5800 只 A 股一次扫完，
按涨幅、换手、量比、成交额等条件即时筛选，结果一屏看完。

![Python](https://img.shields.io/badge/Python-3.8+-blue) ![License](https://img.shields.io/badge/License-MIT-green) ![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)

## 功能

- **全市场扫描**：东方财富行情接口分页拉取沪深 A 股全市场快照（约 5800 只），本地完成筛选
- **多条件组合**：涨幅区间、换手率下限、量比下限、成交额下限、股价上限、关键词（名称 / 代码）
- **排除 ST**：默认勾选，一键剔除 ST 股
- **筛选示例**：内置「放量突破」「涨停强势」「低位放量」三组常用条件组合，点一下自动填表筛选（仅为条件示例）
- **结果概览**：匹配总数、全市场扫描数、扫描耗时、数据时间一目了然；结果按涨幅排序，最多显示 300 只
- **快照缓存**：全市场快照缓存 60 秒，连续换条件筛选不用重复扫描

## 快速开始

```bash
git clone https://github.com/xigpz/ashare-screener.git
cd ashare-screener
python3 app.py
```

浏览器打开 http://127.0.0.1:8768 即可。就这么简单——**不需要 pip install 任何东西**，只用 Python 标准库。

可选参数：`python3 app.py --port 9000` 换端口。

## 数据来源

| 数据 | 来源 |
|---|---|
| 全市场行情快照 | 东方财富公开接口 |

均为公开接口，免注册、免 key。全市场快照缓存 60 秒，避免频繁请求；
单页拉取失败会自动重试，仍失败时页面会标注结果不完整，不会假装数据齐全。

## 接口

```
GET /api/screen?min_pct=3&max_pct=7&min_vol_ratio=1.5&min_turnover=3&exclude_st=1
```

可选参数：`min_pct`、`max_pct`、`min_turnover`、`min_vol_ratio`、`min_amount_yi`（成交额下限，单位亿）、`max_price`、`exclude_st`（默认 1）、`keyword`。

## 项目结构

```
ashare-screener/
├── app.py            # 后端：全市场扫描 + 条件筛选 + 静态服务（仅标准库）
├── static/
│   └── index.html    # 前端单页（原生 JS，无框架）
├── LICENSE
└── README.md
```

## 路线图

- [ ] 行业 / 板块筛选
- [ ] 自定义条件组合保存
- [ ] 结果导出 CSV
- [ ] Docker 一键部署

有想要的功能欢迎提 Issue，也欢迎 PR。

## 免责声明

本工具仅作数据筛选演示，数据来自第三方公开接口，不保证实时性与准确性，
**不构成任何投资建议**。股市有风险，入市需谨慎。

## License

MIT
