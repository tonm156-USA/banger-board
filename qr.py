"""A small QR code maker for short web addresses (up to 53 characters).

Always makes a version 3 code (29x29) with mask 0. It uses medium error correction
when the address fits (up to 42 characters), otherwise low.
"""
SIZE = 29
# level: (data bytes, check bytes, format bits for mask 0)
LEVELS = {"M": (44, 26, 0b101010000010010), "L": (55, 15, 0b111011111000100)}


def multiply(a, b):
    """Multiply in the number system QR error correction uses."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return result


def check_bytes(data, count):
    divisor, root = [1], 1
    for _ in range(count):
        divisor = [a ^ multiply(b, root) for a, b in zip(divisor + [0], [0] + divisor)]
        root = multiply(root, 2)
    rest = list(data) + [0] * count
    for i in range(len(data)):
        factor = rest[i]
        for j, d in enumerate(divisor):
            rest[i + j] ^= multiply(d, factor)
    return rest[len(data):]


def level_for(text):
    for level, (data_bytes, _, _) in LEVELS.items():
        if len(text.encode("ascii")) <= data_bytes - 2:
            return level
    raise ValueError("Address is too long for this QR code")


def encode(text, level=None):
    level = level or level_for(text)
    data_bytes, count, _ = LEVELS[level]
    raw = text.encode("ascii")
    if len(raw) > data_bytes - 2:
        raise ValueError("Address is too long for this QR code")
    bits = f"0100{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    padding = (0xEC, 0x11)
    data += [padding[i % 2] for i in range(data_bytes - len(data))]
    return data + check_bytes(data, count)


def make(text):
    """Return rows of 0 and 1, where 1 is a dark square."""
    level = level_for(text)
    form = LEVELS[level][2]
    grid = [[None] * SIZE for _ in range(SIZE)]

    def put(x, y, dark):
        if 0 <= x < SIZE and 0 <= y < SIZE:
            grid[y][x] = int(dark)

    for i in range(SIZE):                                   # timing lines
        put(i, 6, i % 2 == 0)
        put(6, i, i % 2 == 0)
    for cx, cy in ((3, 3), (SIZE - 4, 3), (3, SIZE - 4)):   # corner markers
        for dx in range(-4, 5):
            for dy in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    for dx in range(-2, 3):                                 # small alignment marker
        for dy in range(-2, 3):
            put(22 + dx, 22 + dy, max(abs(dx), abs(dy)) != 1)

    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    second = [(SIZE - 1 - i, 8) for i in range(8)] + [(8, SIZE - 15 + i) for i in range(8, 15)]
    for spots in (first, second):
        for i, (x, y) in enumerate(spots):
            put(x, y, form >> i & 1)
    put(8, SIZE - 8, 1)

    bits = iter("".join(f"{b:08b}" for b in encode(text, level)))
    for right in (28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 8, 5, 3, 1):
        upward = (right + 1) & 2 == 0
        for step in range(SIZE):
            y = SIZE - 1 - step if upward else step
            for x in (right, right - 1):
                if grid[y][x] is None:
                    put(x, y, int(next(bits, "0")) ^ ((x + y) % 2 == 0))
    return grid


def phone_code(url):
    """QR code for the app's address. "#app" makes the phone open on the install steps."""
    for text in (url + "#app", url):
        try:
            return make(text)
        except ValueError:
            pass
    return None  # too long for our small codes; the page shows the address alone
