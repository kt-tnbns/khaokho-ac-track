"""Round-2 fixes for Khao Kho: lamp poles in lanes, floating terrain edges, satellite backdrop."""
import sys, os, re, json, math, time, shutil
from collections import Counter, defaultdict
import numpy as np
sys.path.insert(0, r"C:\Users\tangg\AppData\Local\hermes\cache\scratch")
import khaokho_build as B
F = B.F
kn5lib = B.kn5lib
G = r"D:\SteamLibrary\steamapps\common\assettocorsa\content\tracks\khaokho_hillclimb"
WORK = r"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work"


def grp(name):
    return re.sub(r'_\d+(_SUB\d+)?$', '', name)


def get(kk, prefix):
    return [n for n in F.mesh_list(kk) if n.name.startswith(prefix)]


class TriH:
    """Exact triangle height lookup in XZ."""
    def __init__(self, nodes, cs=50.0):
        Ps = []; Ts = []; off = 0
        for n in nodes:
            if not len(n.idx):
                continue
            Ps.append(n.verts[:, :3].astype(np.float64)); Ts.append(n.idx.reshape(-1, 3).astype(np.int64) + off); off += len(n.verts)
        self.P = np.concatenate(Ps); self.T = np.concatenate(Ts); self.cs = cs
        A = self.P[self.T]
        mn = np.floor(A[:, :, [0, 2]].min(1)/cs).astype(int); mx = np.floor(A[:, :, [0, 2]].max(1)/cs).astype(int)
        self.g = defaultdict(list)
        for ti, (a, b) in enumerate(zip(mn, mx)):
            for x in range(a[0], b[0]+1):
                for z in range(a[1], b[1]+1):
                    self.g[(x, z)].append(ti)

    def hs(self, x, z):
        c = self.g.get((int(np.floor(x/self.cs)), int(np.floor(z/self.cs))))
        if not c:
            return np.zeros(0)
        T = self.T[c]; a = self.P[T[:, 0]]; b = self.P[T[:, 1]]; cc = self.P[T[:, 2]]
        v0 = cc[:, [0, 2]]-a[:, [0, 2]]; v1 = b[:, [0, 2]]-a[:, [0, 2]]; v2 = np.array([x, z])-a[:, [0, 2]]
        d00 = (v0*v0).sum(1); d01 = (v0*v1).sum(1); d11 = (v1*v1).sum(1); d20 = (v2*v0).sum(1); d21 = (v2*v1).sum(1)
        den = d00*d11-d01*d01; den = np.where(np.abs(den) < 1e-12, np.nan, den)
        u = (d11*d20-d01*d21)/den; v = (d00*d21-d01*d20)/den
        m = (u >= -1e-6) & (v >= -1e-6) & (u+v <= 1+1e-6)
        return a[m, 1]+u[m]*(cc[m, 1]-a[m, 1])+v[m]*(b[m, 1]-a[m, 1])

    def h(self, x, z, agg=max):
        r = self.hs(x, z)
        return agg(r) if len(r) else None


def components_verts(n):
    """vertex -> component id (connected via triangles)."""
    tc = F.components(n); T = n.idx.reshape(-1, 3).astype(np.int64)
    u, tinv = np.unique(tc, return_inverse=True)
    vc = np.full(len(n.verts), -1); vc[T.ravel()] = np.repeat(tinv, 3)
    return vc, len(u)


