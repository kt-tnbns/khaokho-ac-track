# exec'd inside the kernel with kk4 names + SC (Scene) + path loaded
def side_low(s, d=80):
    p, f, n = path_frame(path, s); a = SC.gy(*(p+n*d)[[0, 2]]); b = SC.gy(*(p-n*d)[[0, 2]])
    a = a if a is not None else 1e9; b = b if b is not None else 1e9
    return n if a < b else -n


def roadpt(s, h=0.0):
    p, f, n = path_frame(path, s); return p+np.array([0, h, 0])


def rot(v, a):
    c_, s_ = math.cos(a), math.sin(a); return np.array([v[0]*c_-v[2]*s_, v[1], v[0]*s_+v[2]*c_])


def lift(p, g=3.0, l=3.0):
    p = np.array(p, float)
    for _ in range(200):
        gc, dl = SC.clearance(p)
        if gc >= g and dl >= l: break
        p[1] += 0.5
    return p


shots = {}
ks = np.linspace(4000, 4600, 5); out = side_low(4300)
shots['aerial_reveal'] = mk_shot('aerial_reveal', 10, [roadpt(s)+out*320+np.array([0, 230-i*10, 0]) for i, s in enumerate(ks)], [roadpt(s+700, 120) for s in ks], [46, 42])

c = roadpt(5390); out = side_low(5390); ang0 = math.atan2(out[2], out[0]); pk = []
for i, a in enumerate(np.linspace(-0.35, 0.35, 4)):
    aa = ang0+a; pk.append(c+np.array([math.cos(aa)*45, 25+i*15, math.sin(aa)*45]))
shots['hairpin_crane'] = mk_shot('hairpin_crane', 8, pk, [c]*4, [50, 46])

ks = np.linspace(6100, 6260, 5)
shots['road_dolly'] = mk_shot('road_dolly', 8, [roadpt(s, 2.3) for s in ks], [roadpt(s+40, 1.0) for s in ks], [62, 62], ease_a=0.05)

ks = np.linspace(6300, 6400, 4)
shots['side_track'] = mk_shot('side_track', 7, [roadpt(s, 9)-side_low(s)*16 for s in ks], [roadpt(s+15, 1) for s in ks], [48, 48], ease_a=0.05)

vp = np.array([-5221.0, 679+30, -286.0]); look_c = np.array([0, -0.12, -1.0])
shots['vista_pan'] = mk_shot('vista_pan', 9, [vp, vp+np.array([8, 2, 0])], [vp+rot(look_c, -0.35)*1000, vp+np.array([8, 2, 0])+rot(look_c, 0.3)*1000], [40, 40], ease_a=0.3)

ch = np.array([-6549.3, 829.6, -1826.3]); base_y = SC.gy(ch[0], ch[2]) or 811.0; pk = []
for a in np.linspace(math.radians(40), math.radians(120), 5):
    pk.append(np.array([ch[0]+math.cos(a)*120, base_y+30, ch[2]+math.sin(a)*120]))
pk = [lift(p, 4.0, 4.0) for p in pk]
shots['temple_orbit'] = mk_shot('temple_orbit', 9, pk, [ch+np.array([0, 8, 0])]*5, [36, 36])

st = roadpt(150); f = path_frame(path, 150)[1]
shots['summit_descent'] = mk_shot('summit_descent', 8, [st-f*120+np.array([0, 90, 0]), st-f*60+np.array([0, 40, 0]), st+np.array([0, 6, 0]), st+f*60+np.array([0, 2.5, 0])],
                                  [roadpt(220), roadpt(260), roadpt(320, 1), roadpt(360, 1)], [55, 60])

ks = np.linspace(2150, 2330, 5)
shots['night_lamps'] = mk_shot('night_lamps', 9, [roadpt(s, 4.5) for s in ks], [roadpt(s+50, 2) for s in ks], [60, 60], ease_a=0.05)

ks = np.linspace(2500, 2750, 4); out = side_low(2600)
shots['night_aerial'] = mk_shot('night_aerial', 9, [roadpt(s)+out*90+np.array([0, 70, 0]) for s in ks], [roadpt(s-150) for s in ks], [45, 45])


def fix_shot(shot, g=2.0, l=3.0):
    K = np.array(shot['keys']); need = np.zeros(len(K))
    for i, k in enumerate(K):
        p = k[:3].copy(); add = 0.0
        for _ in range(120):
            gc, dl = SC.clearance(p)
            if gc >= g and dl >= l: break
            p[1] += 0.5; add += 0.5
        need[i] = add
    if need.max() > 0:
        w = 30; mx = np.array([need[max(0, i-w):i+w+1].max() for i in range(len(need))])
        k_ = np.ones(2*w+1)/(2*w+1); sm = np.convolve(np.pad(mx, w, mode='edge'), k_, 'valid')
        K[:, 1] += np.maximum(sm, need)
        L = K[:, 3:6]
        shot['keys'] = np.c_[K[:, :3], L, K[:, 6]].round(3).tolist()
    shot['lifted_max'] = float(need.max())
    return shot


for k in shots: fix_shot(shots[k], g=1.8 if k == 'road_dolly' else 2.5, l=3.0)
