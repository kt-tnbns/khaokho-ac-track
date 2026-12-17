"""Cinematic camera paths for Khao Kho."""
from kk3 import *
import kk3, json

G = r"D:\SteamLibrary\steamapps\common\assettocorsa\content\tracks\khaokho_hillclimb"


def road_raster(kb, exclude_prefix, cs=1.0):
    S = np.concatenate([F.sample_tris(n.verts[:, :3].astype(np.float64), n.idx.reshape(-1, 3).astype(np.int64))
                        for n in F.road_nodes(kb) if not n.name.startswith(exclude_prefix)])
    c = np.floor(S[:, [0, 2]]/cs).astype(np.int64); key = c[:, 0]*F.KM+c[:, 1]
    o = np.lexsort((S[:, 1], key)); ks = key[o]; last = np.r_[ks[1:] != ks[:-1], True]
    return dict(zip(ks[last].tolist(), S[o][last][:, 1].tolist()))


def _has(R, x, z): return (int(np.floor(x))*F.KM+int(np.floor(z))) in R


def trace(R, start, d0, step=2.0, maxlen=20000):
    pos = np.array(start, float); d = np.array(d0, float); d /= np.linalg.norm(d)
    pts = [pos.copy()]
    offs = [(dx, dz) for dx in range(-8, 9) for dz in range(-8, 9) if dx*dx+dz*dz <= 64]
    ts = np.arange(-15, 15.01, 0.5)
    for _ in range(int(maxlen/step)):
        cx, cz = int(np.floor(pos[0])), int(np.floor(pos[1]))
        Q = [(cx+dx, cz+dz) for dx, dz in offs if ((cx+dx)*F.KM+(cz+dz)) in R]
        if len(Q) < 10: break
        Q = np.array(Q, float)+0.5; C = Q-Q.mean(0); w, v = np.linalg.eigh(C.T@C); ax = v[:, 1]
        if ax@d < 0: ax = -ax
        d = 0.6*d+0.4*ax; d /= np.linalg.norm(d)
        nxt = pos+d*step; perp = np.array([-d[1], d[0]])
        prof = np.array([_has(R, *(nxt+perp*t)) for t in ts])
        if not prof[30]:
            idx = np.where(prof)[0]
            if not len(idx): break
            i0 = idx[np.argmin(np.abs(idx-30))]
        else: i0 = 30
        lo = hi = i0
        while lo > 0 and prof[lo-1]: lo -= 1
        while hi < len(prof)-1 and prof[hi+1]: hi += 1
        nxt = nxt+perp*(ts[lo]+ts[hi])/2*0.5
        pts.append(nxt.copy()); pos = nxt
        if len(pts) > 20 and np.linalg.norm(pts[-1]-pts[-10]) < 5: break
    return np.array(pts)


def smooth_path(pts, win=9):
    k = np.ones(win)/win
    return np.c_[np.convolve(np.pad(pts[:, 0], win//2, mode='edge'), k, 'valid'), np.convolve(np.pad(pts[:, 1], win//2, mode='edge'), k, 'valid')]


def resample(pts, step=1.0):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1); s = np.r_[0, np.cumsum(seg)]
    S = np.arange(0, s[-1], step)
    return np.c_[np.interp(S, s, pts[:, 0]), np.interp(S, s, pts[:, 1])], S


def catmull(P, n_out):
    """Centripetal-ish uniform Catmull-Rom through key points P (k,3) -> n_out samples."""
    P = np.asarray(P, float); k = len(P)
    if k == 2: return np.linspace(P[0], P[1], n_out)
    Pe = np.r_[[2*P[0]-P[1]], P, [2*P[-1]-P[-2]]]
    u = np.linspace(0, k-1, n_out); i = np.minimum(u.astype(int), k-2); t = (u-i)[:, None]
    p0, p1, p2, p3 = Pe[i], Pe[i+1], Pe[i+2], Pe[i+3]
    return 0.5*((2*p1)+(-p0+p2)*t+(2*p0-5*p1+4*p2-p3)*t**2+(-p0+3*p1-3*p2+p3)*t**3)


def ease(n, a=0.25):
    """time warp 0..1 with smooth ease in/out portion a"""
    t = np.linspace(0, 1, n)
    return t*t*(3-2*t)*a*2 + t*(1-2*a) if a > 0 else t


class Scene:
    def __init__(self, kb, veg_paths):
        self.ground = TriH([n for n in F.mesh_list(kb) if n.name.startswith(('1GRASS', '1ROAD', 'FAR_'))], cs=50.0)
        L = []
        for p in veg_paths:
            vk = kn5lib.KN5.load(p)
            for n in F.mesh_list(vk):
                if vk.matname(n) == 'kk_leaves': L.append(n.verts[::4, :3])
        L = np.concatenate(L).astype(np.float64)
        self.leaf = defaultdict(list)
        for k, p in zip(map(tuple, np.floor(L[:, [0, 2]]/5).astype(int).tolist()), L): self.leaf[k].append(p)
        self.leaf = {k: np.array(v) for k, v in self.leaf.items()}

    def gy(self, x, z):
        return self.ground.h(x, z)

    def clearance(self, p):
        """vertical clearance above ground and distance to nearest leaf vertex"""
        g = self.gy(p[0], p[2]); gc = p[1]-g if g is not None else 999
        a, b = int(p[0]//5), int(p[2]//5); dl = 999
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                Q = self.leaf.get((a+dx, b+dz))
                if Q is not None: dl = min(dl, np.linalg.norm(Q-p, axis=1).min())
        return gc, dl


def path_frame(path, s):
    xz, S, Y = path['xz'], path['s'], path['y']
    i = int(np.clip(np.searchsorted(S, s), 2, len(S)-3))
    p = np.array([xz[i, 0], Y[i], xz[i, 1]]); d = xz[i+2]-xz[i-2]; d = d/np.linalg.norm(d)
    return p, np.array([d[0], 0, d[1]]), np.array([-d[1], 0, d[0]])


def mk_shot(name, dur, pos_keys, look_keys, fov_keys, hz=20, ease_a=0.2):
    n = int(dur*hz)+1
    t = ease(n, ease_a)*(len(pos_keys)-1)
    P = catmull(pos_keys, 400); Lk = catmull(look_keys, 400)
    u = np.linspace(0, len(pos_keys)-1, 400)
    pos = np.c_[[np.interp(t, u, P[:, j]) for j in range(3)]].T
    tgt = np.c_[[np.interp(t, u, Lk[:, j]) for j in range(3)]].T
    look = tgt-pos; look /= np.linalg.norm(look, axis=1, keepdims=True)
    fov = np.interp(t, np.arange(len(fov_keys))*(len(pos_keys)-1)/max(1, len(fov_keys)-1), fov_keys)
    keys = np.c_[pos, look, fov].round(3).tolist()
    return dict(name=name, dur=dur, keys=keys)


def check_shot(scene, shot, min_ground=2.0, min_leaf=2.5):
    worst = (999, 999)
    for k in shot['keys'][::4]:
        gc, dl = scene.clearance(np.array(k[:3]))
        worst = (min(worst[0], gc), min(worst[1], dl))
    return dict(name=shot['name'], min_ground=round(worst[0], 1), min_leaf=round(worst[1], 1), ok=worst[0] >= min_ground and worst[1] >= min_leaf)
