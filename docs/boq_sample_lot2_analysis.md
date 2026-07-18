# BOQ 样例分析 — LOT2 道路标段（分包工程量清单）

> 来源文件：`附件1：LOT2道路标分包工程量清单.xls`（用户白总提供，作为产值统计功能的设计样例）

> 用途：供架构师设计 BOQ 数据模型、工程师编写 BOQ 解析器时参照**真实字段与三级分部分项结构**。

> 注意：不同项目 BOQ 不同，但核心逻辑一致——三级结构（分部 Bill → 子目 Item → 汇总）。


## 工作表概览

- **LOT 2 SUMMARY-MAIN ROAD**：21 行 × 3 列
- **Priced  BOQ-LOT2**：178 行 × 11 列
- **分包合同工程量清单（用于合同）**：189 行 × 8 列

---


## Sheet: LOT 2 SUMMARY-MAIN ROAD

| C0 | C1 | C2 |
|---|---|---|
| THE CONSTRUCTION OF 7TH AXIAL ROAD -LO… |  |  |
| MAIN LINE-LOT2 |  |  |
| S/NO | DESCRIPTION | TOTAL AMOUNT($) |
| 1 | GENERAL ITEM | 0 |
| 2 | SITE CLEARANCE AND EARTHWORKS | 21269112.32 |
| 3 | TREATMENT OF SWAMPY SECTIONS | 4037851.3 |
| 4 | CULVERTS AND DRAINS | 7635494.89 |
| 5 | PAVEMENT | 34127514.55 |
| 8 | TOLL FACILITIES | 1110678.12 |
| 9 | SERVIC AREA | 229645.05 |
|  | SUB-TOTAL (MAIN LINE) | 68410296.22 |
| INTERCHANGE-LOT1&LOT2 |  |  |
| S/NO | DESCRIPTION | TOTAL AMOUNT($) |
| 1 | GENERAL ITEM | 0 |
| 2 | SITE CLEARANCE AND EARTHWORKS | 4731244.05 |
| 3 | TREATMENT OF SWAMPY SECTIONS | 0 |
| 4 | CULVERTS AND DRAINS | 1005296.15 |
| 5 | PAVEMENT | 9681811.66 |
| 8 | TOLL FACILITIES | 40249.95 |
|  | SUB-TOTAL (INTERCHANGE) | 15458601.8 |
| TOTAL |  | 83868898.02 |

## Sheet: Priced  BOQ-LOT2

