"""An EDID for a virtual monitor with one mode (CVT reduced-blanking timing), HDR10 only if asked."""
import math

MAX_CLOCK = 65535  # EDID's detailed timing: 16 bits of 10 kHz
HBLANK, HFRONT, HSYNC, VFRONT, VSYNC = 160, 48, 32, 3, 8


def timing(w, h, hz):
    t = 460e-6 * hz                       # at least 460 us of vertical blanking
    vblank = max(23, math.ceil(h * t / (1 - t)))
    return vblank, round((w + HBLANK) * (h + vblank) * hz / 10000)


def fit(w, h, hz):
    """The mode EDID can hold that is closest to the one asked for: the size is kept, the refresh rate lowered."""
    w, h, hz = int(w) & ~1, int(h), int(hz)
    if not (640 <= w <= 4094 and 360 <= h <= 4094 and 10 <= hz <= 500):
        raise ValueError(f"unsupported mode {w}x{h}@{hz}")
    for rate in [hz] + [r for r in (240, 165, 144, 120, 90, 60, 30) if r < hz]:
        if rate <= 240 and timing(w, h, rate)[1] <= MAX_CLOCK:
            return w, h, rate
    raise ValueError(f"unsupported mode {w}x{h}@{hz}")


SRGB = (.640, .330, .300, .600, .150, .060, .3127, .3290)
BT2020 = (.708, .292, .170, .797, .131, .046, .3127, .3290)


def _colours(*xy):
    v = [round(x * 1024) for x in xy]
    low = [sum((v[i + j] & 3) << (6 - 2 * j) for j in range(4)) for i in (0, 4)]
    return bytes(low + [x >> 2 for x in v])


def _sum(block):
    return (-sum(block)) & 0xFF


def make(w, h, hz, hdr=False):
    hdr = bool(hdr)
    w, h, hz = fit(w, h, hz)
    vblank, clock = timing(w, h, hz)
    mmw, mmh = min(4095, round(w * 25.4 / 96)), min(4095, round(h * 25.4 / 96))
    dtd = bytes([clock & 255, clock >> 8, w & 255, HBLANK, (w >> 8) << 4, h & 255, vblank & 255,
                 (h >> 8) << 4 | vblank >> 8, HFRONT, HSYNC, VFRONT << 4 | VSYNC, 0,
                 mmw & 255, mmh & 255, (mmw >> 8) << 4 | mmh >> 8, 0, 0, 0x1A])
    hkhz = math.ceil((h + vblank) * hz / 1000)
    over = 0x08 if hkhz > 255 else 0       # EDID 1.4: the highest horizontal rate + 255
    limits = bytes([0, 0, 0, 0xFD, over, max(1, min(24, hz)), hz, 15, hkhz - (255 if over else 0),
                    math.ceil(clock / 1000) + 1, 0x01, 0x0A] + [0x20] * 6)
    name = bytes([0, 0, 0, 0xFC, 0]) + b"Stream\n".ljust(13)
    base = bytearray(b"\0\xff\xff\xff\xff\xff\xff\0")
    base += bytes([0x4E, 0x92])                                   # maker "STR"
    base += (0x4844 if hdr else 0x5344).to_bytes(2, "little")
    base += ((w << 18 ^ h << 8 ^ hz) & 0xFFFFFFFF).to_bytes(4, "little")
    base += bytes([1, 36, 1, 4, 0xB5 if hdr else 0xA5, min(255, mmw // 10), min(255, mmh // 10), 120, 0x02 if hdr else 0x06])
    base += _colours(*(BT2020 if hdr else SRGB))
    base += bytes(3) + b"\x01\x01" * 8 + dtd + name + limits + bytes([0, 0, 0, 0x10] + [0] * 14) + bytes([hdr])
    base.append(_sum(base))
    if not hdr:
        return bytes(base)
    # selectable RGB range, underscanned; BT.2020 RGB + YCC; SDR + PQ, 993 nits peak, 400 average
    blocks = bytes([0xE2, 0x00, 0x4A, 0xE3, 0x05, 0xC0, 0x00, 0xE6, 0x06, 0x05, 0x01, 0x8A, 0x60, 0x00])
    cta = bytearray([2, 3, 4 + len(blocks), 0x80]) + blocks
    cta += bytes(127 - len(cta))
    cta.append(_sum(cta))
    return bytes(base + cta)
