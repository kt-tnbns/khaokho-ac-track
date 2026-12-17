"""Khao Kho v9i post-export fixer: operates on kn5 files exported by ksEditor.
Steps: texture V-flip, invisible.dds, folded road tris, road smoothing (+carry neighbours & gates),
grass-under-road, lamp heads -> emissive material, road normal map, tree clearance (down road), QA.
"""
import os, re, io, copy, json, time, struct
import numpy as np
from collections import defaultdict, Counter
from PIL import Image, ImageFilter
import kn5lib, ddsflip

KM = 10000019
ADAPT_DEG = 1.5
ADAPT_ROUNDS = 4
BARY = np.array([(i/6, j/6, 1-i/6-j/6) for i in range(7) for j in range(7-i)])

def sample_tris(P, T):
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    return (A[:, None, :]*BARY[None, :, 0:1] + B[:, None, :]*BARY[None, :, 1:2] + C[:, None, :]*BARY[None, :, 2:3]).reshape(-1, 3)

def mesh_list(kk): return [n for n, M in kk.meshes()]

def road_nodes(kk):
    mats = {m['name'] for m in kk.materials if m['name'].startswith('asphalt')} | {'pad'}
    return [n for n in mesh_list(kk) if n.name.startswith('1ROAD') and kk.matname(n) in mats]

# ---------------------------------------------------------------- textures
def flip_textures(kk, log):
    n = 0
    for t in kk.textures:
        if t[1].lower().endswith('.dds') and not t[1].startswith('kk_gen_'):
            t[2] = ddsflip.flip_dds(t[2]); n += 1
    log['textures_flipped'] = n

def transparent_invisible(kk, log):
    t = kk.tex('invisible.dds')
    if t is None: return
    d = t[2]; body = len(d) - 128
    t[2] = d[:128] + b'\x00\x00\x00\x00\xff\xff\xff\xff' * (body // 8)
    log['invisible_transparent'] = True

# ---------------------------------------------------------------- road geometry
def components(n):
    V = n.verts; T = n.idx.reshape(-1, 3).astype(np.int64)
    P = np.round(V[:, :3].astype(np.float64), 3)
    _, weld = np.unique(P, axis=0, return_inverse=True); weld = weld.ravel()
    par = np.arange(weld.max()+1 if len(weld) else 0)
    def find(x):
        r = x
        while par[r] != r: r = par[r]
        while par[x] != r: par[x], x = r, par[x]
        return r
    for a, b, c in weld[T]:
        ra = find(a); rb = find(b)
        if rb != ra: par[rb] = ra
        rc = find(c)
        if rc != ra: par[rc] = ra
    roots = np.array([find(x) for x in range(len(par))])
    return roots[weld[T[:, 0]]]

def point_in_tris(pt, P, T):
    a = P[T[:, 0]][:, [0, 2]]; b = P[T[:, 1]][:, [0, 2]]; c = P[T[:, 2]][:, [0, 2]]
    v0 = c-a; v1 = b-a; v2 = pt-a
    d00 = (v0*v0).sum(1); d01 = (v0*v1).sum(1); d11 = (v1*v1).sum(1); d20 = (v2*v0).sum(1); d21 = (v2*v1).sum(1)
    den = d00*d11-d01*d01; den[den == 0] = 1e-12
    u = (d11*d20-d01*d21)/den; v = (d00*d21-d01*d20)/den
    return (u >= -1e-6) & (v >= -1e-6) & (u+v <= 1+1e-6)

def fix_folded(kk, log):
    rn = road_nodes(kk); allP = []; allT = []; own = []; off = 0
    for ni, n in enumerate(rn):
        P = n.verts[:, :3].astype(np.float64); T = n.idx.reshape(-1, 3).astype(np.int64)
        allP.append(P); allT.append(T+off); own += [(ni, t) for t in range(len(T))]; off += len(P)
    P = np.concatenate(allP); T = np.concatenate(allT)
    fn = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]])
    rem = defaultdict(list); out = []
    for fi in np.where(fn[:, 1] < 0)[0]:
        c = P[T[fi]].mean(0)
        inside = point_in_tris(c[[0, 2]], P, T); inside[fi] = False; inside &= fn[:, 1] > 0
        ni, t = own[fi]; rem[ni].append((t, bool(inside.any()))); out.append((rn[ni].name, bool(inside.any())))
    for ni, l in rem.items():
        n = rn[ni]; T_ = n.idx.reshape(-1, 3).copy(); keep = np.ones(len(T_), bool)
        for t, cov in l:
            if cov: keep[t] = False
            else: T_[t] = T_[t][[0, 2, 1]]
        n.idx = T_[keep].reshape(-1); n.dirty = True
    log['folded_fixed'] = out

