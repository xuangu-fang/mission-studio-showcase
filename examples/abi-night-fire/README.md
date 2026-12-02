# GOES-18 ABI 夜间热异常回放

这个回放用洛杉矶 2025 年 1 月火灾说明气象卫星怎样从两条红外通道辨认像元内的热源。问题是同一地区在火灾前夜与事发当夜、在相同当地钟点能看到什么。3.9 µm 对亚像元高温成分敏感，11.2 µm 提供长波背景。两个通道给出整像元等效亮温。[NOAA 火点算法说明](https://www.star.nesdis.noaa.gov/goesr/product_land_fire.php) · [NOAA 对该历史事件的记录](https://www.nesdis.noaa.gov/news/noaa-satellites-monitor-california-wildfires)

## 检查原始像元之前选定的范围

- 选用 GOES-18 ABI 美国本土扇区。区域固定为 118.78°W–117.88°W、33.95°N–34.36°N，包含 Pacific Palisades 和 Altadena 一带。Palisades 和 Eaton 是已知历史火灾，选择这一片区属于回顾性演示。
- 取 2025-01-07 和 2025-01-08 UTC 各 04、06、08 时开始后首幅 C07 扫描，配对同一扫描开始时刻的 C14 和 NOAA FDC 火点掩膜。当地为前一日 20、22 时及当日 00 时。固定两晚各三个时刻能隔离日照影响并比较相同地方时。若某帧缺文件，记录缺失，保留原时刻。
- 只读这 18 个公开对象。开始传输前核对清单与体积，上限 160 MiB。保留对象名、字节数和 SHA-256。网页只分发有来源的小区域衍生图及数字。[NOAA 公共数据与使用条款](https://registry.opendata.aws/noaa-goes/)
- 在原生 ABI 网格上按像元中心筛选范围，两温度通道均要求 DQF=0、非填充值且在声明的有效范围内。计算 C07 亮温减 C14 亮温，列出有效数、最大温差和温差 ≥15 K 的像元数。15 K 仅作固定、可手算的演示阈值。高温饱和与条件可用像元可能因此被排除。保留两通道缺测。
- 单独显示同一扫描内 NOAA FDC 掩膜标记为 processed/saturated 的像元（10、11、30、31），包含时序过滤的对应类别。它复用了 ABI 波段，适合作同行产品对照。对火场的独立逐像元真值、首次告警时刻和探测率需要另行测量。像元数不能直接换算为火场面积或火头数量。
- 首个科学交付是可追溯的光谱与时序回放，在地面读取卫星档案。本例不训练模型。将来若研究学习型探测器，按整场火灾与日期留出，并加入无火夜、云边、长期热源和饱和样本，另用独立过境或地面记录评估。

## 复算六次扫描

在 Showcase 仓库根目录使用 Python 3.12。首次运行可从 NOAA 取回清单中的 18 个对象，共 47,864,260 字节。预先已有缓存时省略 `--fetch`。对象清单按 NOAA 扫描开始时间配对，含官方文件名、大小和 SHA-256。[原始对象清单](objects.json) · [打开像元回放](https://xuangu-fang.github.io/mission-studio-showcase/reports/abi-night-fire/)

```bash
python3 -m venv .venv-abi
.venv-abi/bin/pip install numpy==2.4.6 h5py==3.16.0 pyproj==3.8.0 matplotlib==3.10.9 pillow==12.2.0
.venv-abi/bin/python examples/abi-night-fire/replay.py --fetch --cache /tmp/abi-night-cache --output /tmp/abi-night-result
cmp /tmp/abi-night-result/scans.json public/reports/abi-night-fire/scans.json
.venv-abi/bin/pip install rasterio==1.5.2
.venv-abi/bin/python examples/abi-night-fire/verify_gdal.py --cache /tmp/abi-night-cache --report /tmp/abi-night-result/scans.json
```

第二条读取路径使用 GDAL 的 NetCDF 驱动重新找出范围内的像元，解码原文件的温度、质量码和官方掩膜，再与网页数据逐项比较。UTC 2025-01-08 06:01 的 618 个像元中心中，589 个具备两通道良好读数。官方标出的 21 个位置中，14 个的 C07 质量码为 2（超范围），该位置的温差无有效值。前一晚同一地方时有 306 个像元超过或达到 15 K，官方在该范围内标出 0 个。两个产品的一致性与地面是否起火是不同的测量。
