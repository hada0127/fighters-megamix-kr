"""gzip member with one dynamic Huffman block, the form that this game's inflate reads fastest.

Menus inflate the maps of their texts again in every pass of their loop. zlib and zopfli choose a fixed Huffman block for
a map of some tens of bytes; the game then builds the whole 288-code table again for each one, which takes about twice as
long as a dynamic block, and a menu that no longer finishes in time loses button presses (docs/qa/T4.md)."""
import heapq
import struct
import zlib

ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)      # RFC 1951, order of the code length codes
MATCH, REACH, END = (3, 258), 0x8000, 256


def ranges(first, extra_bits):
    """[(first value, extra bits)] per code."""
    out = []
    for bits in extra_bits:
        out.append((first, bits))
        first += 1 << bits
    return out


LENGTHS = ranges(3, [0] * 8 + [b for b in range(1, 6) for _ in range(4)])[:28] + [(258, 0)]
DISTANCES = ranges(1, [0] * 4 + [b for b in range(1, 14) for _ in range(2)])


def tokens(raw):
    """Greedy LZ77: literals as (byte, None), matches as (length, distance)."""
    out, at = [], 0
    while at < len(raw):
        best, distance = 0, None
        for start in range(at - 1, max(at - REACH, 0) - 1, -1):
            n = 0
            while n < MATCH[1] and at + n < len(raw) and raw[start + n] == raw[at + n]:
                n += 1
            if n > best:
                best, distance = n, at - start
        out.append((best, distance) if best >= MATCH[0] else (raw[at], None))
        at += best if best >= MATCH[0] else 1
    return out


def code_lengths(counts, size, limit):
    """Huffman code length per symbol (0 = unused); at least two codes, as zlib writes them."""
    counts = dict(counts)
    for spare in range(2):
        if len(counts) < 2:
            counts.setdefault(spare, 1)
    heap = [(n, s, (s,)) for s, n in counts.items()]
    heapq.heapify(heap)
    lengths = [0] * size
    while len(heap) > 1:
        a, b = heapq.heappop(heap), heapq.heappop(heap)
        for s in a[2] + b[2]:
            lengths[s] += 1
        heapq.heappush(heap, (a[0] + b[0], a[1], a[2] + b[2]))
    if max(lengths) > limit:                            # flatter counts give shorter codes
        return code_lengths({s: (n + 1) // 2 for s, n in counts.items()}, size, limit)
    return lengths


def codes(lengths):
    """{symbol: (code with its first bit lowest, length)}."""
    out, code = {}, 0
    for length in range(1, max(lengths) + 1):
        for symbol, n in enumerate(lengths):
            if n == length:
                out[symbol] = int(f'{code:0{n}b}'[::-1], 2), n
                code += 1
        code <<= 1
    return out


def count(symbols):
    out = {}
    for s in symbols:
        out[s] = out.get(s, 0) + 1
    return out


def coded(value, table):
    """(code, extra value, extra bits)."""
    code = max(i for i, (first, _) in enumerate(table) if first <= value)
    return code, value - table[code][0], table[code][1]


def runs(lengths):
    """Code lengths with runs of zeros shortened: [(symbol, extra value, extra bits)]."""
    out, at = [], 0
    while at < len(lengths):
        n = 1
        while lengths[at] == 0 and n < 138 and at + n < len(lengths) and lengths[at + n] == 0:
            n += 1
        if n >= 11:
            out.append((18, n - 11, 7))
        elif n >= 3:
            out.append((17, n - 3, 3))
        else:
            n = 1
            out.append((lengths[at], 0, 0))
        at += n
    return out


def compress(raw):
    parts = []                                          # [(is distance, code, extra value, extra bits)]
    for value, distance in tokens(raw):
        if distance is None:
            parts.append((False, value, 0, 0))
        else:
            code, *extra = coded(value, LENGTHS)
            parts += [(False, 257 + code, *extra), (True, *coded(distance, DISTANCES))]
    parts.append((False, END, 0, 0))
    literal = code_lengths(count(p[1] for p in parts if not p[0]), 286, 15)
    distance = code_lengths(count(p[1] for p in parts if p[0]), 30, 15)
    literal = literal[:max(257, max(i for i, n in enumerate(literal) if n) + 1)]
    distance = distance[:max(i for i, n in enumerate(distance) if n) + 1]
    header = runs(literal + distance)
    header_lengths = code_lengths(count(h[0] for h in header), 19, 7)
    used = max(i for i, s in enumerate(ORDER) if header_lengths[s]) + 1

    out, at = 0, 0

    def put(value, bits):
        nonlocal out, at
        out |= value << at
        at += bits
    put(0b101, 3)                                       # last block, dynamic
    put(len(literal) - 257, 5)
    put(len(distance) - 1, 5)
    put(used - 4, 4)
    for s in ORDER[:used]:
        put(header_lengths[s], 3)
    table = codes(header_lengths)
    for symbol, *extra in header:
        put(*table[symbol])
        put(*extra)
    tables = codes(literal), codes(distance)
    for is_distance, symbol, *extra in parts:
        put(*tables[is_distance][symbol])
        put(*extra)
    return (b'\x1f\x8b\x08\0\0\0\0\0\x02\xff' + out.to_bytes((at + 7) // 8, 'little')
            + struct.pack('<2I', zlib.crc32(raw), len(raw) & 0xFFFFFFFF))
