from kk2 import *
import kk2

# ---------------------------------------------------------------- far terrain meets near terrain
def _sample_near(kb, cs=4.0):
    """occupancy raster of near ground (1GRASS*/1ROAD*): dict cell->min y"""
    near = [n for n in F.mesh_list(kb) if n.name.startswith(('1GRASS', '1ROAD')) and len(n.idx)]
    S = np.concatenate([F.sample_tris(n.verts[:, :3].astype(np.float64), n.idx.reshape(-1, 3).astype(np.int64)) for n in near])
    c = np.floor(S[:, [0, 2]]/cs).astype(np.int64)
    key = c[:, 0]*F.KM+c[:, 1]
    o = np.lexsort((S[:, 1], key)); ks = key[o]; first = np.r_[True, ks[1:] != ks[:-1]]
    return near, dict(zip(ks[first].tolist(), S[o][first][:, 1].tolist())), cs


def _outer_boundary(kb, near, weld=0.02):
    Ps = []; Ts = []; off = 0
    for n in near:
        Ps.append(n.verts[:, :3].astype(np.float64)); T = n.idx.reshape(-1, 3).astype(np.int64); Ts.append(T+off); off += len(n.verts)
    P = np.concatenate(Ps); T = np.concatenate(Ts)
    tri_node = np.concatenate([[i]*(len(n.idx)//3) for i, n in enumerate(near)])
    q = np.round(P/weld).astype(np.int64); _, wid = np.unique(q, axis=0, return_inverse=True); wid = wid.ravel()
    W = wid[T]
    E = np.concatenate([W[:, [0, 1]], W[:, [1, 2]], W[:, [2, 0]]])
    Eraw = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    third = np.concatenate([W[:, 2], W[:, 0], W[:, 1]]); tri = np.tile(np.arange(len(W)), 3)
    Es = np.sort(E, 1); key = Es[:, 0]*(10**8)+Es[:, 1]
    u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    b = (cnt[inv] == 1) & (E[:, 0] != E[:, 1])
    pos = np.zeros((wid.max()+1, 3)); pos[wid] = P
    a = pos[E[b, 0]]; bb = pos[E[b, 1]]; c = pos[third[b]]
    d = bb[:, [0, 2]]-a[:, [0, 2]]; L = np.linalg.norm(d, axis=1)
    nrm = np.c_[d[:, 1], -d[:, 0]]/np.maximum(L, 1e-9)[:, None]
    mid = (a[:, [0, 2]]+bb[:, [0, 2]])/2
    s = np.sign(((mid-c[:, [0, 2]])*nrm).sum(1)); s[s == 0] = 1; nrm *= s[:, None]
    THn = TriH(near, cs=20.0)
    outer = np.array([L_ > 1e-3 and len(THn.hs(*(m_+n_*1.5))) == 0 for m_, n_, L_ in zip(mid, nrm, L)])
    return dict(a=a[outer], b=bb[:, :][outer], n=nrm[outer], raw=Eraw[b][outer], tri_node=tri_node[tri[b]][outer], P=P)


def _edt(occ_mask, cs):
    """approx euclidean distance (m) to occupied cells, 8-neighbour chamfer two-pass"""
    INF = 1e9
    D = np.where(occ_mask, 0.0, INF)
    h, w = D.shape; d1 = cs; d2 = cs*math.sqrt(2)
    for _ in range(2):
        for y in range(h):
            row = D[y]
            if y > 0:
                up = D[y-1]
                row = np.minimum(row, up+d1)
                row[1:] = np.minimum(row[1:], up[:-1]+d2); row[:-1] = np.minimum(row[:-1], up[1:]+d2)
            for x in range(1, w):
                if row[x-1]+d1 < row[x]: row[x] = row[x-1]+d1
            D[y] = row
        D = D[::-1, ::-1]
    return D


def far_fix(kb, log, refine_r=520.0, blend_r=320.0, hide=2.5, below_edge=0.35, skirt_drop=5.0):
    near, occ, cs = _sample_near(kb)
    far_nodes = get(kb, 'FAR_terr')
    THf0 = TriH(far_nodes+get(kb, 'FAR_ring'), cs=100.0)
    # distance raster (20 m) over the far area
    allF = np.concatenate([n.verts[:, :3] for n in far_nodes]).astype(np.float64)
    R = 20.0; x0 = allF[:, 0].min()-R; z0 = allF[:, 2].min()-R
    W_ = int((allF[:, 0].max()-x0)/R)+2; H_ = int((allF[:, 2].max()-z0)/R)+2
    occM = np.zeros((H_, W_), bool)
    keys = np.array(list(occ.keys()), np.int64)
    cx = np.floor_divide(keys, F.KM); cz = keys-cx*F.KM
    # keys were built as cx*KM+cz with possibly negative cz -> recover robustly
    fix = cz > F.KM//2; cz[fix] -= F.KM; cx[fix] += 1
    wx = ((cx+0.5)*cs-x0)/R; wz = ((cz+0.5)*cs-z0)/R
    ok = (wx >= 0) & (wx < W_) & (wz >= 0) & (wz < H_)
    occM[wz[ok].astype(int), wx[ok].astype(int)] = True
    D = _edt(occM, R)

    def dist_at(P):
        ix = np.clip(((P[:, 0]-x0)/R).astype(int), 0, W_-1); iz = np.clip(((P[:, 2]-z0)/R).astype(int), 0, H_-1)
        return D[iz, ix]

    def occ_min(P, r=2):
        out = np.full(len(P), np.nan)
        c0 = np.floor(P[:, [0, 2]]/cs).astype(np.int64)
        for i, (a, b) in enumerate(c0):
            best = None
            for dx in range(-r, r+1):
                for dz in range(-r, r+1):
                    v = occ.get(int((a+dx)*F.KM+(b+dz)))
                    if v is not None and (best is None or v < best): best = v
            if best is not None: out[i] = best
        return out

    ob = _outer_boundary(kb, near)
    # boundary samples every ~5 m with delta to the ORIGINAL far surface
    bs = []
    for a, b in zip(ob['a'], ob['b']):
        L = np.linalg.norm(b[[0, 2]]-a[[0, 2]]); k = max(1, int(L/5))
        for t in (np.arange(k)+0.5)/k:
            p = a+(b-a)*t; hf = THf0.h(p[0], p[2])
            if hf is not None:
                bs.append((p[0], p[2], (p[1]-below_edge)-hf))
    bs = np.array(bs)
    bkey = defaultdict(list)
    for i, (x, z, _) in enumerate(bs): bkey[(int(x//100), int(z//100))].append(i)

    def delta_at(P):
        out = np.zeros(len(P)); wsum = np.zeros(len(P))
        for j, p in enumerate(P):
            cand = []
            kx, kz = int(p[0]//100), int(p[2]//100)
            for dx in range(-4, 5):
                for dz in range(-4, 5): cand += bkey.get((kx+dx, kz+dz), [])
            if not cand: continue
            Q = bs[cand]; d = np.hypot(Q[:, 0]-p[0], Q[:, 1]-p[2])
            o = np.argsort(d)[:12]; w = 1/(d[o]**2+400)
            out[j] = (w*Q[o, 2]).sum()/w.sum(); wsum[j] = d[o].min()
        return out, wsum

    stats = dict(nodes_in=len(far_nodes), verts_in=int(sum(len(n.verts) for n in far_nodes)))
    new_nodes = []
    for n in far_nodes:
        V = n.verts.astype(np.float64); T = n.idx.reshape(-1, 3).astype(np.int64)
        for level in range(2):
            dv = dist_at(V[:, :3])
            mark = (dv[T] < refine_r - level*120).any(1)
            if not mark.any(): break
            mid = {}; newV = [V]; nv = len(V)
            def m_(i, j):
                nonlocal nv
                k = (min(i, j), max(i, j))
                if k not in mid:
                    mid[k] = nv; nv += 1; newV.append(((V[i]+V[j])/2)[None])
                return mid[k]
            NT = []
            for t, mk in zip(T, mark):
                if not mk: NT.append(t); continue
                a, b, c = t; ab = m_(a, b); bc = m_(b, c); ca = m_(c, a)
                NT += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
            V = np.concatenate(newV); T = np.array(NT, np.int64)
        # heights
        P = V[:, :3]; dv = dist_at(P)
        c4 = np.floor(P[:, [0, 2]]/cs).astype(np.int64)
        inside = np.array([any(occ.get(int((a+dx)*F.KM+(b+dz))) is not None for dx in (-1, 0, 1) for dz in (-1, 0, 1)) for a, b in c4]) | (dv <= R*0.75)
        band = dv < blend_r
        if band.any():
            dl, dmin = delta_at(P[band])
            t = np.clip(1-dmin/blend_r, 0, 1); f = t*t*(3-2*t)
            f[inside[band]] = 1.0
            P[band, 1] += f*dl
        if inside.any():
            om = occ_min(P[inside], r=1)
            miss = np.isnan(om)
            if miss.any(): om[miss] = occ_min(P[inside][miss], r=5)
            okm = ~np.isnan(om); yi = P[inside, 1]
            _, dmi = delta_at(P[inside]); dmi[dmi == 0] = 1e9
            depth = np.clip((dmi-25.0)/60.0, 0, 1)*hide + 0.4
            yi[okm] = np.minimum(yi[okm], om[okm]-depth[okm]); P[inside, 1] = yi
        V[:, :3] = P
        # uv from the material's linear mapping
        V[:, 6] = 4.39560440e-05*V[:, 0]+0.42989012; V[:, 7] = 9.85221675e-05*V[:, 2]-0.54975369
        # split into <=60000-vertex chunks
        order = np.argsort(V[T].mean(1)[:, 0])
        Ts = T[order]; start = 0; part = 0
        while start < len(Ts):
            end = start; used = {}
            while end < len(Ts) and len(used) < 59997:
                for v in Ts[end]: used.setdefault(int(v), len(used))
                end += 1
            sub = Ts[start:end]; ids = np.array(list(used.keys()))
            remap = np.zeros(len(V), np.int64); remap[ids] = np.arange(len(ids))
            nn = _clone_mesh(n, f"{n.name}_R{part}", V[ids].astype(np.float32), remap[sub].ravel())
            new_nodes.append(nn); part += 1; start = end
    _recompute_normals(new_nodes)
    parent = _parent_of(kb.root, far_nodes[0])
    for n in far_nodes: parent.children.remove(n)
    parent.children += new_nodes
    # skirts on the outer boundary of the near ground
    sk = _skirts(kb, near, ob, skirt_drop)
    parent.children += sk
    stats.update(nodes_out=len(new_nodes), verts_out=int(sum(len(n.verts) for n in new_nodes)),
                 boundary_samples=len(bs), skirt_quads=int(sum(len(n.idx) for n in sk)//12), skirt_nodes=len(sk))
    log['far_fix'] = stats
    return stats


def _parent_of(root, node):
    st = [root]
    while st:
        p = st.pop()
        if node in p.children: return p
        st += p.children


def _clone_mesh(src, name, verts, idx):
    n = kn5lib.Node(); n.type = 2; n.name = name; n.active = src.active
    n.cast, n.vis, n.transp = src.cast, src.vis, src.transp
    n.verts = np.ascontiguousarray(verts, np.float32); n.idx = np.ascontiguousarray(idx, np.uint16)
    n.mat = src.mat; n.layer = src.layer; n.lodin = src.lodin; n.lodout = src.lodout
    n.bc = src.bc; n.br = src.br; n.rend = src.rend; n.children = []; n.dirty = True
    return n


def _recompute_normals(nodes):
    allP = np.concatenate([n.verts[:, :3] for n in nodes]).astype(np.float64)
    q = np.round(allP/0.05).astype(np.int64); _, wid = np.unique(q, axis=0, return_inverse=True); wid = wid.ravel()
    acc = np.zeros((wid.max()+1, 3)); off = 0; spans = []
    for n in nodes:
        T = n.idx.reshape(-1, 3).astype(np.int64); P = n.verts[:, :3].astype(np.float64)
        N = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]])
        if (N[:, 1] < 0).mean() > 0.5: N = -N
        for k in range(3): np.add.at(acc, wid[off+T[:, k]], N)
        spans.append((off, len(P))); off += len(P)
    acc /= np.maximum(np.linalg.norm(acc, axis=1), 1e-9)[:, None]
    for n, (o, l) in zip(nodes, spans):
        n.verts[:, 3:6] = acc[wid[o:o+l]].astype(np.float32); n.dirty = True


def _skirts(kb, near, ob, drop):
    by_node = defaultdict(list)
    for i, ni in enumerate(ob['tri_node']): by_node[int(ni)].append(i)
    offs = np.cumsum([0]+[len(n.verts) for n in near])
    out = []
    for ni, ids in by_node.items():
        src = near[ni]; Vs = []; Is = []
        for i in ids:
            ra, rb = ob['raw'][i]; va = src.verts[ra-offs[ni]].copy(); vb = src.verts[rb-offs[ni]].copy()
            nrm = np.array([ob['n'][i][0], 0, ob['n'][i][1]], np.float32)
            ca = va.copy(); cb = vb.copy()
            for v in (ca, cb):
                v[0] += nrm[0]*1.2; v[2] += nrm[2]*1.2; v[1] -= drop
                v[7] += 0.0005
            for v in (va, vb, ca, cb): v[3:6] = nrm
            base = len(Vs); Vs += [va, vb, ca, cb]
            Is += [base, base+2, base+1, base+1, base+2, base+3]
            Is += [base, base+1, base+2, base+1, base+3, base+2]   # double-sided
            if len(Vs) > 59990:
                out.append(_clone_mesh(src, f"1SKIRT_{grp(src.name)}_{len(out)}", np.array(Vs), np.array(Is))); Vs = []; Is = []
        if Vs:
            out.append(_clone_mesh(src, f"1SKIRT_{grp(src.name)}_{len(out)}", np.array(Vs), np.array(Is)))
    for n in out:
        n.name = n.name.replace('1SKIRT', 'SKIRT')   # not physics (no leading digit)
    return out


def qa_far(kb):
    near, occ, cs = _sample_near(kb)
    ob = _outer_boundary(kb, near)
    THf = TriH(get(kb, 'FAR_terr')+get(kb, 'FAR_ring'), cs=100.0)
    gaps = []; nofar = 0
    for a, b, nn in zip(ob['a'], ob['b'], ob['n']):
        m = (a+b)/2; q = m[[0, 2]]+nn*3
        h = THf.h(q[0], q[1])
        if h is None: nofar += 1; continue
        gaps.append(h-m[1])
    g = np.array(gaps)
    # far poking through near ground
    S = []
    for k, y in list(occ.items())[::23]:
        cx = k//F.KM; cz = k-cx*F.KM
        if cz > F.KM//2: cz -= F.KM; cx += 1
        S.append(((cx+0.5)*cs, (cz+0.5)*cs, y))
    poke = 0; pmax = 0.0
    for x, z, y in S:
        h = THf.h(x, z)
        if h is not None and h > y+0.05:
            poke += 1; pmax = max(pmax, h-y)
    return dict(outer_edges=len(ob['a']), no_far_outside=nofar, gap_abs_gt2m=int((np.abs(g) > 2).sum()),
                gap_p5_p95=np.percentile(g, [5, 95]).round(2).tolist() if len(g) else None,
                poke_samples=poke, poke_of=len(S), poke_max_m=round(pmax, 2))


def fill_far_holes(kb, log, step=10.0, search=250.0):
    """Fill gaps in FAR_terr that are not covered by near ground (e.g. beyond the end of the temple road)."""
    near, occ, cs = _sample_near(kb)
    far_nodes = [n for n in F.mesh_list(kb) if n.name.startswith('FAR_terr')]
    THf = TriH(far_nodes, cs=100.0)
    allF = np.concatenate([n.verts[:, :3] for n in far_nodes]).astype(np.float64)
    def covered(x, z, r=2):
        a, b = int(np.floor(x/cs)), int(np.floor(z/cs))
        return any(occ.get((a+dx)*F.KM+(b+dz)) is not None for dx in range(-r, r+1, 2) for dz in range(-r, r+1, 2))
    xs = np.arange(allF[:, 0].min()+10, allF[:, 0].max(), 20); zs = np.arange(allF[:, 2].min()+10, allF[:, 2].max(), 20)
    hole = [(x, z) for x in xs for z in zs if THf.h(x, z) is None and not covered(x, z)]
    if not hole:
        log['far_holes'] = dict(cells=0); return log['far_holes']
    hole = np.array(hole)
    # cluster bbox per 400 m block
    blocks = defaultdict(list)
    for x, z in hole: blocks[(int(x//400), int(z//400))].append((x, z))
    ob = _outer_boundary(kb, near)
    src_pts = [allF]
    bp = np.r_[ob['a'], ob['b']].copy(); bp[:, 1] -= 0.35; src_pts.append(bp)
    SP = np.concatenate(src_pts)
    made = []; cells = 0
    tmpl = far_nodes[0]
    Vs = []; Is = []
    for key, pts in blocks.items():
        pts = np.array(pts); x0, z0 = pts.min(0)-40; x1, z1 = pts.max(0)+40
        gx = np.arange(x0, x1+step, step); gz = np.arange(z0, z1+step, step)
        need = np.zeros((len(gz), len(gx)), bool)
        for j, z in enumerate(gz):
            for i, x in enumerate(gx):
                need[j, i] = THf.h(x, z) is None
        # dilate by 2 cells so the patch tucks under neighbours
        for _ in range(2):
            nd = need.copy(); nd[1:] |= need[:-1]; nd[:-1] |= need[1:]; nd[:, 1:] |= need[:, :-1]; nd[:, :-1] |= need[:, 1:]; need = nd
        vid = -np.ones((len(gz), len(gx)), int)
        for j in range(len(gz)-1):
            for i in range(len(gx)-1):
                if need[j, i] or need[j+1, i] or need[j, i+1] or need[j+1, i+1]:
                    for (jj, ii) in ((j, i), (j+1, i), (j, i+1), (j+1, i+1)):
                        if vid[jj, ii] < 0:
                            x, z = gx[ii], gz[jj]
                            d = np.hypot(SP[:, 0]-x, SP[:, 2]-z); m = d < search
                            if not m.any(): m = d <= np.sort(d)[8]
                            w = 1/(d[m]**2+100); y = (w*SP[m, 1]).sum()/w.sum()
                            hf = THf.h(x, z)
                            if hf is not None: y = hf - 0.3     # under existing far: stay just below
                            ny = occ.get(int(np.floor(x/cs))*F.KM+int(np.floor(z/cs)))
                            if ny is not None: y = min(y, ny - 0.5)
                            v = np.zeros(11, np.float32); v[0:3] = (x, y, z); v[3:6] = (0, 1, 0)
                            v[6] = 4.39560440e-05*x+0.42989012; v[7] = 9.85221675e-05*z-0.54975369; v[8] = 1
                            vid[jj, ii] = len(Vs); Vs.append(v)
                    a, b, c, d_ = vid[j, i], vid[j, i+1], vid[j+1, i], vid[j+1, i+1]
                    Is += [a, c, b, b, c, d_]
                    cells += 1
    nn = _clone_mesh(tmpl, 'FAR_terr_fill', np.array(Vs), np.array(Is))
    # winding: make it face up like the rest
    T = nn.idx.reshape(-1, 3).astype(int); P = nn.verts[:, :3]
    N = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]])
    ref = far_nodes[0]; Tr = ref.idx.reshape(-1, 3).astype(int); Pr = ref.verts[:, :3]
    Nr = np.cross(Pr[Tr[:, 1]]-Pr[Tr[:, 0]], Pr[Tr[:, 2]]-Pr[Tr[:, 0]])
    if np.sign(np.median(N[:, 1])) != np.sign(np.median(Nr[:, 1])):
        nn.idx = T[:, [0, 2, 1]].ravel().astype(np.uint16)
    _parent_of(kb.root, far_nodes[0]).children.append(nn)
    _recompute_normals(far_nodes+[nn])
    log['far_holes'] = dict(cells=int(len(hole)), patch_quads=cells, patch_verts=len(Vs))
    return log['far_holes']


def close_shells(kb, log, prefixes=('1WALL_rock',), sink=0.4, min_gap=0.15):
    """Rock cut faces float up to ~10 m above the ground: add rock-textured skirts from every open edge down
    into the ground and a back face, so they read as solid rock from every side."""
    ground = TriH([n for n in F.mesh_list(kb) if n.name.startswith(('1GRASS', '1ROAD', 'FAR_terr'))], cs=10.0)
    added = 0; quads = 0; parent = None
    for n in [m for m in F.mesh_list(kb) if m.name.startswith(prefixes)]:
        parent = parent or _parent_of(kb.root, n)
        V = n.verts; T = n.idx.reshape(-1, 3).astype(np.int64); P = V[:, :3].astype(np.float64)
        q = np.round(P/0.01).astype(np.int64); _, wid = np.unique(q, axis=0, return_inverse=True); wid = wid.ravel()
        W = wid[T]; E = np.concatenate([W[:, [0, 1]], W[:, [1, 2]], W[:, [2, 0]]]); Er = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        Es = np.sort(E, 1); key = Es[:, 0]*10**7+Es[:, 1]; u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        bnd = Er[(cnt[inv] == 1) & (E[:, 0] != E[:, 1])]
        # uv per metre
        e = Er[:2000]; dp = np.linalg.norm(P[e[:, 0]]-P[e[:, 1]], axis=1); du = np.linalg.norm(V[e[:, 0], 6:8]-V[e[:, 1], 6:8], axis=1)
        uvpm = float(np.median(du[dp > 0.1]/dp[dp > 0.1])) if (dp > 0.1).any() else 0.1
        Vs = []; Is = []
        for a, b in bnd:
            va = V[a].copy(); vb = V[b].copy(); ca = va.copy(); cb = vb.copy(); ok = True
            for top, bot in ((va, ca), (vb, cb)):
                g = ground.h(float(top[0]), float(top[2]))
                if g is None: ok = False; break
                bot[1] = min(top[1], g) - sink
                bot[7] += (top[1]-bot[1])*uvpm
            if not ok or max(va[1]-ca[1], vb[1]-cb[1]) < min_gap + sink: continue
            d = np.array([vb[2]-va[2], 0, -(vb[0]-va[0])], np.float32); d /= (np.linalg.norm(d)+1e-9)
            for v in (va, vb, ca, cb): v[3:6] = d
            k = len(Vs); Vs += [va, vb, ca, cb]
            Is += [k, k+2, k+1, k+1, k+2, k+3, k, k+1, k+2, k+1, k+3, k+2]
            quads += 1
        # back faces of the rock itself
        k0 = len(Vs); back = V.copy(); back[:, 3:6] *= -1
        Vs += list(back); Is += list((T[:, [0, 2, 1]]+k0).ravel())
        if len(Vs) > 65000: continue
        nn = _clone_mesh(n, 'SKIRT_' + n.name[1:], np.array(Vs, np.float32), np.array(Is))
        parent.children.append(nn); added += 1
    log['rock_shells'] = dict(meshes=added, skirt_quads=quads)
    return log['rock_shells']
