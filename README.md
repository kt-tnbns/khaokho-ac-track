# Khao Kho Hillclimb (ทล.12 เขาค้อ) — Assetto Corsa track, v9_i

**ดาวน์โหลดไฟล์ track เต็ม (FBX + DDS + config):** ดูที่ [Releases](../../releases/latest) → `khaokho_v9i_actrack.zip` (304 MB)

ไฟล์ FBX/texture ใหญ่เกิน 100 MB ซึ่งเป็นลิมิตต่อไฟล์ของ git จึงแนบไว้ใน Release ส่วน repo เก็บแค่ config ไว้ดู diff

## ใน zip
- `fbx/` — `khaokho_base.fbx`, `khaokho_veg_1..3.fbx`, `khaokho_gates_{up,down,freeroam}.fbx`, `.fbx.ini` (persistence), texture `.dds` 45 ไฟล์
- `khaokho_hillclimb/` — โฟลเดอร์ track ของ AC (3 layout: up / down / freeroam, `models_*.ini`, `ext_config.ini`, ui)
- `README_TH.md` — ขั้นตอน ksEditor → kn5 และวิธีลดภาระถ้าแลค
- `CHANGELOG_v9.md`

## ขั้นตอนสั้นๆ
1. แตก zip → เปิด `fbx/*.fbx` ใน ksEditor → Save kn5 ชื่อเดียวกัน (รายละเอียดใน `README_TH.md`)
2. ย้าย `.kn5` ทั้งหมดไปไว้ใน `khaokho_hillclimb/`
3. วาง `khaokho_hillclimb/` ใน `assettocorsa/content/tracks/`

> ใช้ส่วนตัวเท่านั้น: texture พื้นสร้างโดยอ้างอิงภาพดาวเทียม Esri