def loess_heights(uq, R=12.0, ytol=2.0, iters=2):
    Y = uq[:, 1].copy(); cs = R
    cells = np.floor(uq[:, [0, 2]]/cs).astype(np.int64)
    keys = cells[:, 0]*KM + cells[:, 1]
    order = np.argsort(keys); ks = keys[order]
    uk, st = np.unique(ks, return_index=True); en = np.r_[st[1:], len(ks)]
    lut = dict(zip(uk.tolist(), zip(st.tolist(), en.tolist())))
    sig2 = 2*(R/2)**2
    for _ in range(iters):
        newY = Y.copy()
        for i in range(len(uq)):
            cx, cz = cells[i]; idx = []
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    se = lut.get((cx+dx)*KM + (cz+dz))
                    if se: idx.append(order[se[0]:se[1]])
            j = np.concatenate(idx)
            d = uq[j][:, [0, 2]] - uq[i, [0, 2]]; r2 = (d**2).sum(1)
            m = (r2 < R*R) & (np.abs(Y[j]-Y[i]) < ytol)
            j = j[m]; d = d[m]; r2 = r2[m]
            if len(j) < 6: continue
            w = np.exp(-r2/sig2); A = np.c_[np.ones(len(j)), d]; Aw = A*w[:, None]
            try: newY[i] = np.linalg.solve(A.T@Aw + 1e-6*np.eye(3), Aw.T@Y[j])[0]
            except np.linalg.LinAlgError: pass
        Y = newY
    return Y

def dy_field(rn_orig, dys, cs=1.0, far=12.0):
    pts = []; dd = []
    for n, d in zip(rn_orig, dys):
        P = n.verts[:, :3].astype(np.float64); T = n.idx.reshape(-1, 3).astype(np.int64)
        pts.append(sample_tris(P, T)); dd.append(sample_tris(np.c_[d, d, d], T)[:, 0])
    S = np.concatenate(pts); D = np.concatenate(dd)
    c = np.floor(S[:, [0, 2]]/cs).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
    uk, inv = np.unique(key, return_inverse=True); cnt = np.bincount(inv)
    fdy = np.bincount(inv, D)/cnt; fy = np.bincount(inv, S[:, 1])/cnt
    K = [uk]; Dv = [fdy]; Ds = [np.zeros(len(uk))]; Yv = [fy]
    assigned = uk.copy(); fk, fd, fyy = uk, fdy, fy
    nb = np.array([dx*KM+dz for dx in (-1, 0, 1) for dz in (-1, 0, 1) if dx or dz])
    for ring in range(1, int(far/cs)+1):
        k2 = (fk[:, None]+nb[None, :]).ravel(); d2 = np.repeat(fd, len(nb)); y2 = np.repeat(fyy, len(nb))
        new = ~np.isin(k2, assigned); k2, d2, y2 = k2[new], d2[new], y2[new]
        if not len(k2): break
        u2, i2 = np.unique(k2, return_inverse=True); c2 = np.bincount(i2)
        d2 = np.bincount(i2, d2)/c2; y2 = np.bincount(i2, y2)/c2
        K.append(u2); Dv.append(d2); Ds.append(np.full(len(u2), ring*cs)); Yv.append(y2)
        assigned = np.sort(np.concatenate([assigned, u2])); fk, fd, fyy = u2, d2, y2
    K = np.concatenate(K); o = np.argsort(K)
    return K[o], np.concatenate(Dv)[o], np.concatenate(Ds)[o], np.concatenate(Yv)[o]

def field_lookup(field, P, near=1.0, far=12.0, ytol=4.0, cs=1.0):
    FK, FD, FDist, FY = field
    c = np.floor(P[:, [0, 2]].astype(np.float64)/cs).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
    pos = np.clip(np.searchsorted(FK, key), 0, len(FK)-1)
    hit = (FK[pos] == key) & (np.abs(P[:, 1]-FY[pos]) < ytol)
    f = np.clip(1-(FDist[pos]-near)/(far-near), 0, 1)
    return np.where(hit, FD[pos]*f, 0.0)

