"""Twenty-two effects made locally with numpy (thud, tick, alarm and coin are in audio_layer.py). Every function returns (x, strike): x = mono float at SR, peak 1.0;
strike = seconds from its first sample to the moment that must land on the picture."""
import numpy as np
SR = 48000


def _t(s): return np.arange(int(round(s * SR))) / SR


def _noise(n, lo, hi, seed):
    x = np.random.default_rng(seed).standard_normal(n)
    X = np.fft.rfft(x); f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    x = np.fft.irfft(X, n)
    return x / x.std()


def _sweep(n, f0, f1, width, seed, curve=1.0):
    """Noise through a band whose centre glides f0 -> f1 (Hz): overlapping windowed frames, one filter each."""
    x = np.random.default_rng(seed).standard_normal(n)
    w, h = 2048, 512
    win, out = np.hanning(w), np.zeros(n + w)
    f = np.fft.rfftfreq(w, 1 / SR) + 1e-9
    pad = np.concatenate([x, np.zeros(w)])
    for i in range(0, n, h):
        c = f0 * (f1 / f0) ** ((i / n) ** curve)
        g = np.exp(-0.5 * (np.log2(f / c) / width) ** 2)
        out[i:i + w] += np.fft.irfft(np.fft.rfft(pad[i:i + w] * win) * g, w) * win
    out = out[:n]
    return out / out.std()


def _done(x, fade=0.02):
    n = min(len(x), int(fade * SR))
    x = x.copy(); x[-n:] *= np.linspace(1, 0, n); x[:48] *= np.linspace(0, 1, 48)
    return x / np.abs(x).max()


def whoosh(s=0.45, seed=1):
    """Something moves or changes place. Strike = its loudest point, on the middle of the move."""
    t = _t(s); pk = 0.6 * s
    env = np.where(t < pk, (t / pk) ** 2.2, np.exp(-(t - pk) / (0.16 * s)))
    return _done(_sweep(len(t), 500, 2600, 0.55, seed) * env), pk


def clack(seed=2):
    """Something locks into place: two short knocks, 28 ms apart."""
    t = _t(0.16); x = np.zeros(len(t))
    for a, g, f in ((0, 0.6, 1250), (0.028, 1.0, 820)):
        d = np.clip(t - a, 0, None); on = t >= a
        x += on * g * (np.sin(2 * np.pi * f * d) * np.exp(-d / 0.014) + 0.5 * np.sin(2 * np.pi * f * 2.76 * d) * np.exp(-d / 0.007))
    x += 0.12 * _noise(len(t), 900, 6000, seed) * np.exp(-t / 0.008)
    return _done(x), 0.028


def ding(s=0.7, f=1320):
    """Something lights up, is passed, is right. Bright partials above most of the voice."""
    t = _t(s)
    x = sum(g * np.sin(2 * np.pi * f * m * t) * np.exp(-t / d)
            for m, g, d in ((1, 0.55, 0.20), (2.0, 1.0, 0.16), (3.01, 0.35, 0.09), (4.2, 0.15, 0.04)))
    return _done(x * np.clip(t / 0.002, 0, 1)), 0.0


def glitch(s=0.36, seed=4):
    """A break-in, an error, a machine misbehaving: stepped tones that stutter, on a 30 ms grid."""
    t = _t(s); r = np.random.default_rng(seed); x = np.zeros(len(t)); st = int(0.03 * SR)
    for i in range(0, len(t), st):
        d = t[i:i + st] - t[i]
        if r.random() < 0.78:
            f = r.choice([620, 930, 1400, 2100, 2800])
            x[i:i + st] = np.tanh(3 * np.sin(2 * np.pi * f * d)) * np.exp(-d / 0.02) * r.uniform(0.5, 1)
    return _done(x + 0.10 * _noise(len(t), 1500, 7000, seed) * (np.floor(t / 0.03) % 2) * np.exp(-t / 0.2)), 0.0


