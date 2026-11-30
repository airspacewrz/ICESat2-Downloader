# ICESat-2 Downloader

在本机检索并下载 NASA NSIDC 的 ICESat-2 / ATLAS 数据。离线目录收录 39 项产品、42 个集合版本，控制台可以从 CMR 在线刷新。

## 启动

```powershell
.\.venv\Scripts\python.exe test_environment.py
python run.py
```

控制台默认监听 `http://127.0.0.1:8731/`，下载到项目下的 `ICESat2_data`。新工作环境可先用 `python -m venv .venv` 创建虚拟环境，然后执行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。

检索可以匿名执行。整文件下载和 Harmony 裁剪使用 Earthdata 登录，支持环境变量、netrc 和控制台会话登录。

## 检索和下载

选择产品及版本，设置日期和研究区。沿轨产品可以追加 RGT、周期或分段筛选，并通过覆盖矩阵和地图查看预览。格网与时间序列产品按区域和日期展示。

- **Harmony 云端裁剪**按研究区和日期生成 HDF5。控制台优先使用「Harmony 云端裁剪下单」；勾选文件后只裁剪所选文件。CLI 的 `download` 带 `--bbox` 或 `--region` 时默认裁剪，也可显式指定 `--subset`。本地保存订单 ID，重启后可继续追踪。
- **整文件下载**按研究区和日期筛出相交文件，下载的仍是完整原件。控制台选「直连整文件下载」；CLI 带研究区时须显式加 `--no-subset`。不支持 Harmony 的产品，如 `IS2ATBABD`，仍可使用整文件下载。检索显示的是原文件体量，裁剪后的体积以实际结果为准。

```powershell
.\.venv\Scripts\python.exe -m icesat2_tool catalog
.\.venv\Scripts\python.exe -m icesat2_tool search -c ATL06 --version 007 --bbox -55 68 -48 71 --start 2024-01-01 --end 2024-01-02 --csv hits.csv
.\.venv\Scripts\python.exe -m icesat2_tool download -c ATL06 --subset --bbox -55 68 -48 71 --start 2024-01-01 --end 2024-01-01 --rgt 0209
```

## 验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --check web/app.js
```

[项目计划](docs/PLAN_ICESAT2_DOWNLOADER.md) · [HTTP 接口契约](docs/API_CONTRACT.md)