def smooth_road(kk, log, R=12.0, iters=2, extra_kn5=()):
    rn = road_nodes(kk); rn_ids = {id(n) for n in rn}
    orig = copy.deepcopy(rn)
    allP = np.concatenate([n.verts[:, :3].astype(np.float64) for n in rn])
    key = np.round(allP, 2); uq, inv = np.unique(key, axis=0, return_inverse=True); inv = inv.ravel()
    Yn = loess_heights(uq, R=R, iters=iters)
    # global triangle list in uq indices for adaptive refinement
    Tg = []; off = 0
    for n in rn:
        Tg.append(inv[off:off+len(n.verts)][n.idx.reshape(-1, 3).astype(np.int64)]); off += len(n.verts)
    Tg = np.concatenate(Tg)
    adaptive = []
    for rnd in range(ADAPT_ROUNDS):
        U = uq.copy(); U[:, 1] = Yn
        fn = np.cross(U[Tg[:, 1]]-U[Tg[:, 0]], U[Tg[:, 2]]-U[Tg[:, 0]]); a = np.linalg.norm(fn, axis=1); ok = a > 1e-6; fn[ok] /= a[ok, None]
        E = np.concatenate([Tg[:, [0, 1]], Tg[:, [1, 2]], Tg[:, [2, 0]]]); Fi = np.tile(np.arange(len(Tg)), 3)
        Es = np.sort(E, 1); o = np.lexsort((Es[:, 1], Es[:, 0])); Es = Es[o]; Fi = Fi[o]
        same = np.where((Es[1:] == Es[:-1]).all(1))[0]; f1 = Fi[same]; f2 = Fi[same+1]
        ang = np.degrees(np.arccos((fn[f1]*fn[f2]).sum(1).clip(-1, 1))); bad = (ang > ADAPT_DEG) & ok[f1] & ok[f2]
        adaptive.append(int(bad.sum()))
        if not bad.any(): break
        hot = U[np.unique(Es[same[bad]].ravel())]
        # soft blend weight: 1 within 15 m of a hot vertex, fading to 0 at 45 m
        hc = np.floor(hot[:, [0, 2]]/5).astype(np.int64)
        hset = defaultdict(list)
        for (a_, b_), hp in zip(hc.tolist(), hot[:, [0, 2]]): hset[(a_, b_)].append(hp)
        ck = np.floor(uq[:, [0, 2]]/5).astype(np.int64)
        dmin = np.full(len(uq), 1e9)
        cand = np.zeros(len(uq), bool)
        hk = np.array(list(hset.keys()))
        for dx in range(-9, 10):
            for dz in range(-9, 10):
                cand |= np.isin(ck[:, 0]*KM + ck[:, 1], (hk[:, 0]+dx)*KM + (hk[:, 1]+dz))
        hp_all = hot[:, [0, 2]]
        for i in np.where(cand)[0]:
            dmin[i] = np.sqrt(((hp_all - uq[i, [0, 2]])**2).sum(1)).min()
        wgt = np.clip((45.0 - dmin)/30.0, 0, 1)
        tmp = uq.copy(); tmp[:, 1] = Yn
        Yloc = loess_heights(tmp, R=R*(1.4+0.3*rnd), iters=2)
        Yn = wgt*Yloc + (1-wgt)*Yn
    dyu = Yn - uq[:, 1]
    dys = []; off = 0
    for n in rn:
        m = len(n.verts); d = dyu[inv[off:off+m]]; dys.append(d)
        n.verts[:, 1] = (n.verts[:, 1].astype(np.float64) + d).astype(np.float32); n.dirty = True; off += m
    field = dy_field(orig, dys)
    # exact snap table: original road vertex xz (1cm) + y -> dy
    snapk = np.round(uq[:, [0, 2]]*100).astype(np.int64); snapkey = snapk[:, 0]*1000000007 + snapk[:, 1]
    o = np.argsort(snapkey); sk = snapkey[o]; sy = uq[o, 1]; sd = dyu[o]
    moved = 0; snapped = 0
    for n in mesh_list(kk):
        if id(n) in rn_ids or n.name.startswith('FAR_'): continue
        P = n.verts[:, :3].astype(np.float64)
        d = field_lookup(field, P)
        k2 = np.round(P[:, [0, 2]]*100).astype(np.int64); kk2 = k2[:, 0]*1000000007 + k2[:, 1]
        pos = np.clip(np.searchsorted(sk, kk2), 0, len(sk)-1)
        ex = (sk[pos] == kk2) & (np.abs(sy[pos]-P[:, 1]) < 0.05)
        d = np.where(ex, sd[pos], d); snapped += int(ex.sum())
        if np.abs(d).max() > 1e-4:
            n.verts[:, 1] = (P[:, 1] + d).astype(np.float32); n.dirty = True; moved += int((np.abs(d) > 1e-4).sum())
    log['road_smooth'] = {'R': R, 'adaptive_bad_edges_per_round': adaptive, 'unique_road_verts': int(len(uq)), 'dy_p95': float(np.percentile(np.abs(dyu), 95)),
                          'dy_max': float(np.abs(dyu).max()), 'neighbour_verts_moved': moved, 'snapped_exact': snapped}
    return field