def ticks(n=3, gap=0.12, f=1500):
    """Lights, list items or numbers that appear one after another, each a little higher."""
    t = _t(n * gap + 0.06); x = np.zeros(len(t))
    for i in range(n):
        d = np.clip(t - i * gap, 0, None); on = t >= i * gap
        x += on * (0.75 + 0.25 * i / max(1, n - 1)) * np.sin(2 * np.pi * f * 1.19 ** i * d) * np.exp(-d / 0.016)
    return _done(x), 0.0


def riser(s=1.1, seed=5):
    """Tension towards a hit. Strike = its END. Always followed by an impact or by silence."""
    t = _t(s); u = t / s
    f = 180 * (900 / 180) ** (u ** 1.3)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.5 * np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR)
    x = (0.5 * tone + 0.55 * _sweep(len(t), 400, 4200, 0.6, seed)) * (0.03 + 0.97 * u ** 2.4)
    return _done(x, 0.012), s


def crash(s=0.95, seed=6):
    """Something is hit and breaks: a knock, a body, then falling pieces. The clip's one big sound."""
    t = _t(s); r = np.random.default_rng(seed)
    f = 150 + 230 * np.exp(-t / 0.035)
    x = 1.0 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.13)
    x += 0.5 * np.sin(2 * np.pi * np.cumsum(2.7 * f) / SR) * np.exp(-t / 0.06)
    x += 0.50 * _noise(len(t), 250, 3500, seed) * np.exp(-t / 0.085)
    for _ in range(16):                                                   # the pieces
        a = 0.09 + 0.62 * r.random() ** 1.4; d = np.clip(t - a, 0, None)
        x += (t >= a) * r.uniform(0.10, 0.26) * np.exp(-a / 0.5) * np.sin(2 * np.pi * r.uniform(500, 2600) * d) * np.exp(-d / r.uniform(0.008, 0.025))
    return _done(x * np.clip(t / 0.001, 0, 1), 0.1), 0.0


def powerdown(s=0.6, seed=8):
    """Something switches off or disappears: a tone that sinks and closes."""
    t = _t(s); u = t / s
    f = 620 * (170 / 620) ** (u ** 0.8)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = (np.sin(ph) + 0.5 * np.sin(2 * ph) * (1 - u) + 0.25 * np.sin(3 * ph) * (1 - u) ** 2) * (1 - u) ** 1.3
    return _done(x + 0.08 * _noise(len(t), 400, 2500, seed) * (1 - u) ** 3, 0.05), 0.0


def _bell(t, f, d, parts=((1, 1.0, 1.0), (2.0, 0.6, 0.8), (3.01, 0.25, 0.45))):
    return sum(g * np.sin(2 * np.pi * f * m * t) * np.exp(-t / (d * k)) for m, g, k in parts) * (t >= 0) * np.clip(t / 0.002, 0, 1)


def _at(n, items):
    """Sum of (start second, signal) into n samples."""
    x = np.zeros(n)
    for a, y in items:
        i = int(round(a * SR)); y = y[:max(0, n - i)]; x[i:i + len(y)] += y
    return x


def pop(f=420):
    """A title, label or icon appears. The most used small sound after the whoosh."""
    t = _t(0.11); fr = f * (1 + 1.9 * np.clip(t / 0.045, 0, 1) ** 0.7)
    x = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / 0.028) * np.clip(t / 0.002, 0, 1)
    return _done(x), 0.0


def click(seed=11):
    """A button is pressed, a choice is made: press and a softer release."""
    def one(g, f, sd):
        t = _t(0.03)
        return g * (np.sin(2 * np.pi * f * t) * np.exp(-t / 0.004) + 0.45 * _noise(len(t), 1200, 7000, sd) * np.exp(-t / 0.0025))
    return _done(_at(int(0.13 * SR), [(0, one(1, 2100, seed)), (0.075, one(0.5, 2700, seed + 1))])), 0.0


