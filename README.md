# ICESat-2 Downloader

在本机浏览器里按研究区和日期检索 NASA NSIDC 的 ICESat-2 / ATLAS 数据。先在地图上查看观测覆盖，再下载原始文件，或通过 NASA Harmony 裁剪所需范围。

例如，检索 2024 年 1 月 1 日格陵兰西部的 `ATL06 v007` 数据，可以找到参考地面轨道（RGT）`0209` 上的观测文件。下方提供了可复现的命令。

## 快速开始

需要 Python 3.12 或更新版本，已在 Windows / Python 3.13 上验证。在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

打开 [本地控制台](http://127.0.0.1:8731/)。选择产品和版本，设置日期，再选择内置研究区、在地图上框选，或上传 KML / GeoJSON，点击「执行检索」。沿轨产品还可按 RGT、周期和分段筛选，并查看覆盖矩阵。

检索无需账号。下载时请用 [NASA Earthdata Login](https://urs.earthdata.nasa.gov/) 登录；控制台也支持从环境变量或 `netrc` 读取凭据。文件默认保存到 `ICESat2_data/`。

## 下载方式

- **直连整文件下载**：按研究区和日期筛出匹配文件，再下载原件。适用于需要保留原始文件，或产品不支持 Harmony 裁剪时。
- **NASA Harmony 裁剪**：由 NASA 按研究区和日期处理数据，再下载裁剪结果。仅适用于支持裁剪的产品；勾选文件后，只对所选文件下单。重启控制台后仍可追踪订单。

## 命令行示例

检索格陵兰西部的 `ATL06 v007` 文件，并导出 `hits.csv`。`--bbox` 的坐标顺序为西界、南界、东界、北界（西经和南纬用负数表示）。

```powershell
.\.venv\Scripts\python.exe -m icesat2_tool search `
  -c ATL06 --version 007 --rgt 0209 `
  --bbox -55.12 69.60 -54.52 69.85 --start 2024-01-01 --end 2024-01-01 `
  --csv hits.csv
```

`download` 带 `--bbox` 或 `--region` 时默认使用 Harmony；要下载原件，请加 `--no-subset`。其他子命令可通过 `-m icesat2_tool --help` 查看。

[HTTP API 文档](docs/API_CONTRACT.md)

