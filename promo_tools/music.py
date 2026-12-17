"""Original ambient score for the Khao Kho promo (procedurally synthesised, no samples)."""
import numpy as np, wave, sys

SR = 48000


def note(n):  # midi -> Hz
    return 440.0*2**((n-69)/12)


def env(n, a, r, total):
    t = np.arange(total)/SR
    e = np.minimum(1, t/a)*np.minimum(1, np.maximum(0, (total/SR-t))/r)
    return e


def pad(freq, dur, amp=0.12, det=(0.997, 1.0, 1.003)):
    N = int(dur*SR); t = np.arange(N)/SR; y = np.zeros(N)
    for d in det:
        for h in range(1, 9):
            y += np.sin(2*np.pi*freq*d*h*t+np.random.rand()*6.28)/(h**1.6)
    return y*amp*env(N, 1.6, 1.8, N)/len(det)


def pluck(freq, dur=1.6, amp=0.18):
    N = int(dur*SR); t = np.arange(N)/SR
    y = (np.sin(2*np.pi*freq*t)+0.35*np.sin(2*np.pi*2*freq*t)*np.exp(-t*6)+0.12*np.sin(2*np.pi*3*freq*t)*np.exp(-t*9))
    return y*amp*np.exp(-t*2.8)*np.minimum(1, t/0.004)


def reverb(x, secs=3.2, mix=0.35, seed=3):
    rng = np.random.default_rng(seed); N = int(secs*SR)
    ir = rng.standard_normal((N, 2))*np.exp(-np.arange(N)/SR*3.2/secs*2.2)[:, None]
    ir[:int(0.02*SR)] *= np.linspace(0, 1, int(0.02*SR))[:, None]
    ir /= np.sqrt((ir**2).sum(0))
    L = len(x)+N; nfft = 1 << int(np.ceil(np.log2(L)))
    out = np.zeros((L, 2))
    for c in range(2):
        X = np.fft.rfft(x[:, c], nfft); H = np.fft.rfft(ir[:, c], nfft)
        out[:, c] = np.fft.irfft(X*H, nfft)[:L]
    dry = np.zeros((L, 2)); dry[:len(x)] = x
    return dry*(1-mix)+out*mix*1.6


def lowpass(x, cutoff):
    a = np.exp(-2*np.pi*cutoff/SR); y = np.zeros_like(x); s = np.zeros(x.shape[1])
    # one-pole, vectorised by chunks for speed
    for i in range(len(x)):
        s = (1-a)*x[i]+a*s; y[i] = s
    return y


def score(total, night_at, out_path):
    np.random.seed(7)
    N = int(total*SR); mix = np.zeros((N+SR*12, 2))
    prog = [(57, [57, 60, 64]), (53, [53, 57, 60]), (48, [52, 55, 60]), (55, [55, 59, 62])]   # Am F C G
    bar = 4.8
    t = 0.0; k = 0
    while t < total:
        root, ch = prog[k % 4]
        night = night_at <= t < night_at+bar*2
        i0 = int(t*SR)
        for n in ch:
            y = pad(note(n), bar+1.8, amp=0.10 if not night else 0.07)
            pan = 0.5+0.3*np.sin(n)
            mix[i0:i0+len(y), 0] += y*(1-pan); mix[i0:i0+len(y), 1] += y*pan
        b = pad(note(root-24), bar+1.5, amp=0.16, det=(1.0,))
        mix[i0:i0+len(b)] += b[:, None]*0.5
        # arpeggio from the 3rd bar, off during the night bars, denser near the end
        if t >= bar*2 and not night:
            step = 60/92/2
            seq = ch+[ch[1]+12, ch[2]+12, ch[1]+12]
            for j in range(int(bar/step)):
                if t >= total-bar*1.2 and j > 2: break
                n = seq[j % len(seq)]+12
                y = pluck(note(n), amp=0.07 if j % 2 else 0.1)
                ii = i0+int(j*step*SR); pan = 0.25+0.5*((j*0.37) % 1)
                mix[ii:ii+len(y), 0] += y*(1-pan); mix[ii:ii+len(y), 1] += y*pan
        if night:
            for j, n in enumerate([ch[2]+24, ch[1]+24, ch[0]+24]):
                y = pluck(note(n), dur=3.0, amp=0.05); ii = i0+int((0.4+j*1.5)*SR)
                mix[ii:ii+len(y)] += y[:, None]*0.7
        t += bar; k += 1
    # soft wind noise bed
    rng = np.random.default_rng(1); wn = rng.standard_normal((len(mix), 2))*0.02
    wn = lowpass(wn[::8], 300).repeat(8, 0)[:len(mix)]
    mix += wn*(0.6+0.4*np.sin(np.arange(len(mix))/SR*0.3))[:, None]
    mix = reverb(mix)[:N]
    # master: fade in/out, normalise, gentle saturation
    tt = np.arange(N)/SR
    mix *= np.minimum(1, tt/2.5)[:, None]*np.minimum(1, (total-tt)/4.0)[:, None]
    mix /= np.abs(mix).max()+1e-9
    mix = np.tanh(mix*1.2)/np.tanh(1.2)*0.82
    pcm = (mix*32767).astype('<i2')
    with wave.open(out_path, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


if __name__ == '__main__':
    score(float(sys.argv[1]), float(sys.argv[2]), sys.argv[3])
