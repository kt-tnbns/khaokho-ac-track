# Khao Kho Hillclimb v9 — วิธีติดตั้ง

## ไฟล์
- `fbx/khaokho_base.fbx` ถนน พื้น กำแพง แบริเออร์ ไฟถนน ป้าย บ้าน
- `fbx/khaokho_veg_1..3.fbx` ต้นไม้ 3 มิติ (แยก 3 ไฟล์ให้ ksEditor ไม่หนัก)
- `fbx/khaokho_gates_up/down/freeroam.fbx` จุดเกิด/จับเวลา (ชุดเดิมจาก v8 ใช้ได้เลย)
- `fbx/*.fbx.ini` ไฟล์ persistence: ksEditor โหลดค่า shader ให้อัตโนมัติตอนเปิด FBX
- texture ทั้งหมดเป็น `.dds` (DXT1/DXT5 + mipmap) แล้ว — กิน VRAM น้อยกว่า PNG ประมาณ 6–8 เท่า ไม่ต้องแปลงเอง
- `actrack/khaokho_hillclimb/` โฟลเดอร์แทร็ก (models_*.ini, ui, extension/ext_config.ini)

## ขั้นตอนใน ksEditor (ทีละไฟล์ อย่ารวม gate)
1. File → Load FBX → `khaokho_base.fbx` (texture .dds อยู่โฟลเดอร์เดียวกัน)
2. ดูแท็บ Materials ว่า shader ขึ้นตามตาราง (ถ้าไม่ขึ้น: File → Load Persistence → เลือก `.fbx.ini`)
   - ใบไม้ `kk_leaves`, ป้าย `kk_signs`, `kk_chevron`, `post`, `invisible` = ksPerPixelAT
   - ถนน `asphalt_*` = ksPerPixelNM (txNormal = `kk_asph_nm.dds`) ให้ผิวถนนมีรายละเอียด/สะท้อนแสง
   - ที่เหลือ ksPerPixel
3. File → Save kn5 → ชื่อเดียวกับ FBX (`khaokho_base.kn5`)
4. ทำซ้ำกับ `khaokho_veg_1/2/3.fbx` และ gates 3 ไฟล์
5. วาง kn5 ทั้งหมดใน `actrack/khaokho_hillclimb/` แล้วก๊อปโฟลเดอร์นี้ไป `assettocorsa/content/tracks/`

## ประสิทธิภาพ (กันแลค)
- ขนาด FBX ไม่ได้บอกว่าเกมจะหนัก: kn5 จะเล็กลงเพราะ texture เป็น DDS แล้ว สิ่งที่มีผลจริงคือจำนวน vertex ที่วาดพร้อมกัน + VRAM
- ต้นไม้ถูกแบ่งเป็นก้อนละ 350 ม. และหายไปเกิน 750 ม. (ลำต้น 450 ม.) เกมวาดแค่ที่อยู่ใกล้
- ถ้ายังกระตุก: Content Manager → Settings → Custom Shaders Patch → Graphics adjustments → ลด "Track LODs multiplier" หรือลบ `khaokho_veg_3.kn5` ใน models_*.ini
- วิวภูเขาไกล (FAR_ring) ต้องการ Far plane ≥ 20 กม. (ค่า default ของ CSP คือ 20000 อยู่แล้ว)

## ถ้าเจอปัญหา
- ใบไม้เป็นสี่เหลี่ยมดำ: material `kk_leaves` ยังไม่เป็น ksPerPixelAT
- ksEditor ช้า/ค้างตอนเปิด veg: ปกติ (ไฟล์ละ ~1.5 ล้าน vertex) รอได้
- ไม่อยากได้ต้นไม้ชุดไหน ลบบรรทัด `khaokho_veg_N.kn5` ใน models_*.ini ได้
