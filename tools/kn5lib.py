"""Full kn5 (v5/v6) reader/writer. Meshes keep numpy arrays: verts (N,11) float32, idx (M,) uint16."""
import struct
import numpy as np

class R:
    def __init__(self, b): self.b = b; self.o = 0
    def i(self): v = struct.unpack_from('<i', self.b, self.o)[0]; self.o += 4; return v
    def f(self): v = struct.unpack_from('<f', self.b, self.o)[0]; self.o += 4; return v
    def by(self): v = self.b[self.o]; self.o += 1; return v
    def raw(self, n): v = self.b[self.o:self.o+n]; self.o += n; return v
    def s(self): n = self.i(); return self.raw(n).decode('utf8')

class W:
    def __init__(self): self.p = []
    def i(self, v): self.p.append(struct.pack('<i', v))
    def f(self, v): self.p.append(struct.pack('<f', v))
    def by(self, v): self.p.append(bytes([v]))
    def raw(self, b): self.p.append(bytes(b))
    def s(self, t): b = t.encode('utf8'); self.i(len(b)); self.p.append(b)
    def out(self): return b''.join(self.p)

class Node:
    def __init__(self): self.children = []

class KN5:
    @classmethod
    def load(cls, path):
        k = cls(); r = R(open(path, 'rb').read())
        assert r.raw(6) == b'sc6969'
        k.ver = r.i(); k.extra = r.i() if k.ver > 5 else None
        k.textures = []
        for _ in range(r.i()):
            a = r.i(); n = r.s(); sz = r.i(); k.textures.append([a, n, bytes(r.raw(sz))])
        k.materials = []
        for _ in range(r.i()):
            m = {'name': r.s(), 'shader': r.s(), 'ab': r.by(), 'at': r.by()}
            m['depth'] = r.i() if k.ver > 4 else 0
            m['vars'] = []
            for _ in range(r.i()):
                vn = r.s(); vals = struct.unpack_from('<10f', r.b, r.o); r.o += 40
                m['vars'].append([vn, list(vals)])
            m['res'] = []
            for _ in range(r.i()):
                m['res'].append([r.s(), r.i(), r.s()])
            k.materials.append(m)
        k.root = k._node(r)
        assert r.o == len(r.b), (r.o, len(r.b))
        return k

    def _node(self, r):
        n = Node(); n.type = r.i(); n.name = r.s(); nc = r.i(); n.active = r.by()
        if n.type == 1:
            n.matrix = np.frombuffer(r.raw(64), '<f4').reshape(4, 4).copy()
        elif n.type == 2:
            n.cast, n.vis, n.transp = r.by(), r.by(), r.by()
            nv = r.i(); n.verts = np.frombuffer(r.raw(nv*44), '<f4').reshape(nv, 11).copy()
            ni = r.i(); n.idx = np.frombuffer(r.raw(ni*2), '<u2').copy()
            n.mat = r.i(); n.layer = r.i(); n.lodin = r.f(); n.lodout = r.f()
            n.bc = struct.unpack_from('<3f', r.b, r.o); r.o += 12; n.br = r.f(); n.rend = r.by()
        else:
            raise ValueError('node type %d not supported' % n.type)
        n.children = [self._node(r) for _ in range(nc)]
        return n

    def save(self, path, recompute_bounds=True):
        w = W(); w.raw(b'sc6969'); w.i(self.ver)
        if self.ver > 5: w.i(self.extra)
        w.i(len(self.textures))
        for a, n, b in self.textures: w.i(a); w.s(n); w.i(len(b)); w.raw(b)
        w.i(len(self.materials))
        for m in self.materials:
            w.s(m['name']); w.s(m['shader']); w.by(m['ab']); w.by(m['at'])
            if self.ver > 4: w.i(m['depth'])
            w.i(len(m['vars']))
            for vn, vals in m['vars']: w.s(vn); w.raw(struct.pack('<10f', *vals))
            w.i(len(m['res']))
            for rn, slot, tn in m['res']: w.s(rn); w.i(slot); w.s(tn)
        self._wnode(w, self.root, recompute_bounds)
        open(path, 'wb').write(w.out())

    def _wnode(self, w, n, rb):
        w.i(n.type); w.s(n.name); w.i(len(n.children)); w.by(n.active)
        if n.type == 1:
            w.raw(n.matrix.astype('<f4').tobytes())
        else:
            w.by(n.cast); w.by(n.vis); w.by(n.transp)
            assert len(n.verts) <= 65535
            w.i(len(n.verts)); w.raw(n.verts.astype('<f4').tobytes())
            w.i(len(n.idx)); w.raw(n.idx.astype('<u2').tobytes())
            w.i(n.mat); w.i(n.layer); w.f(n.lodin); w.f(n.lodout)
            if rb and getattr(n, 'dirty', False) and len(n.verts):
                P = n.verts[:, :3].astype(np.float64); c = (P.min(0) + P.max(0)) / 2
                n.bc = tuple(c); n.br = float(np.linalg.norm(P - c, axis=1).max())
            w.raw(struct.pack('<3f', *n.bc)); w.f(n.br); w.by(n.rend)
        for c in n.children: self._wnode(w, c, rb)

    def meshes(self, n=None, M=None):
        """yield (node, world_matrix) for mesh nodes"""
        if n is None: n = self.root; M = np.eye(4)
        if n.type == 1: M = n.matrix.astype(np.float64) @ M   # row-vector convention
        if n.type == 2: yield n, M
        for c in n.children: yield from self.meshes(c, M)

    def matname(self, node): return self.materials[node.mat]['name']
    def tex(self, name):
        for t in self.textures:
            if t[1] == name: return t
