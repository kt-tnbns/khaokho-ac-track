import sys, os, json, time, copy, shutil
sys.path.insert(0, r"C:\Users\tangg\AppData\Local\hermes\cache\scratch")
import importlib, kn5lib, ddsflip, khaokho_fix as F
importlib.reload(kn5lib); importlib.reload(ddsflip); importlib.reload(F)
import numpy as np

SRC = r"C:\Users\tangg\Downloads\khaokho_kn5_v9i_export_backup"
OUT = r"C:\Users\tangg\AppData\Local\hermes\cache\scratch\work\out"

def build(params, out=OUT):
    os.makedirs(out, exist_ok=True); log = {'params': params}; t0 = time.time()
    base = kn5lib.KN5.load(os.path.join(SRC, 'khaokho_base.kn5'))
    F.flip_textures(base, log); F.transparent_invisible(base, log)
    F.fix_folded(base, log)
    field = F.smooth_road(base, log, R=params['R'], iters=params['iters'])
    F.grass_under_road(base, log, margin=params['grass_margin'])
    F.split_lamps(base, log)
    if params.get('normal_map', True): F.road_normal_map(base, log, strength=params['nm_strength'])
    base.save(os.path.join(out, 'khaokho_base.kn5'))
    for g in ['up', 'down', 'freeroam']:
        gk = kn5lib.KN5.load(os.path.join(SRC, f'khaokho_gates_{g}.kn5'))
        F.shift_gates(gk, field, log, g); gk.save(os.path.join(out, f'khaokho_gates_{g}.kn5'))
    DK, DY = F.dilated_cells(base, params.get('clear_re', r'^1ROAD_down'), params['clear'])
    log['trees'] = {}
    for i in (1, 2, 3):
        vk = kn5lib.KN5.load(os.path.join(SRC, f'khaokho_veg_{i}.kn5'))
        F.flip_textures(vk, {})
        for n in F.mesh_list(vk):
            d = F.field_lookup(field, n.verts[:, :3])
            if np.abs(d).max() > 1e-4: n.verts[:, 1] += d.astype(np.float32); n.dirty = True
        log['trees'][i] = F.tree_clearance(vk, DK, DY, clear_h=params['clear_h'])
        vk.save(os.path.join(out, f'khaokho_veg_{i}.kn5'))
    log['build_s'] = round(time.time()-t0, 1)
    return log

def qa(out=OUT, clear=6.0, clear_h=10.0, clear_re=r'^1ROAD_down'):
    base = kn5lib.KN5.load(os.path.join(out, 'khaokho_base.kn5'))
    r = {'kinks': F.qa_kinks(base), 'grass': F.qa_grass(base), 'edges': F.qa_gaps(base), 'signs': F.qa_signs(base),
         'ground_tex_corridor_contrast': F.qa_texture_orientation(base), 'structure': F.qa_structure(base)}
    DK, DY = F.dilated_cells(base, clear_re, clear)
    vks = [kn5lib.KN5.load(os.path.join(out, f'khaokho_veg_{i}.kn5')) for i in (1, 2, 3)]
    r['veg_verts_in_down_clearance'] = F.qa_tree_clearance(vks, DK, DY, clear_h)
    r['veg_structure'] = [F.qa_structure(v) for v in vks]
    inv = base.tex('invisible.dds')[2]; r['invisible_all_transparent'] = inv[128:] == b'\x00\x00\x00\x00\xff\xff\xff\xff'*((len(inv)-128)//8)
    return r