def boom(s=1.2, seed=12):
    """The main claim or the big number: a deep hit, saturated so that a phone speaker still plays it."""
    t = _t(s); f = 48 + 75 * np.exp(-t / 0.06)
    low = np.tanh(2.6 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.30))
    body = np.tanh(2 * np.sin(2 * np.pi * np.cumsum(5.2 * f) / SR)) * np.exp(-t / 0.13)
    x = 0.55 * low + 0.9 * body + 0.30 * _noise(len(t), 250, 2200, seed) * np.exp(-t / 0.10)
    return _done(x * np.clip(t / 0.001, 0, 1), 0.2), 0.0


def braam(s=1.5):
    """Scale and dread, the film-trailer blast. An alternative to boom or crash, for the biggest clips only."""
    t = _t(s); x = np.zeros(len(t))
    for f, g in ((73.4, 1.0), (74.1, 0.9), (110.3, 0.6), (146.9, 0.7), (147.8, 0.6)):
        for k in range(1, 13):                                            # brass: upper partials open and close
            x += g / k ** 0.45 * np.sin(2 * np.pi * f * k * t + k) * np.exp(-((k - 1) / 8) * (0.5 + 2.2 * t / s))
    env = np.clip(t / 0.05, 0, 1) * np.exp(-np.clip(t - 0.25, 0, None) / 0.45)
    return _done(np.tanh(0.7 * x) * env, 0.25), 0.03


def reverse(s=0.9, seed=13):
    """Pulls the viewer into a cut: a hit played backwards. Strike = its END, on the cut."""
    t = _t(s); u = t / s
    tone = sum(np.sin(2 * np.pi * f * t) for f in (220, 331, 440, 662))
    x = (0.25 * tone + 0.6 * _sweep(len(t), 700, 2600, 0.9, seed)) * np.exp(-(1 - u) * s / 0.20)
    return _done(x, 0.006), s


def cash(seed=14):
    """Money is earned, paid or lost: drawer, then the bell. On the number, not on every price."""
    n = int(0.95 * SR); t = _t(0.05); d = _t(0.8)
    drawer = _noise(len(t), 700, 5000, seed) * np.exp(-t / 0.011) + np.sin(2 * np.pi * 480 * t) * np.exp(-t / 0.012)
    ring = _bell(d, 1870, 0.20) + 0.8 * _bell(d, 2490, 0.24)
    return _done(_at(n, [(0, 0.35 * drawer), (0.075, 0.5 * drawer), (0.15, ring)]), 0.1), 0.15


def _key(seed, g=1.0):
    t = _t(0.045); r = np.random.default_rng(seed)
    return g * (0.8 * _noise(len(t), 1300, 6000, seed) * np.exp(-t / 0.0035) / 2.5
                + np.sin(2 * np.pi * r.uniform(330, 430) * t) * np.exp(-t / 0.010))


def typing(s=1.0, seed=15):
    """Text is typed on screen, a prompt, a message, code. Same length as the text animation."""
    r = np.random.default_rng(seed); a, items = 0.0, []
    while a < s - 0.05:
        items.append((a, _key(seed + len(items), r.uniform(0.55, 1.0)))); a += r.uniform(0.065, 0.125)
    return _done(_at(int(s * SR), items)), 0.0


def shutter(seed=16):
    """A photo, screenshot, document or freeze frame appears: mirror up, curtain, mirror down."""
    def one(lo, hi, dec, sd):
        t = _t(0.06); return _noise(len(t), lo, hi, sd) * np.exp(-t / dec) * np.clip(t / 0.001, 0, 1)
    return _done(_at(int(0.2 * SR), [(0, one(1500, 7000, 0.006, seed)), (0.045, 0.7 * one(2500, 9000, 0.010, seed + 1)),
                                     (0.095, 0.8 * one(900, 4500, 0.012, seed + 2))])), 0.0


