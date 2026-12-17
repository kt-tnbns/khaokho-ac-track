"""Lossless vertical flip of DXT1/DXT5 DDS (all mip levels)."""
import struct
import numpy as np

def _flip_dxt1_rows(blocks, rows):
    # blocks: (..., 8) uint8 ; index bytes 4..7 are rows 0..3
    b = blocks.copy()
    if rows == 4: b[..., 4:8] = blocks[..., [7, 6, 5, 4]]
    elif rows == 2: b[..., 4:6] = blocks[..., [5, 4]]
    return b

def _flip_dxt5_alpha(blocks, rows):
    b = blocks.copy()
    bits = np.zeros(blocks.shape[:-1], dtype=np.uint64)
    for j in range(6): bits |= blocks[..., 2 + j].astype(np.uint64) << np.uint64(8 * j)
    r = [(bits >> np.uint64(12 * i)) & np.uint64(0xFFF) for i in range(4)]
    if rows == 4: order = [3, 2, 1, 0]
    elif rows == 2: order = [1, 0, 2, 3]
    else: order = [0, 1, 2, 3]
    nb = np.zeros_like(bits)
    for i, src in enumerate(order): nb |= r[src] << np.uint64(12 * i)
    for j in range(6): b[..., 2 + j] = ((nb >> np.uint64(8 * j)) & np.uint64(0xFF)).astype(np.uint8)
    return b

def flip_dds(data):
    assert data[:4] == b'DDS '
    h, w = struct.unpack_from('<II', data, 12)
    mips = max(1, struct.unpack_from('<I', data, 28)[0])
    fourcc = data[84:88]
    bs = 8 if fourcc == b'DXT1' else 16 if fourcc in (b'DXT5', b'DXT3') else None
    if bs is None: raise ValueError('unsupported ' + str(fourcc))
    out = bytearray(data[:128]); off = 128
    for _ in range(mips):
        bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
        n = bw * bh * bs
        lvl = np.frombuffer(data[off:off + n], np.uint8).reshape(bh, bw, bs)[::-1]
        rows = min(h, 4)
        if bs == 8:
            lvl = _flip_dxt1_rows(lvl, rows)
        else:
            col = _flip_dxt1_rows(lvl[..., 8:], rows)
            if fourcc == b'DXT5': al = _flip_dxt5_alpha(lvl[..., :8], rows)
            else:  # DXT3: 4 rows x 2 bytes
                al = lvl[..., :8].copy()
                if rows == 4: al = lvl[..., [6, 7, 4, 5, 2, 3, 0, 1]]
                elif rows == 2: al = lvl[..., [2, 3, 0, 1, 4, 5, 6, 7]]
            lvl = np.concatenate([al, col], axis=-1)
        out += lvl.tobytes(); off += n
        w, h = max(1, w // 2), max(1, h // 2)
    out += data[off:]
    return bytes(out)
