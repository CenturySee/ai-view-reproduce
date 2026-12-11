# AI 观点复现 EP01｜高股息、低估值与狗股策略

第一期复现杰里米·西格尔《股市长线法宝》第 5 版中讨论的股息率、估值与狗股策略。仓库提供视频采用的 2013–2025 年美股和 A 股回测结果、计算脚本，以及片尾演示的沪深 300 离线财报看板。

## 查看结果和看板

- [下载仓库 ZIP](https://github.com/CenturySee/ai-view-reproduce/archive/refs/heads/main.zip)，解压后双击 `dashboard/index.html`。页面可以切换历史年份、调整红灯阈值并导出 CSV。
- [ep01_master_data.json](data_pipeline/data/ep01_master_data.json) 是绘制视频图表的汇总输入。其余四份 JSON 提供分组、年度收益、策略选股或财报案例明细。

## 脚本与输出

脚本位于 [data_pipeline/scripts](data_pipeline/scripts)，回测输出位于 [data_pipeline/data](data_pipeline/data)。

| 脚本 | 内容 | 输出 |
| --- | --- | --- |
| [01_us_kenneth_french.py](data_pipeline/scripts/01_us_kenneth_french.py) | 按股息率 D/P 和盈利收益率 E/P 分为五组，比较市值加权和等权 | [us_quintiles.json](data_pipeline/data/us_quintiles.json) |
| [02_us_dow_dogs_and_etfs.py](data_pipeline/scripts/02_us_dow_dogs_and_etfs.py) | 道指狗股与 SPY、DIA、SCHD、VYM、VTV、VUG 对比 | [us_dow_dogs_and_etfs.json](data_pipeline/data/us_dow_dogs_and_etfs.json) |
| [03_cn_hs300_backtest.py](data_pipeline/scripts/03_cn_hs300_backtest.py) | 按历年年末沪深 300 成分股构建组合，计算股息率和市盈率五分组、前 10 狗股及指数基准 | [cn_hs300_quintiles.json](data_pipeline/data/cn_hs300_quintiles.json)、[dividend_trap_cases.json](data_pipeline/data/dividend_trap_cases.json) |
| [04_build_summary_and_verify.py](data_pipeline/scripts/04_build_summary_and_verify.py) | 用四份结果生成图表汇总 JSON，并打印结果对照表 | [ep01_master_data.json](data_pipeline/data/ep01_master_data.json) |
| [05_build_dashboard_data.py](data_pipeline/scripts/05_build_dashboard_data.py) | 用 A 股回测缓存和年度财报字段生成离线看板数据 | [dashboard_data.json](dashboard/dashboard_data.json)、[dashboard_data.js](dashboard/dashboard_data.js) |

## 在本地复现

使用 Python 3.12。在仓库根目录运行：

```sh
python -m pip install -r requirements.txt
python data_pipeline/scripts/01_us_kenneth_french.py
python data_pipeline/scripts/02_us_dow_dogs_and_etfs.py
python data_pipeline/scripts/03_cn_hs300_backtest.py
python data_pipeline/scripts/04_build_summary_and_verify.py
python data_pipeline/scripts/05_build_dashboard_data.py
```

只想核对仓库内的现成结果时，单独运行 `04` 即可。该步骤只使用 Python 标准库，读取已提供的四份 JSON 并原地重建汇总文件。全流程会访问外部接口，首次运行 `03` 和 `05` 会逐只获取行情和财报，耗时取决于接口。脚本会原地更新结果，建议在单独的克隆目录全量重跑，以便保留本期结果作对照。

`03` 会复用现有的 `dividend_trap_cases.json`。如需重新获取该文件中的案例财报，可先在复现目录内将该文件改名备份，再运行 `03`。

## 原始数据来源与口径

- 美股五分组和市场基准来自 Kenneth R. French Data Library。`01` 优先读取 `data_pipeline/data/raw/` 下的本地 CSV，缺失时自动下载。视频使用的原始 CSV 版本为 **202610 CRSP**，可用下表校验手上的副本。上游更新后，重跑结果可能变化。[Kenneth R. French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)
- 道指狗股和 ETF 行情由 `02` 通过 yfinance 获取。历年道指成分股变化和退市股票 WBA 的年末数据写在脚本中。WBA 的年内日线用年末调整价插值，涉及该合成路径的日度回撤只能作近似读数。脚本启用补录，但没有单独输出视频提到的「漏掉 WBA 会使年化虚高 1.42 个百分点」的对照值。[yfinance](https://github.com/ranaroussi/yfinance) · [WBA 补录代码](data_pipeline/scripts/02_us_dow_dogs_and_etfs.py#L58)
- 沪深 300 历史成分、个股行情、分红和财报来自 BaoStock。中证指数基准通过 AKShare 获取。`03` 下载和缓存回测输入，`05` 接着下载看板所需的年度财报。上游接口调整、数据修订会影响重跑结果。[BaoStock API](https://baostock.com/api/) · [AKShare](https://akshare.akfamily.xyz/)

仓库收录本期处理结果。第三方原始 CSV 和行情、财报接口缓存通过上述数据源获取。

| 美股原始文件 | 视频采用文件的 SHA-256 |
| --- | --- |
| `kf_DP.csv` | `59adbb754a914215c6c4a65961960fb91b7e5f57452677343cf3d16ce6ab93b4` |
| `kf_EP.csv` | `5ce74408f29254c9e87ca5d15d3069fc0e6f436f975d7ed60d94f0dd3929d075` |
| `kf_FF.csv` | `9f770fdd287f004f0efc7d2158a714832bf83571d7a9e893426f18070254c3ac` |

本项目用于历史方法复现和财报整理演示。