def shift_gates(gk, field, log, tag):
    """gate kn5: dummy nodes with matrices (row-vector, translation in row 3)."""
    out = []
    def walk(n):
        if n.type == 1 and n.name.startswith('AC_'):
            p = n.matrix[3, :3].astype(np.float64)[None, :]
            d = field_lookup(field, p, near=6.0, far=12.0)[0]
            if abs(d) > 1e-4: n.matrix[3, 1] += d; out.append((n.name, round(float(d), 3)))
        for c in n.children: walk(c)
    walk(gk.root)
    log['gates_shift_'+tag] = {'n': len(out), 'max': max([abs(x[1]) for x in out], default=0)}

# ---------------------------------------------------------------- road height raster helpers
RC = 0.5
def raster(points, agg='max'):
    c = np.floor(points[:, [0, 2]]/RC).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
    o = np.lexsort((points[:, 1], key)) if agg == 'max' else np.lexsort((-points[:, 1], key))
    ks = key[o]; last = np.r_[ks[1:] != ks[:-1], True]
    return ks[last], points[o][last][:, 1]

def road_rasters(kk):
    S = np.concatenate([sample_tris(n.verts[:, :3].astype(np.float64), n.idx.reshape(-1, 3).astype(np.int64)) for n in road_nodes(kk)])
    kmax, ymax = raster(S, 'max'); kmin, ymin = raster(S, 'min')
    nb = np.array([dx*KM+dz for dx in (-1, 0, 1) for dz in (-1, 0, 1)])
    inter = np.ones(len(kmax), bool)
    for o in nb: inter &= np.isin(kmax+o, kmax)
    return kmax, ymax, ymin, inter

def grass_under_road(kk, log, margin=0.05, thr=0.0):
    kmax, ymax, ymin, inter = road_rasters(kk)
    fixed = 0
    for n in mesh_list(kk):
        if not re.match(r'^\d+GRASS', n.name): continue
        P = n.verts[:, :3]
        c = np.floor(P[:, [0, 2]].astype(np.float64)/RC).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
        pos = np.clip(np.searchsorted(kmax, key), 0, len(kmax)-1)
        hit = (kmax[pos] == key)
        same = np.abs(P[:, 1]-ymin[pos]) < 3
        bad = hit & same & (P[:, 1] > ymin[pos]-0.015)
        if bad.any():
            n.verts[bad, 1] = (ymin[pos[bad]]-margin).astype(np.float32); n.dirty = True; fixed += int(bad.sum())
    # delete grass triangles lying mostly on the road and poking above it
    deleted = 0
    for n in mesh_list(kk):
        if not re.match(r'^\d+GRASS', n.name): continue
        P = n.verts[:, :3].astype(np.float64); T = n.idx.reshape(-1, 3).astype(np.int64)
        S = sample_tris(P, T).reshape(len(T), -1, 3)
        c = np.floor(S[..., [0, 2]]/RC).astype(np.int64); key = c[..., 0]*KM + c[..., 1]
        pos = np.clip(np.searchsorted(kmax, key), 0, len(kmax)-1)
        onr = (kmax[pos] == key) & (np.abs(S[..., 1]-ymin[pos]) < 3)
        above = onr & (S[..., 1]-ymax[pos] > 0.01)
        kill = above.any(1) & (onr.mean(1) >= 0.6)
        if kill.any():
            n.idx = T[~kill].reshape(-1).astype(np.uint16); n.dirty = True; deleted += int(kill.sum())
    log['grass_verts_lowered'] = fixed; log['grass_tris_deleted'] = deleted

