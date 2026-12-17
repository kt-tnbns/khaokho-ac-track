"""Satellite backdrop for Khao Kho FAR_terr / FAR_ring (Sentinel-2 cloudless by EOX, CC BY-NC-SA 4.0)."""
import math, time
import numpy as np
from PIL import Image
import geo

LAT0, LON0 = 16.7636, 101.1487
DX, DZ = -3856.87, 1140.65          # fitted against terrarium DEM (std 16 m @ z11), roads verified on imagery
MPDLAT = math.pi/180*geo.R_EARTH
MPDLON = MPDLAT*math.cos(math.radians(LAT0))
LAYER = 's2cloudless-2021_3857'
ATTRIB = "Sentinel-2 cloudless 2021 - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2021), CC BY-NC-SA 4.0"
MAPS = {  # material texture -> (u = ua*x+ub, v = va*z+vb, size, zoom)
    'ground_far.dds': (4.39560440e-05, 0.42989012, 9.85221675e-05, -0.54975369, (4096, 2048), 14),
    'ground_ring.dds': (1.97160883e-05, 0.46884858, 2.62329486e-05, -0.51364113, (4096, 4096), 13),
}


def xz2ll(x, z):
    return LON0+(x+DX)/MPDLON, LAT0+(-z+DZ)/MPDLAT


def grade(rgb, gamma=0.88, gain=1.06, sat=1.10, warm=1.02):
    x = (rgb/255.0).clip(0, 1)**gamma*gain
    lum = (x*np.array([0.299, 0.587, 0.114])).sum(-1, keepdims=True)
    x = lum+(x-lum)*sat
    x[..., 0] *= warm
    return (x*255).clip(0, 255)


def texture(name, layer=LAYER, **gk):
    ua, ub, va, vb, (W, H), z = MAPS[name]
    u = (np.arange(W)+0.5)/W; v = (np.arange(H)+0.5)/H-1.0
    X = (u-ub)/ua; Z = (v-vb)/va
    lon, _ = xz2ll(X, 0*X); _, lat = xz2ll(0*Z, Z)
    img, tx0, ty0 = geo.mosaic(layer, z, lon.min(), lat.min(), lon.max(), lat.max())
    px, _ = geo.lonlat_to_tile(lon, np.full_like(lon, LAT0), z); _, py = geo.lonlat_to_tile(np.full_like(lat, LON0), lat, z)
    px = (px-tx0)*256-0.5; py = (py-ty0)*256-0.5
    out = np.zeros((H, W, 3), np.float32); imf = img.astype(np.float32)
    for r0 in range(0, H, 256):
        PX, PY = np.meshgrid(px, py[r0:r0+256])
        out[r0:r0+256] = geo.bilinear(imf, PX, PY)
    return grade(out, **gk).astype(np.uint8)


def apply(kb, log, **gk):
    t0 = time.time(); done = {}
    for name in MAPS:
        t = kb.tex(name)
        if t is None: continue
        rgb = texture(name, **gk)
        t[2] = geo.make_dds_dxt1(rgb)
        Image.fromarray(rgb).resize((1024, rgb.shape[0]*1024//rgb.shape[1])).save(
            rf"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work\sat_{name[:-4]}.jpg", quality=88)
        done[name] = dict(size=rgb.shape[:2], MB=round(len(t[2])/1e6, 1))
    log['satellite'] = dict(layer=LAYER, textures=done, s=round(time.time()-t0, 1), attribution=ATTRIB)
    return log['satellite']
