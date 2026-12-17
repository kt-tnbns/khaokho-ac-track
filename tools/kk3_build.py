"""Round-3 build in stages (each < 5 min). Stage outputs in work/out3."""
from kk3 import *
import kk3
OUT3 = r"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work\out3"
os.makedirs(OUT3, exist_ok=True)


def tint_rock(k, lg, gain=(1.30, 1.22, 1.12)):
    t = k.tex('kk_rock.dds'); im = np.asarray(Image.open(io.BytesIO(t[2])).convert('RGB')).astype(float)
    t[2] = geo.make_dds_dxt1((im*np.array(gain)).clip(0, 255).astype(np.uint8)); lg['rock_tint'] = gain


def stage1():
    lg = {}; k = kn5lib.KN5.load(os.path.join(B.OUT, 'khaokho_base.kn5'))
    fix_poles(k, lg); kk2_far.far_fix(k, lg, hide=8.0); kk2_far.fill_far_holes(k, lg); kk2_far.close_shells(k, lg); tint_rock(k, lg)
    k.save(os.path.join(OUT3, 's1.kn5')); json.dump(lg, open(os.path.join(OUT3, 's1.json'), 'w'), default=str); return lg


def stage2(**hz):
    lg = {}; k = kn5lib.KN5.load(os.path.join(OUT3, 's1.kn5'))
    sat_with_haze(k, lg, **hz)
    k.save(os.path.join(OUT3, 's2.kn5')); json.dump(lg, open(os.path.join(OUT3, 's2.json'), 'w'), default=str); return lg


def tex_lin_map(k, texname):
    for n in F.mesh_list(k):
        if n.name.startswith('1GRASS_terr_0') and k.materials[n.mat]['res'][0][2] == texname:
            V = n.verts.astype(float); A = np.c_[V[:, 0], V[:, 2], np.ones(len(V))]
            cu = np.linalg.lstsq(A, V[:, 6], rcond=None)[0]; cv = np.linalg.lstsq(A, V[:, 7], rcond=None)[0]
            return float(cu[0]), float(cu[2]), float(cv[1]), float(cv[2])


def sat_for_map(W, H, ua, ub, va, vb, z, layer=sat.LAYER):
    u = (np.arange(W)+0.5)/W; v = (np.arange(H)+0.5)/H-1.0
    X = (u-ub)/ua; Z = (v-vb)/va
    lon, _ = sat.xz2ll(X, 0*X); _, lat = sat.xz2ll(0*Z, Z)
    img, tx0, ty0 = geo.mosaic(layer, z, lon.min(), lat.min(), lon.max(), lat.max())
    px, _ = geo.lonlat_to_tile(lon, np.full_like(lon, sat.LAT0), z); _, py = geo.lonlat_to_tile(np.full_like(lat, sat.LON0), lat, z)
    px = (px-tx0)*256-0.5; py = (py-ty0)*256-0.5
    out = np.zeros((H, W, 3), np.float32); imf = img.astype(np.float32)
    for r0 in range(0, H, 256):
        PX, PY = np.meshgrid(px, py[r0:r0+256]); out[r0:r0+256] = geo.bilinear(imf, PX, PY)
    return out


def hybrid_ground(k, texname, k_detail=0.6, sigma_m=10.0, mix=0.9, z=15):
    t = k.tex(texname); im = Image.open(io.BytesIO(t[2])).convert('RGB'); W, H = im.size
    ua, ub, va, vb = tex_lin_map(k, texname)
    syn = np.asarray(im).astype(np.float32)
    mpp = 1/(abs(ua)*W); sig = float(max(1.0, sigma_m/mpp))
    blur_ = np.asarray(im.filter(ImageFilter.GaussianBlur(sig))).astype(np.float32)
    lum_ratio = ((syn+8)/(blur_+8)).mean(-1, keepdims=True)
    s = sat.grade(sat_for_map(W, H, ua, ub, va, vb, z), gamma=0.95, gain=1.0, sat=1.0, warm=1.0)
    s_low = np.asarray(Image.fromarray(s.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sig*0.5))).astype(np.float32)
    out = mix*(s_low*(lum_ratio**k_detail))+(1-mix)*syn
    return out.clip(0, 255).astype(np.uint8)


def p2(n): return 1 << int(round(math.log2(n)))


