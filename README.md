# Khao Kho Hillclimb (ทล.12 เขาค้อ) — Assetto Corsa track

![Khao Kho Hillclimb](docs/images/freeroam.jpg)

| up | down |
|---|---|
| ![up](docs/images/up.jpg) | ![down](docs/images/down.jpg) |

ถนนภูเขาเขาค้อ ระยะราว 15.5 กม. สำหรับ Assetto Corsa + Custom Shaders Patch (CSP) มี 3 layout: **up** (ขาขึ้น) / **down** (ขาลง) / **freeroam**

## ดาวน์โหลด

ไฟล์ใหญ่เกินลิมิต 100 MB ต่อไฟล์ของ git จึงแนบไว้ใน [Releases](../../releases) ส่วน repo เก็บ config, เครื่องมือ และเอกสาร

| Release | ไฟล์ | ใช้ทำอะไร |
|---|---|---|
| **v9i-ac1** (ล่าสุด) | `khaokho_hillclimb.zip` (~417 MB) | **แทร็กพร้อมเล่น** (kn5 แล้ว) แตกใส่ `assettocorsa/content/tracks/` หรือลากเข้า Content Manager |
| v9i-ac1 | `khaokho_promo.mp4` | วิดีโอโปรโมต 68 วินาที |
| v9i | `khaokho_v9i_actrack.zip` (304 MB) | ต้นฉบับ FBX + DDS + config สำหรับแก้ใน ksEditor (ขั้นตอนอยู่ใน `README_TH.md`) |

ต้องมี **CSP** (ไฟถนนกลางคืนและค่าบรรยากาศ Sol อยู่ใน `extension/ext_config.ini`) แนะนำให้ใช้ Sol weather

## v9i-ac1 มีอะไรใหม่ (เทียบกับ v9i)

- แปลง FBX เป็น kn5 แล้ว: แยก mesh ที่เกิน 65k vertex และแก้ NULL texture
- ทำผิวถนนให้เรียบ (loess + adaptive refinement) จนรถไม่ลอยตามจุดกระแทกบนทางขึ้น และตัดต้นไม้ที่ล้ำทางฝั่งขาลง
- ไฟถนนติดตอนกลางคืน ย้ายเสาไฟ 84 ต้นที่ยืนอยู่บนเลนไปไว้บนเกาะกลาง และกลับป้ายที่หัวกลับให้ถูกด้าน
- สร้างภูเขาฉากหลังใหม่จากข้อมูลความสูงจริง ไม่กลวงและไม่มีหน้าตัดลอย ปูด้วยภาพดาวเทียม Sentinel-2 cloudless พร้อมหมอกที่ฝังลงใน texture และ normal map ที่สร้างจาก DEM
- เพิ่มชั้นต้นไม้ 3D ระยะไกล (`khaokho_veg_far.kn5`)
- รูปตอนโหลดแทร็กใหม่ ไม่มีรถในภาพ และมีวิดีโอโปรโมต

## โครงสร้าง repo

| Path | เนื้อหา |
|---|---|
| `khaokho_hillclimb/` | config ของแทร็ก, ui, map, `ext_config.ini` (ไม่มี `.kn5` ซึ่งอยู่ใน Release) |
| `fbx_ini/` | ไฟล์ persistence ของ ksEditor |
| `tools/` | Python pipeline ที่ใช้แก้ kn5: `kn5lib.py` (อ่าน/เขียน kn5), ทำถนนเรียบ, ย้ายเสาไฟ, แก้ภูเขา, ภาพดาวเทียม, normal map |
| `promo_tools/` | แอป Lua กล้องของ CSP (`kk_cinema`), ไฟล์กำหนดช็อต, สคริปต์อัดวิดีโอ, ตัวสร้างเพลง |
| `docs/` | รายงาน QA และภาพตัวอย่าง |
| `README_TH.md`, `CHANGELOG_v9.md` | ขั้นตอน ksEditor → kn5 และ changelog ของ v9 |

สคริปต์ใน `tools/` และ `promo_tools/` เขียนไว้ใช้บนเครื่องเดียว ก่อนนำไปใช้ต้องแก้ path ที่อยู่ช่วงต้นไฟล์ ต้องใช้ Python 3 พร้อม `numpy`, `scipy`, `Pillow`

## เครดิตและสัญญาอนุญาต

- ภาพดาวเทียมบนภูเขาฉากหลัง: **Sentinel-2 cloudless 2021 — https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2021)** ใช้สัญญาอนุญาต **CC BY-NC-SA 4.0** ดู [ATTRIBUTION.txt](ATTRIBUTION.txt)
- ข้อมูลความสูง: AWS Terrain Tiles (terrarium)
- texture พื้นเดิมใน v9i สร้างโดยอ้างอิงภาพดาวเทียม Esri
- เพลงในวิดีโอโปรโมตแต่งขึ้นใหม่ด้วยโปรแกรม (`promo_tools/music.py`)

> **ใช้ส่วนตัวหรือไม่ใช่เชิงพาณิชย์เท่านั้น** ถ้าแจกต่อ ต้องคงเครดิตข้างต้นไว้และใช้สัญญาอนุญาตเดียวกัน
