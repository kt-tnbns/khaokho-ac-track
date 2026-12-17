"""Round 3: distant 3D trees, DEM normal maps for far terrain, helpers."""
from kk2 import *
import kk2, kk2_far, geo, sat, io, math
from PIL import Image, ImageFilter

VEG_SRC = B.OUT  # cleared veg kn5 (round-1 output)


def tree_groups(vk):
    """Return list of trees: dict(trunk=(node, vmask), leaves=[(node, vmask)], base=xyz, top)."""
    trunks = []; leaves = []
    for n in F.mesh_list(vk):
        if not len(n.idx): continue
        vc, k = components_verts(n); P = n.verts[:, :3]
        for ci in range(k):
            m = vc == ci; Q = P[m]
            rec = dict(node=n, mask=m, xz=Q[:, [0, 2]].mean(0), ymin=float(Q[:, 1].min()), ymax=float(Q[:, 1].max()), nv=int(m.sum()))
            (trunks if vk.matname(n) == 'kk_wood' else leaves).append(rec)
    TX = np.array([t['xz'] for t in trunks])
    cell = defaultdict(list)
    for i, t in enumerate(trunks): cell[(int(t['xz'][0]//8), int(t['xz'][1]//8))].append(i)
    trees = [dict(trunk=t, leaves=[]) for t in trunks]
    for l in leaves:
        a, b = int(l['xz'][0]//8), int(l['xz'][1]//8); best = None
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for i in cell.get((a+dx, b+dz), []):
                    d = np.linalg.norm(TX[i]-l['xz'])
                    if d < 6 and (best is None or d < best[0]): best = (d, i)
        if best: trees[best[1]]['leaves'].append(l)
    return trees


def extract_template(vk, tree):
    """Copy a tree's geometry into local space (base at origin). Returns dict mat->(verts, idx)."""
    base = np.array([tree['trunk']['xz'][0], tree['trunk']['ymin'], tree['trunk']['xz'][1]], np.float32)
    parts = defaultdict(lambda: [[], []])
    for c in [tree['trunk']]+tree['leaves']:
        n = c['node']; m = c['mask']; T = n.idx.reshape(-1, 3).astype(np.int64)
        keepT = T[m[T].all(1)]; ids = np.unique(keepT)
        remap = -np.ones(len(n.verts), np.int64); remap[ids] = np.arange(len(ids))
        V = n.verts[ids].copy(); V[:, :3] -= base
        mat = n.mat
        p = parts[mat]; off = sum(len(v) for v in p[0])
        p[0].append(V); p[1].append(remap[keepT]+off)
    return {mat: (np.concatenate(v), np.concatenate(i)) for mat, (v, i) in parts.items()}


def rotY(V, ang, s):
    c, si = math.cos(ang), math.sin(ang)
    R = np.array([[c, 0, -si], [0, 1, 0], [si, 0, c]], np.float32)
    out = V.copy()
    out[:, :3] = (V[:, :3]@R.T)*s
    out[:, 3:6] = V[:, 3:6]@R.T
    out[:, 8:11] = V[:, 8:11]@R.T
    return out


def dist_raster(kb, cs=10.0, margin=700.0):
    R = np.concatenate([n.verts[:, [0, 2]] for n in F.mesh_list(kb) if n.name.startswith('1ROAD')]).astype(np.float64)
    x0, z0 = R.min(0)-margin; x1, z1 = R.max(0)+margin
    W = int((x1-x0)/cs)+1; H = int((z1-z0)/cs)+1
    occ = np.zeros((H, W), bool)
    occ[((R[:, 1]-z0)/cs).astype(int), ((R[:, 0]-x0)/cs).astype(int)] = True
    D = kk2_far._edt(occ, cs)
    return dict(D=D, x0=x0, z0=z0, cs=cs, W=W, H=H)


def dr_at(dr, X, Z):
    ix = np.clip(((X-dr['x0'])/dr['cs']).astype(int), 0, dr['W']-1); iz = np.clip(((Z-dr['z0'])/dr['cs']).astype(int), 0, dr['H']-1)
    return dr['D'][iz, ix]


class SatSampler:
    def __init__(self, x0, z0, x1, z1, z=15, layer=sat.LAYER):
        lo0, la0 = sat.xz2ll(x0, z1); lo1, la1 = sat.xz2ll(x1, z0)
        self.img, self.tx0, self.ty0 = geo.mosaic(layer, z, min(lo0, lo1), min(la0, la1), max(lo0, lo1), max(la0, la1))
        self.z = z; self.imf = self.img.astype(np.float32)
        # 3x3 box blur for stability
        im = Image.fromarray(self.img).filter(ImageFilter.BoxBlur(1)); self.imb = np.asarray(im).astype(np.float32)

    def rgb(self, X, Z):
        lon, lat = sat.xz2ll(X, Z)
        px, py = geo.lonlat_to_tile(lon, lat, self.z)
        return geo.bilinear(self.imb, (px-self.tx0)*256-0.5, (py-self.ty0)*256-0.5)


def forest_score(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    lum = 0.3*r+0.59*g+0.11*b
    return lum, (g-r)


def pick_templates(vk, trees, n=16, seed=7):
    rng = np.random.default_rng(seed)
    cand = []
    for t in trees:
        if not t['leaves']: continue
        nv = t['trunk']['nv']+sum(l['nv'] for l in t['leaves'])
        h = max([t['trunk']['ymax']]+[l['ymax'] for l in t['leaves']])-t['trunk']['ymin']
        if 30 <= nv <= 110 and 9 <= h <= 24: cand.append((t, nv, h))
    sel = [cand[i] for i in rng.choice(len(cand), n, replace=False)]
    return [dict(geo=extract_template(vk, t), nv=nv, h=h) for t, nv, h in sel]


def place_far_trees(kb, dr, SS, d0=85.0, d1=450.0, spacing=13.0, seed=11):
    rng = np.random.default_rng(seed)
    X, Z = np.meshgrid(np.arange(dr['x0'], dr['x0']+dr['W']*dr['cs'], spacing), np.arange(dr['z0'], dr['z0']+dr['H']*dr['cs'], spacing))
    X = X.ravel()+rng.uniform(-0.45, 0.45, X.size)*spacing; Z = Z.ravel()+rng.uniform(-0.45, 0.45, Z.size)*spacing
    d = dr_at(dr, X, Z); m = (d > d0) & (d < d1); X, Z, d = X[m], Z[m], d[m]
    lum, gr = forest_score(SS.rgb(X, Z))
    p = np.clip((95-lum)/20, 0, 1)*np.clip((gr+2)/8, 0, 1)*np.interp(d, [d0, d1], [1.0, 0.65])
    keep = rng.random(len(X)) < p
    X, Z, d = X[keep], Z[keep], d[keep]
    near = TriH([n for n in F.mesh_list(kb) if n.name.startswith('1GRASS')], cs=20.0)
    far = TriH([n for n in F.mesh_list(kb) if n.name.startswith('FAR_')], cs=100.0)
    Y = np.full(len(X), np.nan)
    for i, (x, z) in enumerate(zip(X, Z)):
        h = near.h(x, z)
        if h is None: h = far.h(x, z)
        if h is not None: Y[i] = h
    ok = ~np.isnan(Y)
    return np.c_[X[ok], Y[ok]-0.3, Z[ok]], d[ok]


def build_far_veg(vk_src, templates, pos, dist, path, chunk=300.0, lodout=1800.0, seed=5):
    rng = np.random.default_rng(seed)
    k = vk_src
    tmpl_node = F.mesh_list(k)[0]
    # group instances per chunk
    cx = np.floor(pos[:, 0]/chunk).astype(int); cz = np.floor(pos[:, 2]/chunk).astype(int)
    ti = rng.integers(0, len(templates), len(pos)); ang = rng.uniform(0, 2*np.pi, len(pos))
    sc = np.interp(dist, [85, 450], [1.15, 1.6])*rng.uniform(0.85, 1.15, len(pos))
    hmax = np.array([t['h'] for t in templates])[ti]
    sc = np.minimum(sc, 24.0/hmax)
    groups = defaultdict(list)
    for i in range(len(pos)): groups[(cx[i], cz[i])].append(i)
    new = []; nverts = 0
    for (a, b), ids in groups.items():
        bufs = defaultdict(lambda: [[], [], 0])
        for i in ids:
            for mat, (V, I) in templates[ti[i]]['geo'].items():
                Vt = rotY(V, ang[i], sc[i]); Vt[:, :3] += pos[i].astype(np.float32)
                bb = bufs[mat]
                if bb[2]+len(Vt) > 65000:
                    new.append(_mk(tmpl_node, f"VEGFAR_{a}_{b}_{mat}_{len(new)}", mat, bb, lodout)); bufs[mat] = bb = [[], [], 0]
                bb[0].append(Vt); bb[1].append(I+bb[2]); bb[2] += len(Vt)
        for mat, bb in bufs.items():
            if bb[2]: new.append(_mk(tmpl_node, f"VEGFAR_{a}_{b}_{mat}_{len(new)}", mat, bb, lodout))
    nverts = sum(len(n.verts) for n in new)
    k.root.children = new
    k.save(path)
    return dict(trees=len(pos), meshes=len(new), verts=nverts, MB=round(os.path.getsize(path)/1e6, 1))


def _mk(tmpl, name, mat, bb, lodout):
    n = kk2_far._clone_mesh(tmpl, name, np.concatenate(bb[0]), np.concatenate(bb[1]).ravel())
    n.mat = int(mat); n.lodin = 0.0; n.lodout = float(lodout); n.cast = 0
    return n


def dem_grid(ua, ub, va, vb, W, H, z=13):
    u = (np.arange(W)+0.5)/W; v = (np.arange(H)+0.5)/H-1.0
    X = (u-ub)/ua; Z = (v-vb)/va
    lon, _ = sat.xz2ll(X, 0*X); _, lat = sat.xz2ll(0*Z, Z)
    dem, tx0, ty0 = geo.mosaic('dem', z, lon.min()-0.01, lat.min()-0.01, lon.max()+0.01, lat.max()+0.01)
    px, _ = geo.lonlat_to_tile(lon, np.full_like(lon, sat.LAT0), z); _, py = geo.lonlat_to_tile(np.full_like(lat, sat.LON0), lat, z)
    PX, PY = np.meshgrid((px-tx0)*256-0.5, (py-ty0)*256-0.5)
    return geo.bilinear(dem.astype(np.float64), PX, PY), X, Z


def blur(a, sigma_px):
    if sigma_px <= 0: return a
    r = int(3*sigma_px); k = np.exp(-0.5*(np.arange(-r, r+1)/sigma_px)**2); k /= k.sum()
    p = np.pad(a, r, mode='edge')
    p = np.apply_along_axis(lambda x: np.convolve(x, k, 'valid'), 1, p)
    p = np.apply_along_axis(lambda x: np.convolve(x, k, 'valid'), 0, p)
    return p


def terrain_nm(name, W, H, hp_sigma_m=None, strength=1.0, gsign=1.0, rsign=1.0, z=13, pre_blur=0.0):
    ua, ub, va, vb, _, _ = sat.MAPS[name]
    Hm, X, Z = dem_grid(ua, ub, va, vb, W, H, z)
    dx = abs(X[1]-X[0]); dz = abs(Z[1]-Z[0])
    if pre_blur: Hm = blur(Hm, pre_blur)
    if hp_sigma_m:
        Hm = Hm - blur(Hm, hp_sigma_m/dx)
    gx = np.gradient(Hm, axis=1)/dx*strength   # dh/dx (columns = +x)
    gz = np.gradient(Hm, axis=0)/dz*strength   # dh/dz (rows = +z)
    n = np.stack([-gx, np.ones_like(gx), -gz], -1); n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # tangent basis: T = -x (as exported), B = gsign*z, N = +y
    ts = np.stack([rsign*(-n[..., 0]), gsign*n[..., 2], n[..., 1]], -1)
    return ((ts*0.5+0.5)*255).clip(0, 255).astype(np.uint8)


def attach_nm(kb, matname, texname, rgb):
    dds = geo.make_dds_dxt1(rgb)
    t = kb.tex(texname)
    if t is None: kb.textures.append([1, texname, dds])
    else: t[2] = dds
    m = [x for x in kb.materials if x['name'] == matname][0]
    m['shader'] = 'ksPerPixelNM'
    m['res'] = [r for r in m['res'] if r[0] != 'txNormal']+[['txNormal', 1, texname]]


def fix_far_tangents(kb):
    for n in F.mesh_list(kb):
        if n.name.startswith(('FAR_', 'SKIRT_1GRASS')) or kb.matname(n) in ('ground_far', 'ground_ring'):
            N = n.verts[:, 3:6].astype(np.float64); T = np.tile([-1.0, 0, 0], (len(N), 1))
            T = T - (T*N).sum(1, keepdims=True)*N; T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
            n.verts[:, 8:11] = T.astype(np.float32); n.dirty = True


def road_dist_lowres(kb, ua, ub, va, vb, W=256, H=256):
    R = np.concatenate([n.verts[:, [0, 2]] for n in F.mesh_list(kb) if n.name.startswith('1ROAD')]).astype(np.float64)[::40]
    u = (np.arange(W)+0.5)/W; v = (np.arange(H)+0.5)/H-1.0
    X = (u-ub)/ua; Z = (v-vb)/va
    XX, ZZ = np.meshgrid(X, Z); P = np.c_[XX.ravel(), ZZ.ravel()]
    d = np.full(len(P), 1e12)
    for i in range(0, len(R), 200):
        Q = R[i:i+200]; d = np.minimum(d, ((P[:, None, :]-Q[None])**2).sum(-1).min(1))
    return np.sqrt(d).reshape(H, W)


def haze(rgb, dist, L=16000.0, fmax=0.5, color=(168, 184, 200), desat=0.35):
    f = np.clip(1-np.exp(-dist/L), 0, fmax)[..., None]
    x = rgb.astype(np.float32)
    lum = (x*np.array([0.299, 0.587, 0.114])).sum(-1, keepdims=True)
    x = x+(lum-x)*(f/fmax*desat)
    return (x*(1-f)+np.array(color, np.float32)*f).clip(0, 255).astype(np.uint8)


def sat_with_haze(kb, log, **hz):
    out = {}
    for name in sat.MAPS:
        t = kb.tex(name)
        ua, ub, va, vb, (W, H), _ = sat.MAPS[name]
        rgb = sat.texture(name)
        d = road_dist_lowres(kb, ua, ub, va, vb)
        dfull = np.asarray(Image.fromarray(d.astype(np.float32), mode='F').resize((W, H), Image.BILINEAR))
        rgb = haze(rgb, dfull, **hz)
        t[2] = geo.make_dds_dxt1(rgb)
        Image.fromarray(rgb).resize((1024, H*1024//W)).save(rf"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work\hz_{name[:-4]}.jpg", quality=85)
        out[name] = dict(dist_m=[int(d.min()), int(d.max())])
    log['sat_haze'] = dict(textures=out, attribution=sat.ATTRIB, **{k: v for k, v in hz.items()})


def luminance_nm(rgb, strength=2.0, sigma_px=6, rsign=-1.0, gsign=-1.0, size=2048):
    im = Image.fromarray(rgb).resize((size, size*rgb.shape[0]//rgb.shape[1]), Image.LANCZOS)
    a = np.asarray(im.convert('L')).astype(np.float32)/255.0
    hp = a-np.asarray(Image.fromarray((a*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma_px))).astype(np.float32)/255.0
    gx = np.gradient(hp, axis=1)*strength*size/256; gz = np.gradient(hp, axis=0)*strength*size/256
    n = np.stack([-gx, np.ones_like(gx), -gz], -1); n /= np.linalg.norm(n, axis=-1, keepdims=True)
    ts = np.stack([rsign*(-n[..., 0]), gsign*n[..., 2], n[..., 1]], -1)
    return ((ts*0.5+0.5)*255).clip(0, 255).astype(np.uint8)


def all_tangents_minus_x(kb, mats):
    for n in F.mesh_list(kb):
        if kb.matname(n) in mats:
            N = n.verts[:, 3:6].astype(np.float64); T = np.tile([-1.0, 0, 0], (len(N), 1))
            T = T-(T*N).sum(1, keepdims=True)*N; L = np.linalg.norm(T, axis=1, keepdims=True)
            T = np.where(L > 0.05, T/np.maximum(L, 1e-9), np.array([0.0, 0.0, 1.0]))
            n.verts[:, 8:11] = T.astype(np.float32); n.dirty = True


def terrain_normal_maps(kb, log, far_strength=1.6, ring_strength=1.6, near_strength=1.6):
    # DEM relief (high-passed so it adds to the coarse mesh shading)
    all_tangents_minus_x(kb, ('ground_far', 'ground_ring'))
    nmF = terrain_nm('ground_far.dds', 2048, 1024, hp_sigma_m=110, strength=far_strength, gsign=-1, rsign=-1)
    attach_nm(kb, 'ground_far', 'kk_far_nm.dds', nmF)
    nmR = terrain_nm('ground_ring.dds', 2048, 2048, hp_sigma_m=220, strength=ring_strength, gsign=-1, rsign=-1)
    attach_nm(kb, 'ground_ring', 'kk_ring_nm.dds', nmR)
    # near hills: canopy/rock micro relief from the (satellite-hybrid) colour texture
    done = []
    for i in range(9):
        mat = f'ground_0{i}'; tn = f'ground_0{i}.dds'
        if not any(m['name'] == mat for m in kb.materials): continue
        rgb = np.asarray(Image.open(io.BytesIO(kb.tex(tn)[2])).convert('RGB'))
        all_tangents_minus_x(kb, (mat,))
        attach_nm(kb, mat, f'kk_{mat}_nm.dds', luminance_nm(rgb, strength=near_strength))
        done.append(mat)
    log['terrain_nm'] = dict(far=nmF.shape[:2], ring=nmR.shape[:2], near=done, convention='R=+u, G=-v (verified in-game)')
