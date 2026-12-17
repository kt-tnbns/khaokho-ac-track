"""Geo helpers: terrarium DEM + EOX Sentinel-2 cloudless tiles, web-mercator math, DXT1 encoder."""
import os, io, math, urllib.request
import numpy as np
from PIL import Image

CACHE = r"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work\tiles"
os.makedirs(CACHE, exist_ok=True)
R_EARTH = 6378137.0


def lonlat_to_tile(lon, lat, z):
    n = 2**z
    x = (lon+180)/360*n
    y = (1-np.log(np.tan(np.radians(lat))+1/np.cos(np.radians(lat)))/np.pi)/2*n
    return x, y


def fetch(url, path):
    if not os.path.exists(path):
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (hermes track tool)'})
        for k in range(4):
            try:
                b = urllib.request.urlopen(req, timeout=30).read(); break
            except Exception:
                if k == 3: raise
        open(path, 'wb').write(b)
    return Image.open(path)


def mosaic(kind, z, lon_min, lat_min, lon_max, lat_max):
    """returns (array, x0_tile, y0_tile) covering the bbox in global pixel coords at zoom z"""
    x0, y1 = lonlat_to_tile(lon_min, lat_min, z); x1, y0 = lonlat_to_tile(lon_max, lat_max, z)
    tx0, tx1, ty0, ty1 = int(np.floor(x0)), int(np.floor(x1)), int(np.floor(y0)), int(np.floor(y1))
    rows = []
    for ty in range(ty0, ty1+1):
        row = []
        for tx in range(tx0, tx1+1):
            if kind == 'dem':
                im = fetch(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png", os.path.join(CACHE, f"dem_{z}_{tx}_{ty}.png"))
                a = np.asarray(im.convert('RGB')).astype(np.float64)
                row.append(a[:, :, 0]*256+a[:, :, 1]+a[:, :, 2]/256-32768)
            else:
                im = fetch(f"https://tiles.maps.eox.at/wmts/1.0.0/{kind}/default/g/{z}/{ty}/{tx}.jpg", os.path.join(CACHE, f"{kind}_{z}_{tx}_{ty}.jpg"))
                row.append(np.asarray(im.convert('RGB')))
        rows.append(np.concatenate(row, 1))
    return np.concatenate(rows, 0), tx0, ty0


def bilinear(img, px, py):
    h, w = img.shape[:2]
    px = np.clip(px, 0, w-1.001); py = np.clip(py, 0, h-1.001)
    x0 = np.floor(px).astype(int); y0 = np.floor(py).astype(int); fx = px-x0; fy = py-y0
    if img.ndim == 3:
        fx = fx[..., None]; fy = fy[..., None]
    return (img[y0, x0]*(1-fx)*(1-fy)+img[y0, x0+1]*fx*(1-fy)+img[y0+1, x0]*(1-fx)*fy+img[y0+1, x0+1]*fx*fy)


# ------------------------------------------------------------ DXT1 encoder (numpy, bbox endpoints + inset)
def _565(c):
    c = np.clip(c, 0, 255).astype(np.int32)
    return ((c[..., 0] >> 3) << 11) | ((c[..., 1] >> 2) << 5) | (c[..., 2] >> 3)


def _from565(v):
    r = ((v >> 11) & 31)*255//31; g = ((v >> 5) & 63)*255//63; b = (v & 31)*255//31
    return np.stack([r, g, b], -1).astype(np.float32)


def dxt1_level(rgb):
    h, w, _ = rgb.shape
    allb = rgb.reshape(h//4, 4, w//4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    return b''.join(_dxt1_blocks(allb[i:i+65536].astype(np.float32)) for i in range(0, len(allb), 65536))


def _dxt1_blocks(bl):
    mn = bl.min(1); mx = bl.max(1); inset = (mx-mn)/16
    mn = mn+inset; mx = mx-inset
    c0 = _565(mx); c1 = _565(mn)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    eq = c0 == c1
    p0 = _from565(c0); p1 = _from565(c1)
    pal = np.stack([p0, p1, (2*p0+p1)/3, (p0+2*p1)/3], 1)       # (B,4,3)
    d = ((bl[:, :, None, :]-pal[:, None, :, :])**2).sum(-1)      # (B,16,4)
    idx = d.argmin(-1).astype(np.uint32)
    idx[eq] = 0
    bits = (idx << (2*np.arange(16, dtype=np.uint32))).sum(1).astype(np.uint32)
    out = np.zeros((len(bl), 2), np.uint32)
    out[:, 0] = c0.astype(np.uint32) | (c1.astype(np.uint32) << 16)
    out[:, 1] = bits
    return out.astype('<u4').tobytes()


def make_dds_dxt1(rgb):
    h, w, _ = rgb.shape
    levels = []; img = Image.fromarray(rgb.astype(np.uint8))
    cur = rgb
    while True:
        hh, ww = cur.shape[:2]
        if hh < 4 or ww < 4:
            break
        levels.append(dxt1_level(cur))
        if hh == 4 or ww == 4:
            break
        img = img.resize((ww//2, hh//2), Image.BOX); cur = np.asarray(img)
    import struct
    hdr = bytearray(128)
    hdr[0:4] = b'DDS '
    struct.pack_into('<7I', hdr, 4, 124, 0x1|0x2|0x4|0x1000|0x20000|0x80000, h, w, len(levels[0]), 0, len(levels))
    struct.pack_into('<2I4s', hdr, 76, 32, 0x4, b'DXT1')
    struct.pack_into('<I', hdr, 108, 0x1000 | 0x400000 | 0x8)
    return bytes(hdr)+b''.join(levels)