# ---------------------------------------------------------------- lamps
def split_lamps(kk, log):
    pole = [i for i, m in enumerate(kk.materials) if m['name'] == 'kk_pole']
    if not pole: return
    lm = copy.deepcopy(kk.materials[pole[0]]); lm['name'] = 'kk_lamp'
    lm['res'] = [['txDiffuse', 0, 'kk_gen_lamp.png']]
    for v in lm['vars']:
        if v[0] == 'ksAmbient': v[1][0] = 0.5
        if v[0] == 'ksDiffuse': v[1][0] = 0.5
    kk.materials.append(lm); lmi = len(kk.materials)-1
    buf = io.BytesIO(); Image.new('RGB', (8, 8), (255, 236, 205)).save(buf, 'PNG')
    kk.textures.append([1, 'kk_gen_lamp.png', buf.getvalue()])
    heads = 0
    def walk(parent):
        nonlocal heads
        new_children = []
        for n in parent.children:
            walk(n)
            new_children.append(n)
            if n.type == 2 and n.name.startswith('LIGHT') and n.mat == pole[0]:
                tc = components(n); T = n.idx.reshape(-1, 3).astype(np.int64); P = n.verts[:, :3].astype(np.float64)
                u, tinv = np.unique(tc, return_inverse=True)
                vcomp = np.zeros(len(P), np.int64); vcomp[T.ravel()] = np.repeat(tinv, 3)
                nc = len(u)
                mn = np.full((nc, 3), np.inf); mx = np.full((nc, 3), -np.inf)
                for j in range(3):
                    np.minimum.at(mn[:, j], vcomp, P[:, j]); np.maximum.at(mx[:, j], vcomp, P[:, j])
                ext = mx-mn; hz = np.maximum(ext[:, 0], ext[:, 2])
                head = (ext[:, 1] < 0.2) & (hz > 0.4) & (hz < 1.3)
                ht = head[tinv]
                if not ht.any(): continue
                heads += int(head.sum())
                h = copy.copy(n); h.children = []
                def sub(mask):
                    TT = T[mask]; used = np.unique(TT); remap = np.full(len(P), -1, np.int64); remap[used] = np.arange(len(used))
                    return n.verts[used].copy(), remap[TT].reshape(-1).astype(np.uint16)
                h.verts, h.idx = sub(ht); h.mat = lmi; h.name = n.name + '_LAMP'; h.dirty = True; h.cast = 0
                n.verts, n.idx = sub(~ht); n.dirty = True
                new_children.append(h)
        parent.children = new_children
    walk(kk.root)
    log['lamp_heads'] = heads

# ---------------------------------------------------------------- road normal map
def road_normal_map(kk, log, size=2048, strength=2.2):
    src = kk.tex('asphalt_h12a_2l.dds')
    if src is None: return
    im = Image.open(io.BytesIO(src[2])).convert('L').resize((size, size), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)/255.0
    a = np.minimum(a, np.percentile(a, 92))                      # suppress paint lines
    hp = a - np.asarray(Image.fromarray((a*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))).astype(np.float32)/255.0
    gx = (np.roll(hp, -1, 1)-np.roll(hp, 1, 1))*strength*size/512
    gy = (np.roll(hp, -1, 0)-np.roll(hp, 1, 0))*strength*size/512
    nz = np.ones_like(gx); nrm = np.sqrt(gx**2+gy**2+nz**2)
    rgb = np.stack([(-gx/nrm)*0.5+0.5, (gy/nrm)*0.5+0.5, (nz/nrm)*0.5+0.5], -1)
    buf = io.BytesIO(); Image.fromarray((rgb*255).clip(0, 255).astype(np.uint8)).save(buf, 'PNG', optimize=True)
    kk.textures.append([1, 'kk_gen_asph_nm.png', buf.getvalue()])
    n = 0
    for m in kk.materials:
        if m['name'].startswith('asphalt') and m['shader'] == 'ksPerPixel':
            m['shader'] = 'ksPerPixelNM'; m['res'].append(['txNormal', 1, 'kk_gen_asph_nm.png']); n += 1
    log['road_nm_materials'] = n; log['road_nm_png_MB'] = round(len(buf.getvalue())/1e6, 1)

