# SPDX-License-Identifier: AGPL-3.0-or-later
"""把一段短文字画成二维码（SVG）。只支持字节模式、纠错等级 L、版本 1 到 5，最多 106 字节，放得下手机链接。"""
SIZES = {1: (19, 7), 2: (34, 10), 3: (55, 15), 4: (80, 20), 5: (108, 26)}  # 版本: (数据码字, 纠错码字)

EXP, LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    EXP[_i], LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def correction(data, count):
    gen = [1]
    for i in range(count):
        nxt = gen + [0]
        for j, g in enumerate(gen):
            if g:
                nxt[j + 1] ^= EXP[LOG[g] + i]
        gen = nxt
    rest = list(data) + [0] * count
    for i in range(len(data)):
        lead = rest[i]
        if lead:
            for j, g in enumerate(gen):
                rest[i + j] ^= EXP[LOG[g] + LOG[lead]]
    return rest[len(data):]


def codewords(raw):
    version = next((v for v, (n, _) in SIZES.items() if len(raw) + 2 <= n), None)
    if not version:
        raise ValueError('内容太长，放不进二维码')
    room, count = SIZES[version]
    bits = '0100' + f'{len(raw):08b}' + ''.join(f'{b:08b}' for b in raw)
    bits += '0' * min(4, room * 8 - len(bits))
    bits += '0' * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    return version, data + correction(data, count)


def matrix(text):
    version, words = codewords(text.encode())
    n = 17 + 4 * version
    grid = [[None] * n for _ in range(n)]  # None 表示还没填，留给数据

    def square(cy, cx, half, is_dark):
        for y in range(cy - half, cy + half + 1):
            for x in range(cx - half, cx + half + 1):
                if 0 <= y < n and 0 <= x < n:
                    grid[y][x] = is_dark(max(abs(y - cy), abs(x - cx)))
    for cy, cx in ((3, 3), (3, n - 4), (n - 4, 3)):
        square(cy, cx, 4, lambda d: d not in (2, 4))
    if version > 1:
        square(n - 7, n - 7, 2, lambda d: d != 1)
    for i in range(8, n - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    # 格式信息：纠错等级 L、掩码 0
    rest = 0b01000 << 10
    for i in range(4, -1, -1):
        if rest >> (i + 10) & 1:
            rest ^= 0x537 << i
    form = (0b01000 << 10 | rest) ^ 0x5412
    for i in range(15):
        bit = bool(form >> i & 1)
        y = i if i < 6 else i + 1 if i < 8 else n - 15 + i
        grid[y][8] = bit
        x = n - 1 - i if i < 8 else 7 if i == 8 else 14 - i
        grid[8][x] = bit
    grid[n - 8][8] = True
    bits = ''.join(f'{w:08b}' for w in words)
    at, up = 0, True
    for right in (c for c in range(n - 1, 0, -2)):
        right -= right <= 6
        for y in range(n - 1, -1, -1) if up else range(n):
            for x in (right, right - 1):
                if grid[y][x] is None:
                    bit = at < len(bits) and bits[at] == '1'
                    grid[y][x] = bit ^ ((x + y) % 2 == 0)
                    at += 1
        up = not up
    return grid


def svg(text):
    grid = matrix(text)
    n = len(grid) + 8  # 四周各留 4 格空白，扫码器需要
    path = ''.join(f'M{x + 4} {y + 4}h1v1h-1z' for y, row in enumerate(grid) for x, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<path fill="#fff" d="M0 0h{n}v{n}H0z"/><path d="{path}"/></svg>')