def stage3(names=None):
    lg = {}; k = kn5lib.KN5.load(os.path.join(OUT3, 's2.kn5')); done = []
    for i in range(9):
        name = f'ground_0{i}.dds'
        if names and name not in names: continue
        if k.tex(name) is None or tex_lin_map(k, name) is None: continue
        h = hybrid_ground(k, name); H_, W_ = h.shape[:2]
        h = np.asarray(Image.fromarray(h).resize((min(4096, p2(W_)), min(4096, p2(H_))), Image.LANCZOS))
        k.tex(name)[2] = geo.make_dds_dxt1(h); done.append(name)
    lg['hybrid_ground'] = done
    k.save(os.path.join(OUT3, 's3.kn5')); json.dump(lg, open(os.path.join(OUT3, 's3.json'), 'w')); return lg


def stage4(**kw):
    lg = {}; k = kn5lib.KN5.load(os.path.join(OUT3, 's3.kn5'))
    terrain_normal_maps(k, lg, **kw)
    k.save(os.path.join(OUT3, 's4.kn5')); json.dump(lg, open(os.path.join(OUT3, 's4.json'), 'w'), default=str); return lg


def merge_meshes(k, log, rules=(('1WALLINV', '1WALLINV_m'), ('1WALL_nj', '1WALL_njm'), ('1WALL_rock', '1WALL_rockm'), ('SKIRT_', 'SKIRT_m')), cell=1500.0, cap=60000):
    stats = {}
    for prefix, newp in rules:
        nodes = [n for n in F.mesh_list(k) if n.name.startswith(prefix) and len(n.idx)]
        groups = defaultdict(list)
        for n in nodes:
            c = n.verts[:, [0, 2]].mean(0)
            groups[(n.mat, n.cast, n.transp, int(c[0]//cell), int(c[1]//cell))].append(n)
        out = []
        for key, ns in groups.items():
            buf = [[], [], 0]
            def flush():
                if buf[2]:
                    m = kk2_far._clone_mesh(ns[0], f"{newp}_{len(out)}", np.concatenate(buf[0]), np.concatenate(buf[1]))
                    m.lodout = max(x.lodout for x in ns); m.lodin = 0.0; out.append(m)
                buf[0].clear(); buf[1].clear(); buf[2] = 0
            for n in ns:
                if buf[2]+len(n.verts) > cap: flush()
                buf[0].append(n.verts); buf[1].append(n.idx.astype(np.int64)+buf[2]); buf[2] += len(n.verts)
            flush()
        for n in nodes:
            par = kk2_far._parent_of(k.root, n); par.children.remove(n)
        k.root.children += out
        stats[prefix] = (len(nodes), len(out))
    log['merge'] = stats


def road_nm_dds(k, log, strength=1.0, size=2048):
    src = k.tex('asphalt_h12a_2l.dds')
    im = Image.open(io.BytesIO(src[2])).convert('L').resize((size, size), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)/255.0
    a = np.minimum(a, np.percentile(a, 92))
    hp = a-np.asarray(Image.fromarray((a*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))).astype(np.float32)/255.0
    gx = (np.roll(hp, -1, 1)-np.roll(hp, 1, 1))*strength*size/512; gy = (np.roll(hp, -1, 0)-np.roll(hp, 1, 0))*strength*size/512
    nz = np.ones_like(gx); nrm = np.sqrt(gx**2+gy**2+nz**2)
    rgb = np.stack([(-gx/nrm)*0.5+0.5, (gy/nrm)*0.5+0.5, (nz/nrm)*0.5+0.5], -1)
    dds = geo.make_dds_dxt1((rgb*255).clip(0, 255).astype(np.uint8))
    k.textures = [t for t in k.textures if t[1] != 'kk_gen_asph_nm.png']+[[1, 'kk_gen_asph_nm.dds', dds]]
    for m in k.materials:
        for r in m['res']:
            if r[2] == 'kk_gen_asph_nm.png': r[2] = 'kk_gen_asph_nm.dds'
    log['road_nm'] = dict(strength=strength, size=size, MB=round(len(dds)/1e6, 1))


def shrink_tex(k, log, name, size):
    t = k.tex(name); im = Image.open(io.BytesIO(t[2])).convert('RGB').resize((size, size), Image.LANCZOS)
    t[2] = geo.make_dds_dxt1(np.asarray(im)); log.setdefault('shrunk', []).append((name, size))


def stage5():
    lg = {}; k = kn5lib.KN5.load(os.path.join(OUT3, 's4.kn5'))
    road_nm_dds(k, lg); shrink_tex(k, lg, 'terrain4.dds', 256); merge_meshes(k, lg)
    k.save(os.path.join(OUT3, 's5.kn5')); json.dump(lg, open(os.path.join(OUT3, 's5.json'), 'w'), default=str); return lg