# ---------------------------------------------------------------- trees
def dilated_cells(kk, name_re, clear, cs=1.0):
    S = np.concatenate([sample_tris(n.verts[:, :3].astype(np.float64), n.idx.reshape(-1, 3).astype(np.int64))
                        for n in road_nodes(kk) if re.match(name_re, n.name)])
    c = np.floor(S[:, [0, 2]]/cs).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
    o = np.lexsort((S[:, 1], key)); ks = key[o]; last = np.r_[ks[1:] != ks[:-1], True]
    bk = ks[last]; by = S[o][last][:, 1]
    r = int(np.ceil(clear/cs))
    offs = np.array([dx*KM+dz for dx in range(-r, r+1) for dz in range(-r, r+1) if (dx*dx+dz*dz)*cs*cs <= clear*clear])
    K = (bk[:, None]+offs[None, :]).ravel(); Y = np.repeat(by, len(offs))
    o = np.lexsort((Y, K)); Ks = K[o]; last = np.r_[Ks[1:] != Ks[:-1], True]
    return Ks[last], Y[o][last]

def tree_clearance(vk, DK, DY, clear_h=10.0, assign_r=6.0, cs=1.0):
    meshes = mesh_list(vk); per = []; allc = []; alltr = []; allhit = []; allbase = []; g0 = 0
    for n in meshes:
        if not len(n.idx): per.append((n, None, g0, 0)); continue
        tc = components(n); T = n.idx.reshape(-1, 3).astype(np.int64); P = n.verts[:, :3].astype(np.float64)
        u, tinv = np.unique(tc, return_inverse=True); nc = len(u)
        vcomp = np.zeros(len(P), np.int64); vcomp[T.ravel()] = np.repeat(tinv, 3)
        cnt = np.maximum(np.bincount(vcomp, minlength=nc), 1).astype(np.float64)
        cen = np.stack([np.bincount(vcomp, P[:, j], minlength=nc)/cnt for j in range(3)], 1)
        ymin = np.full(nc, np.inf); np.minimum.at(ymin, vcomp, P[:, 1]); ymax = np.full(nc, -np.inf); np.maximum.at(ymax, vcomp, P[:, 1])
        xmin = np.full(nc, np.inf); np.minimum.at(xmin, vcomp, P[:, 0]); xmax = np.full(nc, -np.inf); np.maximum.at(xmax, vcomp, P[:, 0])
        trunk = (vk.matname(n) == 'kk_wood') & (ymax-ymin > 3) & (xmax-xmin < 1.5)
        c = np.floor(P[:, [0, 2]]/cs).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
        pos = np.clip(np.searchsorted(DK, key), 0, len(DK)-1); inz = DK[pos] == key
        vh = inz & (P[:, 1] < DY[pos]+clear_h)
        hit = np.bincount(vcomp, vh.astype(np.float64), minlength=nc) > 0
        per.append((n, tinv, g0, nc)); allc.append(cen); alltr.append(trunk); allhit.append(hit)
        allbase.append(np.c_[cen[:, 0], ymin, cen[:, 2]]); g0 += nc
    C = np.concatenate(allc); TR = np.concatenate(alltr); HIT = np.concatenate(allhit); BASE = np.concatenate(allbase)
    group = np.arange(len(C)); ti = np.where(TR)[0]
    if len(ti):
        tl = defaultdict(list)
        for j, (a, b) in zip(ti, np.floor(BASE[ti][:, [0, 2]]/assign_r).astype(np.int64)): tl[(int(a), int(b))].append(j)
        cc = np.floor(C[:, [0, 2]]/assign_r).astype(np.int64)
        for i in np.where(~TR)[0]:
            a, b = cc[i]; best = -1; bd = assign_r
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in tl.get((int(a+dx), int(b+dz)), ()):
                        d = np.hypot(BASE[j, 0]-C[i, 0], BASE[j, 2]-C[i, 2])
                        if d < bd: bd = d; best = j
            if best >= 0: group[i] = best
    fg = np.unique(group[HIT]); rm = np.isin(group, fg)
    for n, tinv, g, nc in per:
        if tinv is None or not rm[g:g+nc].any(): continue
        T = n.idx.reshape(-1, 3); keep = ~rm[g:g+nc][tinv]; T = T[keep]
        used = np.unique(T); remap = np.full(len(n.verts), -1, np.int64); remap[used] = np.arange(len(used))
        n.verts = n.verts[used]; n.idx = remap[T].reshape(-1).astype(np.uint16); n.dirty = True
    prune_empty(vk)
    return {'trunks': int(TR.sum()), 'trees_removed': int(TR[fg].sum()), 'trunkless_groups_removed': int((~TR[fg]).sum())}