def heartbeat(n=2, gap=0.85):
    """Danger is close, someone is afraid. Before the reveal, under a pause or a slow sentence."""
    def beat(g, f0):
        t = _t(0.24); f = f0 * (1 + 0.9 * np.exp(-t / 0.02))
        ph = 2 * np.pi * np.cumsum(f) / SR                                 # the 4th partial is what a phone plays
        return g * (0.55 * np.sin(ph) * np.exp(-t / 0.06) + 0.8 * np.sin(4 * ph) * np.exp(-t / 0.035)
                    + 0.08 * _noise(len(t), 250, 900, 18) * np.exp(-t / 0.03)) * np.clip(t / 0.004, 0, 1)
    items = [(i * gap + a, b) for i in range(n) for a, b in ((0, beat(1.0, 72)), (0.24, beat(0.7, 88)))]
    return _done(_at(int(((n - 1) * gap + 0.5) * SR), items)), 0.0


def clock(n=4, gap=0.5, seed=17):
    """A deadline, time running out, waiting: tick, tock."""
    def one(f, sd):
        t = _t(0.06); return (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2.41 * t)) * np.exp(-t / 0.007) \
            + 0.15 * _noise(len(t), 1500, 6000, sd) * np.exp(-t / 0.003)
    return _done(_at(int(((n - 1) * gap + 0.1) * SR), [(i * gap, one(1650 if i % 2 == 0 else 1240, seed + i)) for i in range(n)])), 0.0


def error():
    """Wrong, refused, failed, a broken rule: two short low buzzes."""
    t = _t(0.33); x = np.zeros(len(t))
    for a, f, l in ((0, 233, 0.10), (0.14, 185, 0.16)):
        d = t - a; on = (d >= 0) & (d < l)
        w = sum(np.sin(2 * np.pi * f * k * d) / k for k in (1, 3, 5, 7))
        x += on * w * np.clip(d / 0.004, 0, 1) * np.clip((l - d) / 0.02, 0, 1)
    return _done(x), 0.0


def notify():
    """A message, an alert or a piece of news arrives: two soft rising notes."""
    d = _t(0.5)
    return _done(_at(int(0.62 * SR), [(0, _bell(d, 1175, 0.10)), (0.11, 0.9 * _bell(d, 1568, 0.14))]), 0.05), 0.0


def success():
    """Solved, won, good news: three rising notes. Not for a serious claim."""
    d = _t(0.6)
    return _done(_at(int(0.85 * SR), [(0, 0.8 * _bell(d, 1047, 0.10)), (0.09, 0.85 * _bell(d, 1319, 0.11)),
                                      (0.18, _bell(d, 1568, 0.18))]), 0.08), 0.18


def count(s=1.0, f0=700, f1=1500):
    """A number runs up, a bar fills. Ticks get faster and higher. Strike = its END, on the final number.
    For a number that falls, swap f0 and f1."""
    t = _t(0.03); items, a = [], 0.0
    while a < s - 0.03:
        u = a / s; f = f0 * (f1 / f0) ** u
        items.append((a, (0.55 + 0.3 * u) * np.sin(2 * np.pi * f * t) * np.exp(-t / 0.006))); a += 0.085 - 0.045 * u
    end = _t(0.22)
    items.append((s, _bell(end, f1 * 1.06, 0.06)))
    return _done(_at(int((s + 0.24) * SR), items)), s


KIT = dict(whoosh=whoosh, clack=clack, ding=ding, glitch=glitch, ticks=ticks, riser=riser, crash=crash,
           powerdown=powerdown, pop=pop, click=click, boom=boom, braam=braam, reverse=reverse, cash=cash,
           typing=typing, shutter=shutter, heartbeat=heartbeat, clock=clock, error=error, notify=notify,
           success=success, count=count)

# dB to take off (+) or add (-) after the role's level: a dense sound is heard louder than its peak says
TRIM = dict(glitch=4, powerdown=5, error=8, alarm=9, braam=4, notify=2, success=2, cash=1, click=-5, clock=-5,
            shutter=-4, typing=-3, heartbeat=-3)