| C0 | C1 | C2 | C3 | C4 | C5 | C6 | C7 |
|---|---|---|---|---|---|---|---|
| THE CONSTRUCTION OF 7TH AXIAL ROAD -LO… |  |  |  |  |  |  |  |
|  |  | MAIN LINE-LOT2 |  |  |  |  |  |
|  | BILL NO. 1 GENERAL  ITEM  |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | QUANTITY保留两位小数 | RATE($) | AMOUNT($) |  |
| 101 | HSE (Health, Safety and Environment) C… | L.S | 1 |  |  |  |  |
|  | TOTAL OF BILL NO. 1: CARRIED TO SUMMAR… |  |  |  |  |  |  |
|  |  | MAIN LINE-LOT2 |  |  |  |  |  |
|  | BILL NO. 2 : SITE CLEARANCE AND EARTHW… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 201 | Clear shrubs and bushes within 3 meter… | ha | 77.59 | 77.6 | 577.91 | 44843.24 |  |
| 202 | Clear the  400 mm depth of topsoil fro… | m³ | 254997 | 254997 | 0.45 | 113884.93 |  |
| 203 | Demolish the existing concrete pavemen… | m³ |  | 0 | 3.04 | 0 |  |
| 204 | Demolish the existing asphalt concrete… | m³ |  | 0 | 16.49 | 0 |  |
| 205 | Demolish existing reinforced concrete … | m³ |  | 0 | 16.49 | 0 |  |
| 206 | Demolish existing concrete structures … | m³ |  | 0 | 10.68 | 0 |  |
| 207 | Excavation and transportation of  eart… | m³ | 794867.6 | 794867.6 | 1.6 | 1269277.04 |  |
| 208 | Deposit,spread the excavated material … | m³ | 694892.27 | 694892.27 | 0.76 | 525454.16 |  |
| 209 | Excavate soil from the approved borrow… | m³ |  | 0 | 0.71 | 0 |  |
| 210 | Excavate sand from the approved borrow… | m³ | 1205399.87 | 1205399.87 | 11.1 | 13374301.61 |  |
| 211 | Excavate soil from the approved borrow… | m³ |  | 0 | 0.71 | 0 |  |
| 212 | Provide retaining wall with Grade 30 c… | m³ | 938.4 | 938.4 | 119.9 | 112515.22 |  |
| 213 | Provide and fix H.Y,  steel reinforcem… | kg | 122320.8 | 122320.8 | 1.12 | 136518.82 |  |
| 214 | Provide and implement crushed stone fi… | m³ |  | 0 | 28.58 | 0 |  |
| 215 | Dub in grass to slopes of embankments,… | m³ | 224903.47 | 224903.47 | 0.45 | 100444.77 |  |
| 216 | Provide and place 250mm thick stone pi… | m³ |  | 0 | 58.74 | 0 |  |
| 217 | Provide and place  Grade 15 concrete w… | m³ |  | 0 | 106.11 | 0 |  |
| 200-new-a | Provide, spread, shape, and compact a … | m³ | 64465.26 | 64465.26 | 46.81 | 3017667.34 |  |
| 200-new-b | Provide and place 10cm thickness Grade… | m³ | 3541.39 | 3541.39 | 130.79 | 463175.56 |  |
| 200-new-c | Provide and place 10cm thickness  Grad… | m³ | 1614.62 | 1614.62 | 130.79 | 211174.85 |  |
| 200-new-d | Provide precast hexagonal block retain… | m³ | 6068.34 | 6068.34 | 58.74 | 356463.95 |  |
| 200-new-e | Provide and place Permeable Geotextile… | m2 | 537764.82 | 537764.82 | 0.79 | 425317.82 |  |
| 200-new-f | Provide and place 15cm Grade 25 Concre… | m³ | 1456.4 | 1456.4 | 104.83 | 152671.0 |  |
| 200-new-g | Provide and place Sandbags at the edge… | No | 516734 | 516734 | 1.02 | 524857.73 |  |
| 200-new-h | Provide and place the 30cm soil betwee… | m³ | 31226.41 | 31226.41 | 0.71 | 22088.19 |  |
| 200-new-i | Provide and place Grade 20 Herringbone… | m³ | 3786.64 | 3786.64 | 102.3 | 387384.92 |  |
| 200-new-j | Provided and place steel-plastic compo… | m2 | 9733.6 | 9733.6 | 2.44 | 23739.83 |  |
| 200-new-k | provided and place 400*400mm crushed s… | m | 1603.2 | 1603.2 | 4.57 | 7331.33 |  |
|  | TOTAL OF BILL NO. 2: CARRIED TO SUMMAR… |  |  |  |  | 21269112.32 |  |
|  | BILL NO. 3 : TREATMENT OF SWAMPY SECTI… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 301 | Excavate mud and unsuitable material b… | m³ | 290614.5 | 290614.5 | 1.05 | 304882.28 |  |
| 302 | Provide, place, spread in layers and c… | m³ | 290614.5 | 290614.5 | 11.1 | 3224461.9 |  |
| 303 | Provide and install vertical drainage … | m |  | 0 | 0.5 | 0 |  |
| 304 | Excavate material from approved borrow… | m³ |  | 0 | 12.14 | 0 |  |
| 305 | Provide, place, spread in layers and c… | m³ |  | 0 | 40.74 | 0 |  |
| 306 | Ditto, after bolders dumping and compa… | m³ |  | 0 | 40.97 | 0 |  |
| 300-new-a | Provide and install replacement sand p… | m | 29175 | 29175 | 11.05 | 322373.44 |  |
| 300-new-b | Provide and lay a 50cm crushed stone b… | m³ | 4060 | 4060 | 40.97 | 166329.35 |  |
| 300-new-c | Provide and lay geogrids to prevent di… | m2 | 8120 | 8120 | 2.44 | 19804.32 |  |
|  | TOTAL OF BILL NO. 3: CARRIED TO SUMMAR… |  |  |  |  | 4037851.3 |  |
|  | BILL NO. 4 : CULVERTS, DRAINS(MAIN LIN… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 401 | Excavate for all culverts to the depth… | m³ | 25060.47 | 25060.47 | 1.6 | 40017.58 |  |
| 402 | Provide and implement the prefabricate… | m | 307.4 | 307.4 | 849.66 | 261185.52 |  |
| 403 | Provide and implement Grade 30 concret… | m³ | 8311.14 | 8311.14 | 113.33 | 941929.55 |  |
| 404 | Provide and place 250mm thick stone pi… | m³ | 0 | 0 | 58.74 | 0 |  |
| 405 | For culverts where the foundation does… | m³ | 7662.24 | 7662.24 | 11.1 | 85015.04 |  |
| 406 | Provide and implement reinforcement fo… | kg | 776326.53 | 776326.53 | 1.12 | 866436.33 |  |
| 407 | Provide and apply asphalt waterproof c… | ㎡ | 22274.64 | 22274.64 | 5.77 | 128431.98 |  |
| 408 | Provide and implement the settlement j… | ㎡ | 1383.57 | 1383.57 | 3.58 | 4959.48 |  |
| 409 | Provide and apply ripraps outside the … | m³ | 1528.1 | 1528.1 | 40.44 | 61794.64 |  |
| 410 | Backfill the culvert abutment with cru… | m³ | 55928.95 | 55928.95 | 40.97 | 2291287.13 |  |
| 411 | Provide and shape trapezoidal earth dr… | m | 200 | 200 | 11.85 | 2370.58 |  |
| 412 | Provide and place reinforced Grade 30 … | m | 28090.68 | 28090.68 | 69.15 | 1942444.39 |  |
| 413 | Provide and install  Grade 30 precast … | m | 10486 | 10486 | 19.71 | 206664.7 |  |
| 414 | Ditto, provide and place Grade 30 conc… | m | 19620 | 19620 | 4.52 | 88720.08 |  |
| 400-new-a | Provide and install  filter drains, in… | m³ | 4686 | 4686 | 96.76 | 453420.56 |  |
| 400-new-b | Provide a DN315 mm HDPE transverse dra… | m | 2418 | 2418 | 107.86 | 260817.33 |  |
| 400-new-c | Provide and implement Grade 30 concret… | m³ | 1784.8 | 1784.8 | 123.49 | included in 402 of BILL NO. 4 : CULVER… |  |
| 400-new-d | Provide and implement reinforcement fo… | kg | 36533 | 36533 | 1.12 | included in 402 of BILL NO. 4 : CULVER… |  |
|  | TOTAL OF BILL NO. 4: CARRIED TO SUMMAR… |  |  |  |  | 7635494.89 |  |
|  | BILL NO. 5 :PAVEMENT   (MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 501 | Provide, spread, shape, and compact a … | m³ | 92219.26 | 92219.26 | 46.81 | 4316852.96 |  |
| 502 | Provide, spread, shape, and compact a … | m³ | 84846.66 | 84846.66 | 42.53 | 3608392.77 |  |
| 503 | Provide, spread, shape, and compact a … | m³ | 41387.08 | 41387.08 | 56.48 | 2337723.75 |  |
| 504 | Provide and implement seal coat on the… | ㎡ | 413870.8 | 413870.8 | 1.67 | 691953.77 |  |
| 505-1 | Provide and lay Grade 40 Continous Rei… | m³ | 100440.03 | 100440.03 | 130.76 | 13133294.29 |  |
| 505-2 | Furnish and install all steel reinforc… | kg | 7366038.71 | 7366038.71 | 1.12 | 8221029.82 |  |
| 500-new-a | Provide and install Grade 30 concrete … | m | 14387.2 | 14387.2 | 126.38 | 1818267.19 |  |
|  | TOTAL OF BILL NO. 5: CARRIED TO SUMMAR… |  |  |  |  | 34127514.55 |  |
|  | BILL NO. 8:TOLL FACILITIES(MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 801 | Level the toll plaza, area  including … | ㎡ | 29700 | 29700 | 0.32 | 9480.13 |  |
| 802 | Backfill the toll plaza area according… | m³ | 99248.84 | 99248.84 | 11.1 | 1101197.99 |  |
|  | TOTAL OF BILL NO. 8: CARRIED TO SUMMAR… |  |  |  |  | 1110678.12 |  |
|  | BILL NO. 9:SERVICE AREA(MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY |  | RATE($) | AMOUNT($) |  |
| 901 | Level the service area, including site… | ㎡ | 79000 | 79000 | 0.32 | 25216.51 |  |
| 902 | Backfill the service area according to… | m³ | 289003.73 | 289003.73 | 0.71 | 204428.54 |  |

> （仅展示前 90 行，共 178 行）

## Sheet: 分包合同工程量清单（用于合同）

| C0 | C1 | C2 | C3 | C4 | C5 | C6 | C7 |
|---|---|---|---|---|---|---|---|
| THE CONSTRUCTION OF 7TH AXIAL ROAD -LO… |  |  |  |  |  |  |  |
|  | BILL NO. 1 GENERAL  ITEM  |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 101 | HSE (Health, Safety and Environment) C… | L.S |  |  | 1239441.84 | 83868898.02 | 安全费=P*1.5%/（1+1.5%） |
|  | TOTAL OF BILL NO. 1: CARRIED TO SUMMAR… |  |  |  | 1239441.84 |  |  |
|  |  | MAIN LINE-LOT2 |  |  |  |  |  |
|  | BILL NO. 2 : SITE CLEARANCE AND EARTHW… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 201 | Clear shrubs and bushes within 3 meter… | ha | 77.6 | 599.95 | 46555.75 |  |  |
| 202 | Clear the  400 mm depth of topsoil fro… | m³ | 254997 | 0.44 | 112198.68 |  |  |
| 203 | Demolish the existing concrete pavemen… | m³ | 0 | 3.04 | 0 |  |  |
| 204 | Demolish the existing asphalt concrete… | m³ | 0 | 16.49 | 0 |  |  |
| 205 | Demolish existing reinforced concrete … | m³ | 0 | 16.49 | 0 |  |  |
| 206 | Demolish existing concrete structures … | m³ | 0 | 10.68 | 0 |  |  |
| 207 | Excavation and transportation of  eart… | m³ | 794867.6 | 1.57 | 1247942.13 |  |  |
| 208 | Deposit,spread the excavated material … | m³ | 694892.27 | 0.74 | 514220.28 |  |  |
| 209 | Excavate soil from the approved borrow… | m³ | 0 | 0.71 | 0 |  |  |
| 210 | Excavate sand from the approved borrow… | m³ | 1205399.87 | 10.93 | 13175020.58 |  |  |
| 211 | Excavate soil from the approved borrow… | m³ | 0 | 0.71 | 0 |  |  |
| 212 | Provide retaining wall with Grade 30 c… | m³ | 938.4 | 118.13 | 110853.19 |  |  |
| 213 | Provide and fix H.Y,  steel reinforcem… | kg | 122320.8 | 1.1 | 134552.88 |  |  |
| 214 | Provide and implement crushed stone fi… | m³ | 0 | 28.58 | 0 |  |  |
| 215 | Dub in grass to slopes of embankments,… | m³ | 224903.47 | 0.44 | 98957.53 |  |  |
| 216 | Provide and place 250mm thick stone pi… | m³ | 0 | 58.74 | 0 |  |  |
| 217 | Provide and place  Grade 15 concrete w… | m³ | 0 | 106.11 | 0 |  |  |
| 200-new-a | Provide, spread, shape, and compact a … | m³ | 64465.26 | 46.12 | 2973137.79 |  |  |
| 200-new-b | Provide and place 10cm thickness Grade… | m³ | 3541.39 | 128.86 | 456343.52 |  |  |
| 200-new-c | Provide and place 10cm thickness  Grad… | m³ | 1614.62 | 128.86 | 208059.93 |  |  |
| 200-new-d | Provide precast hexagonal block retain… | m³ | 6068.34 | 57.87 | 351174.84 |  |  |
| 200-new-e | Provide and place Permeable Geotextile… | m2 | 537764.82 | 0.78 | 419456.56 |  |  |
| 200-new-f | Provide and place 15cm Grade 25 Concre… | m³ | 1456.4 | 103.28 | 150416.99 |  |  |
| 200-new-g | Provide and place Sandbags at the edge… | No | 516734 | 1 | 516734 |  |  |
| 200-new-h | Provide and place the 30cm soil betwee… | m³ | 31226.41 | 0.7 | 21858.49 |  |  |
| 200-new-i | Provide and place Grade 20 Herringbone… | m³ | 3786.64 | 100.79 | 381655.45 |  |  |
| 200-new-j | Provided and place steel-plastic compo… | m2 | 9733.6 | 2.4 | 23360.64 |  |  |
| 200-new-k | provided and place 400*400mm crushed s… | m | 1603.2 | 4.51 | 7230.43 |  |  |
|  | TOTAL OF BILL NO. 2: CARRIED TO SUMMAR… |  |  |  | 20949729.66 |  |  |
|  | BILL NO. 3 : TREATMENT OF SWAMPY SECTI… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 301 | Excavate mud and unsuitable material b… | m³ | 290614.5 | 1.03 | 299332.94 |  |  |
| 302 | Provide, place, spread in layers and c… | m³ | 290614.5 | 10.93 | 3176416.49 |  |  |
| 303 | Provide and install vertical drainage … | m | 0 | 0.5 | 0 |  |  |
| 304 | Excavate material from approved borrow… | m³ | 0 | 12.14 | 0 |  |  |
| 305 | Provide, place, spread in layers and c… | m³ | 0 | 40.74 | 0 |  |  |
| 306 | Ditto, after bolders dumping and compa… | m³ | 0 | 40.97 | 0 |  |  |
| 300-new-a | Provide and install replacement sand p… | m | 29175 | 10.89 | 317715.75 |  |  |
| 300-new-b | Provide and lay a 50cm crushed stone b… | m³ | 4060 | 40.36 | 163861.6 |  |  |
| 300-new-c | Provide and lay geogrids to prevent di… | m2 | 8120 | 2.4 | 19488 |  |  |
|  | TOTAL OF BILL NO. 3: CARRIED TO SUMMAR… |  |  |  | 3976814.78 |  |  |
|  | BILL NO. 4 : CULVERTS, DRAINS(MAIN LIN… |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 401 | Excavate for all culverts to the depth… | m³ | 25060.47 | 1.57 | 39344.94 |  |  |
| 402 | Provide and implement the prefabricate… | m | 307.4 | 837.1 | 257324.54 |  |  |
| 403 | Provide and implement Grade 30 concret… | m³ | 8311.14 | 111.66 | 928021.89 |  |  |
| 404 | Provide and place 250mm thick stone pi… | m³ | 0 | 58.74 | 0 |  |  |
| 405 | For culverts where the foundation does… | m³ | 7662.24 | 10.93 | 83748.28 |  |  |
| 406 | Provide and implement reinforcement fo… | kg | 776326.53 | 1.1 | 853959.18 |  |  |
| 407 | Provide and apply asphalt waterproof c… | ㎡ | 22274.64 | 5.68 | 126519.96 |  |  |
| 408 | Provide and implement the settlement j… | ㎡ | 1383.57 | 3.53 | 4884 |  |  |
| 409 | Provide and apply ripraps outside the … | m³ | 1528.1 | 39.84 | 60879.5 |  |  |
| 410 | Backfill the culvert abutment with cru… | m³ | 55928.95 | 40.36 | 2257292.42 |  |  |
| 411 | Provide and shape trapezoidal earth dr… | m | 200 | 11.68 | 2336 |  |  |
| 412 | Provide and place reinforced Grade 30 … | m | 28090.68 | 68.13 | 1913818.03 |  |  |
| 413 | Provide and install  Grade 30 precast … | m | 10486 | 19.42 | 203638.12 |  |  |
| 414 | Ditto, provide and place Grade 30 conc… | m | 19620 | 4.46 | 87505.2 |  |  |
| 400-new-a | Provide and install  filter drains, in… | m³ | 4686 | 95.33 | 446716.38 |  |  |
| 400-new-b | Provide a DN315 mm HDPE transverse dra… | m | 2418 | 106.27 | 256960.86 |  |  |
| 400-new-c | Provide and implement Grade 30 concret… | m³ | 1784.8 | 121.67 | included in 402 of BILL NO. 4 : CULVER… |  |  |
| 400-new-d | Provide and implement reinforcement fo… | kg | 36533 | 1.1 | included in 402 of BILL NO. 4 : CULVER… |  |  |
|  | TOTAL OF BILL NO. 4: CARRIED TO SUMMAR… |  |  |  | 7522949.3 |  |  |
|  | BILL NO. 5 :PAVEMENT   (MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 501 | Provide, spread, shape, and compact a … | m³ | 92219.26 | 46.12 | 4253152.27 |  |  |
| 502 | Provide, spread, shape, and compact a … | m³ | 84846.66 | 41.9 | 3555075.05 |  |  |
| 503 | Provide, spread, shape, and compact a … | m³ | 41387.08 | 55.65 | 2303191 |  |  |
| 504 | Provide and implement seal coat on the… | ㎡ | 413870.8 | 1.65 | 682886.82 |  |  |
| 505-1 | Provide and lay Grade 40 Continous Rei… | m³ | 100440.03 | 128.83 | 12939689.06 |  |  |
| 505-2 | Furnish and install all steel reinforc… | kg | 7366038.71 | 1.1 | 8102642.58 |  |  |
| 500-new-a | Provide and install Grade 30 concrete … | m | 14387.2 | 124.51 | 1791350.27 |  |  |
|  | TOTAL OF BILL NO. 5: CARRIED TO SUMMAR… |  |  |  | 33627987.05 |  |  |
|  | BILL NO. 8:TOLL FACILITIES(MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 801 | Level the toll plaza, area  including … | ㎡ | 29700 | 0.31 | 9207 |  |  |
| 802 | Backfill the toll plaza area according… | m³ | 99248.84 | 10.93 | 1084789.82 |  |  |
|  | TOTAL OF BILL NO. 8: CARRIED TO SUMMAR… |  |  |  | 1093996.82 |  |  |
|  | BILL NO. 9:SERVICE AREA(MAIN LINE) |  |  |  |  |  |  |
| ITEM | DESCRIPTION | UNIT | QUANTITY | RATE($) | AMOUNT($) |  |  |
| 901 | Level the service area, including site… | ㎡ | 79000 | 0.31 | 24490 |  |  |
| 902 | Backfill the service area according to… | m³ | 289003.73 | 0.7 | 202302.61 |  |  |
|  | TOTAL OF BILL NO. 9: CARRIED TO SUMMAR… |  |  |  | 226792.61 |  |  |

> （仅展示前 90 行，共 189 行）


## 结构解读（主理人批注）

- **三级分部分项**：分部/分项（BILL NO.x 标题行）→ 子目（ITEM 编码行）→ 汇总（TOTAL OF BILL / SUB-TOTAL）。
- **子目字段**：ITEM 编码 | DESCRIPTION 名称 | UNIT 单位 | QUANTITY 合同量 | RATE($) 合同单价 | AMOUNT($) 合同合价。
- **核心算式**：`AMOUNT = QUANTITY × RATE`；产值 = 完成工程量 × RATE；累计比例 = Σ完成量 / QUANTITY。
- **解析容错点**：表头在 R2/R3 不固定、Bill 标题行无统一前缀（含 'BILL NO.' 与 'MAIN LINE'/'INTERCHANGE' 等）、存在合并单元格与空行、单价可能是反算列。解析器需按『ITEM 编码为数字』识别子目行。