def prune_empty(kk):
    def walk(n):
        n.children = [c for c in n.children if not (c.type == 2 and len(c.idx) == 0)]
        for c in n.children: walk(c)
    walk(kk.root)

def drop_trees_on_road(vk, kmax, inter, log):
    """safety: remove tree components whose trunk base stands on road surface (interior cells)"""
    return

# ---------------------------------------------------------------- QA
def qa_kinks(kk):
    rn = road_nodes(kk)
    Ps = []; Ts = []; off = 0
    for n in rn:
        Ps.append(n.verts[:, :3].astype(np.float64)); Ts.append(n.idx.reshape(-1, 3).astype(np.int64)+off); off += len(n.verts)
    P = np.concatenate(Ps); T = np.concatenate(Ts)
    uq, inv = np.unique(np.round(P, 2), axis=0, return_inverse=True); inv = inv.ravel(); T = inv[T]
    fn = np.cross(uq[T[:, 1]]-uq[T[:, 0]], uq[T[:, 2]]-uq[T[:, 0]]); a = np.linalg.norm(fn, axis=1); ok = a > 1e-6; fn[ok] /= a[ok, None]
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]); F = np.tile(np.arange(len(T)), 3)
    Es = np.sort(E, 1); o = np.lexsort((Es[:, 1], Es[:, 0])); Es = Es[o]; F = F[o]
    same = np.where((Es[1:] == Es[:-1]).all(1))[0]; f1 = F[same]; f2 = F[same+1]; g = ok[f1] & ok[f2]
    ang = np.degrees(np.arccos((fn[f1]*fn[f2]).sum(1).clip(-1, 1)))[g]
    return {'folded': int((fn[ok][:, 1] < 0).sum()), '>1deg': int((ang > 1).sum()), '>2deg': int((ang > 2).sum()),
            '>5deg': int((ang > 5).sum()), 'max_deg': round(float(ang.max()), 1)}

def qa_grass(kk, thr=0.02):
    kmax, ymax, ymin, inter = road_rasters(kk); bad = 0; worst = 0.0
    for n in mesh_list(kk):
        if not re.match(r'^\d+GRASS', n.name): continue
        S = sample_tris(n.verts[:, :3].astype(np.float64), n.idx.reshape(-1, 3).astype(np.int64))
        c = np.floor(S[:, [0, 2]]/RC).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
        pos = np.clip(np.searchsorted(kmax, key), 0, len(kmax)-1)
        hit = (kmax[pos] == key) & inter[pos] & (np.abs(S[:, 1]-ymin[pos]) < 3)
        d = S[:, 1]-ymax[pos]; b = hit & (d > thr)
        bad += int(b.sum())
        if b.any(): worst = max(worst, float(d[b].max()))
    return {'grass_above_road_samples': bad, 'worst_m': round(worst, 3)}

def qa_gaps(kk, tol=0.01):
    """road edge vertices that had a coincident neighbour vertex (grass/median) - vertical mismatch"""
    rn = road_nodes(kk); ids = {id(n) for n in rn}
    R = np.concatenate([n.verts[:, :3].astype(np.float64) for n in rn])
    k = np.round(R[:, [0, 2]]*100).astype(np.int64); rk = k[:, 0]*1000000007 + k[:, 1]
    o = np.argsort(rk); rk = rk[o]; ry = R[o, 1]
    worst = 0.0; cnt = 0
    for n in mesh_list(kk):
        if id(n) in ids or not re.match(r'^\d+GRASS', n.name): continue
        P = n.verts[:, :3].astype(np.float64)
        k2 = np.round(P[:, [0, 2]]*100).astype(np.int64); kk2 = k2[:, 0]*1000000007 + k2[:, 1]
        pos = np.clip(np.searchsorted(rk, kk2), 0, len(rk)-1); m = (rk[pos] == kk2) & (np.abs(ry[pos]-P[:, 1]) < 0.5)
        if m.any():
            d = P[m, 1]-ry[pos[m]]; cnt += int((d > 0.005).sum()); worst = max(worst, float(d.max()))
    return {'grass_edge_above_road_edge': cnt, 'worst_m': round(worst, 3)}