# ---------------------------------------------------------------- lamp poles
def fix_poles(kb, log, clear=0.9):
    """Move lamp units (pole + arm + heads) that stand on asphalt onto the median centre or off the road edge.
    Remove exact duplicates (two units at the same spot)."""
    roads = [n for n in F.mesh_list(kb) if n.name.startswith('1ROAD') and (kb.matname(n).startswith('asphalt') or kb.matname(n) == 'pad')]
    TH = TriH(roads, cs=10.0)
    meds = [n for n in F.mesh_list(kb) if n.name.startswith('1ROAD') and 'med' in n.name]
    MP = np.concatenate([n.verts[:, [0, 2]] for n in meds]).astype(np.float64)
    walls = [n for n in F.mesh_list(kb) if n.name.startswith('1WALL_nj') or n.name.startswith('1WALL_ext_nj')]
    WP = np.concatenate([n.verts[:, [0, 2]] for n in walls]).astype(np.float64) if walls else np.zeros((0, 2))
    allroad = np.concatenate([n.verts[:, :3] for n in roads]).astype(np.float64)
    ground = [n for n in F.mesh_list(kb) if n.name.startswith(('1GRASS', '1ROAD'))]
    THg = TriH(ground, cs=10.0)

    def on_asphalt(xz):
        return len(TH.hs(xz[0], xz[1])) > 0
    THm = TriH(meds, cs=10.0)

    def on_median(xz):
        return len(THm.hs(xz[0], xz[1])) > 0

    # collect units: pole components (tall) in kk_pole meshes, lamp-head components in kk_lamp meshes
    pole_nodes = [n for n in F.mesh_list(kb) if n.name.startswith('LIGHT') and kb.matname(n) in ('kk_pole', 'kk_lamp')]
    comps = []  # (node, vertex mask, centroid xz, is_pole, ymin, ymax)
    for n in pole_nodes:
        vc, k = components_verts(n)
        P = n.verts[:, :3].astype(np.float64)
        for ci in range(k):
            m = vc == ci
            Q = P[m]
            comps.append(dict(node=n, mask=m, xz=Q[:, [0, 2]].mean(0), ymin=Q[:, 1].min(), ymax=Q[:, 1].max(),
                              pole=(kb.matname(n) == 'kk_pole' and np.ptp(Q[:, 1]) > 4 and np.ptp(Q[:, 0]) < 1.5 and np.ptp(Q[:, 2]) < 1.5),
                              base=Q[np.argmin(Q[:, 1]), [0, 2]] if True else None))
    poles = [c for c in comps if c['pole']]
    others = [c for c in comps if not c['pole']]
    PX = np.array([p['xz'] for p in poles])
    # attach every non-pole component (arms, heads) to nearest pole within 14 m in XZ
    for c in others:
        d = np.linalg.norm(PX-c['xz'], axis=1); i = int(np.argmin(d))
        c['owner'] = i if d[i] < 14 else None
    units = [[p] for p in poles]
    for c in others:
        if c['owner'] is not None:
            units[c['owner']].append(c)
    # pole centre = mean XZ of the shaft bottom
    moved = 0; to_median = 0; to_edge = 0; dup_removed = 0; unresolved = []
    seen = {}
    removed_units = set()
    for ui, u in enumerate(units):
        key = tuple(np.round(u[0]['xz'], 0))
        if key in seen:
            removed_units.add(ui); dup_removed += 1
        else:
            seen[key] = ui
    deltas = {}
    for ui, u in enumerate(units):
        if ui in removed_units:
            continue
        p = u[0]['xz']
        if not on_asphalt(p):
            continue
        target = None
        # 1) median centre: median vertices within 9 m -> axis, centre line
        d = np.linalg.norm(MP-p, axis=1); m = d < 9
        if m.sum() >= 4:
            Q = MP[m]; C = Q-Q.mean(0); w, v = np.linalg.eigh(C.T@C); ax = v[:, 1]; perp = np.array([-ax[1], ax[0]])
            lat = (Q-p)@perp
            t = p+perp*(lat.min()+lat.max())/2
            if on_median(t) or not on_asphalt(t):
                target = t; to_median += 1
        if target is None:
            # 2) walk perpendicular to local road direction to the nearest edge, + clear
            R = allroad[np.linalg.norm(allroad[:, [0, 2]]-p, axis=1) < 25][:, [0, 2]]
            C = R-R.mean(0); w, v = np.linalg.eigh(C.T@C); ax = v[:, 1]; perp = np.array([-ax[1], ax[0]])
            best = None
            for sgn in (1, -1):
                for s in np.arange(0.25, 25, 0.25):
                    q = p+sgn*perp*s
                    if not on_asphalt(q):
                        q2 = p+sgn*perp*(s+clear)
                        if not on_asphalt(q2) and (best is None or s < best[0]):
                            best = (s, q2)
                        break
            if best is not None:
                target = best[1]; to_edge += 1
        if target is None:
            unresolved.append(p.round(1).tolist()); continue
        gy = THg.h(target[0], target[1])
        dy = (gy - u[0]['ymin']) if gy is not None else 0.0
        deltas[ui] = (target-p, dy)
        moved += 1
    # apply
    for ui, (dxz, dy) in deltas.items():
        for c in units[ui]:
            n = c['node']; m = c['mask']
            n.verts[m, 0] += np.float32(dxz[0]); n.verts[m, 2] += np.float32(dxz[1]); n.verts[m, 1] += np.float32(dy)
            n.dirty = True
    # remove duplicates: collapse their triangles
    for ui in removed_units:
        for c in units[ui]:
            n = c['node']; T = n.idx.reshape(-1, 3)
            keep = ~np.any(c['mask'][T], axis=1)
            n.idx = T[keep].ravel().astype(n.idx.dtype); n.dirty = True
    log['poles'] = dict(units=len(units), on_asphalt_moved=moved, to_median=to_median, to_edge=to_edge,
                        duplicates_removed=dup_removed, unresolved=unresolved)
    return log['poles']


def qa_poles(kb):
    roads = [n for n in F.mesh_list(kb) if n.name.startswith('1ROAD') and (kb.matname(n).startswith('asphalt') or kb.matname(n) == 'pad')]
    TH = TriH(roads, cs=10.0)
    THm = TriH([n for n in F.mesh_list(kb) if n.name.startswith('1ROAD') and 'med' in n.name], cs=10.0)
    bad = []; n_p = 0
    for n in F.mesh_list(kb):
        if not (n.name.startswith('LIGHT') and kb.matname(n) == 'kk_pole'):
            continue
        vc, k = components_verts(n); P = n.verts[:, :3]
        for ci in range(k):
            Q = P[vc == ci]
            if np.ptp(Q[:, 1]) > 4 and np.ptp(Q[:, 0]) < 1.5 and np.ptp(Q[:, 2]) < 1.5:
                n_p += 1; xz = Q[:, [0, 2]].mean(0)
                if len(TH.hs(xz[0], xz[1])) and not len(THm.hs(xz[0], xz[1])):
                    bad.append(xz.round(1).tolist())
    return dict(poles=n_p, on_asphalt=len(bad), where=bad[:10])