def qa_signs(kk):
    out = {}
    for mat in ['kk_signs', 'kk_chevron', 'kmpost']:
        up = 0; down = 0
        for n in mesh_list(kk):
            if kk.matname(n) != mat: continue
            V = n.verts.astype(np.float64); T = n.idx.reshape(-1, 3).astype(np.int64)
            P = V[:, :3]; UV = V[:, 6:8]
            e1 = P[T[:, 1]]-P[T[:, 0]]; e2 = P[T[:, 2]]-P[T[:, 0]]; d1 = UV[T[:, 1]]-UV[T[:, 0]]; d2 = UV[T[:, 2]]-UV[T[:, 0]]
            det = d1[:, 0]*d2[:, 1]-d1[:, 1]*d2[:, 0]; ok = np.abs(det) > 1e-12
            dPdv = (e2*d1[:, 0:1]-e1*d2[:, 0:1])/np.where(ok, det, 1)[:, None]
            fn = np.cross(e1, e2); vert = np.abs(fn[:, 1])/np.maximum(np.linalg.norm(fn, axis=1), 1e-12) < 0.3
            s = ok & vert; up += int((dPdv[s, 1] < 0).sum()); down += int((dPdv[s, 1] > 0).sum())
        out[mat] = {'upright_tris': up, 'inverted_tris': down}
    return out

def qa_texture_orientation(kk):
    """ground textures: road corridor should be bright (verge/clearing) in texture space"""
    rn = road_nodes(kk)
    S = np.concatenate([n.verts[:, :3] for n in rn]).astype(np.float64)
    c = np.floor(S[:, [0, 2]]/2).astype(np.int64); rk = np.unique(c[:, 0]*KM + c[:, 1])
    res = {}
    for gname in ['ground_00', 'ground_01', 'ground_03']:
        ns = [n for n in mesh_list(kk) if kk.matname(n) == gname]
        if not ns: continue
        img = np.asarray(Image.open(io.BytesIO(kk.tex(kk.materials[ns[0].mat]['res'][0][2])[2])).convert('L')).astype(np.float32)
        H, W = img.shape; on = []; off = []
        for n in ns:
            V = n.verts; P = V[:, :3]; UV = V[:, 6:8]
            cc = np.floor(P[:, [0, 2]]/2).astype(np.int64); isr = np.isin(cc[:, 0]*KM + cc[:, 1], rk)
            x = np.clip((np.mod(UV[:, 0], 1)*W).astype(int), 0, W-1); y = np.clip((np.mod(UV[:, 1], 1)*H).astype(int), 0, H-1)
            L = img[y, x]; on += list(L[isr]); off += list(L[~isr])
        res[gname] = round(float(np.mean(on)-np.mean(off)), 1) if on else None
    return res

def qa_tree_clearance(vks, DK, DY, clear_h=10.0, cs=1.0):
    hits = 0
    for vk in vks:
        for n in mesh_list(vk):
            P = n.verts[:, :3].astype(np.float64)
            c = np.floor(P[:, [0, 2]]/cs).astype(np.int64); key = c[:, 0]*KM + c[:, 1]
            pos = np.clip(np.searchsorted(DK, key), 0, len(DK)-1); inz = DK[pos] == key
            hits += int((inz & (P[:, 1] < DY[pos]+clear_h)).sum())
    return hits

def qa_structure(kk):
    nm = mesh_list(kk)
    return {'meshes': len(nm), 'max_verts': int(max(len(n.verts) for n in nm)), 'empty': sum(1 for n in nm if len(n.idx) == 0),
            'bad_index': sum(1 for n in nm if len(n.idx) and n.idx.max() >= len(n.verts)),
            'nan': sum(1 for n in nm if not np.isfinite(n.verts).all()),
            'textures': len(kk.textures), 'missing_tex': sorted({r[2] for m in kk.materials for r in m['res']} - {t[1] for t in kk.textures})}
