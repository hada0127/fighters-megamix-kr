"""VCDIFF (RFC 3284) encoder for a patched track: every byte the source holds is copied, never carried.

encode(source, target, step, allowed) -> patch bytes that a stock `xdelta3 -d -s SOURCE` decodes.
  step     both files are compared in blocks of this size (one disc sector)
  allowed  [[start, end]..] the only target ranges that may differ from the source

A target byte outside `allowed` is copied from the same source offset (a difference there is an error). Inside,
any GRAM bytes in a row that occur anywhere in the source are copied from there, so no literal holds GRAM bytes in a
row of the source. Runs repeated inside one window of the target are copied from their first place."""
import zlib

GRAM = 8
WINDOW = 1 << 23            # largest target window every xdelta3 build accepts
MIN_SAME = 4                # shorter equal gaps between two literals inside a range stay in the literal


def varint(n):
    out = bytearray([n & 0x7F])
    while n := n >> 7:
        out.insert(0, n & 0x7F | 0x80)
    return bytes(out)


def match(a, i, b, j, end):
    """Length of the common run of a[i:] and b[j:end]."""
    n, limit = 0, min(len(a) - i, end - j)
    while n + 64 <= limit and a[i + n:i + n + 64] == b[j + n:j + n + 64]:
        n += 64
    while n < limit and a[i + n] == b[j + n]:
        n += 1
    return n


def source_index(source, target, spans):
    """{GRAM bytes: source offset} of the grams of the target spans that the source holds."""
    wanted = {target[i:i + GRAM] for s, e in spans for i in range(s, e - GRAM + 1)}
    index = {}
    for i in range(len(source) - GRAM + 1):
        gram = source[i:i + GRAM]
        if gram in wanted and gram not in index:
            index[gram] = i
    return index


def spans_of(source, target, step, allowed):
    """Parts of the allowed ranges inside changed blocks; fails on a difference outside of them."""
    out, k = [], 0
    for at in range(0, len(target), step):
        end = min(at + step, len(target))
        if source[at:end] == target[at:end]:
            continue
        pos = at
        while k < len(allowed) and allowed[k][1] <= at:
            k += 1
        for s, e in allowed[k:]:
            if s >= end:
                break
            s, e = max(s, at), min(e, end)
            if source[pos:s] != target[pos:s]:
                raise ValueError(f'target differs outside the registered ranges in {pos:#x}-{s:#x}')
            out.append((s, e))
            pos = e
        if source[pos:end] != target[pos:end]:
            raise ValueError(f'target differs outside the registered ranges in {pos:#x}-{end:#x}')
    return out


def operations(source, target, spans, index, start, end):
    """[(kind, size, address)] of target[start:end]; kind 'add' | 'src' | 'tgt', address = absolute offset."""
    ops, seen, pos = [], {}, start

    def copy(kind, address, size):
        if size:
            last = ops[-1] if ops else None
            if last and last[0] == kind and last[2] + last[1] == address:
                ops[-1] = (kind, last[1] + size, last[2])
            else:
                ops.append((kind, size, address))
    for s, e in spans:
        copy('src', pos, s - pos)
        pos = literal = s
        while pos < e:
            same = match(source, pos, target, pos, e)
            gram = target[pos:min(pos + GRAM, e)]
            best = ('src', pos, same) if same >= MIN_SAME or pos + same == e and same else None
            if same < GRAM and len(gram) == GRAM:
                if gram in index:
                    best = ('src', index[gram], match(source, index[gram], target, pos, e))
                if gram in seen and (n := match(target, seen[gram], target, pos, e)) > (best[2] if best else 0):
                    best = ('tgt', seen[gram], n)
            if best:
                if literal < pos:
                    ops.append(('add', pos - literal, literal))
                copy(*best)
                pos = literal = pos + best[2]
            else:
                seen.setdefault(gram, pos)
                pos += 1
        if literal < pos:
            ops.append(('add', pos - literal, literal))
    copy('src', pos, end - pos)
    return ops


def window(ops, target, start, end, source_size):
    """One VCDIFF window; the whole source is its source segment. Uses the default code table."""
    data, inst, addr = bytearray(), bytearray(), bytearray()
    near, slot, here = [0] * 4, 0, source_size
    for kind, size, at in ops:
        if kind == 'add':
            data += target[at:at + size]
            inst += bytes([1 + size]) if size <= 17 else b'\x01' + varint(size)
        else:
            address = at if kind == 'src' else source_size + at - start
            modes = [address, here - address] + [address - n for n in near]
            mode = min((m for m in range(6) if modes[m] >= 0), key=lambda m: modes[m])
            inst += bytes([19 + 16 * mode + size - 3]) if 4 <= size <= 18 else bytes([19 + 16 * mode]) + varint(size)
            addr += varint(modes[mode])
            near[slot] = address
            slot = (slot + 1) % 4
        here += size
    checksum = zlib.adler32(target[start:end]).to_bytes(4, 'big')           # xdelta3 extension, checked on decoding
    sizes = b''.join(varint(len(x)) for x in (data, inst, addr))
    body = varint(end - start) + b'\0' + sizes + checksum + data + inst + addr
    return b'\x05' + varint(source_size) + varint(0) + varint(len(body)) + body


def encode(source, target, step, allowed):
    spans = spans_of(source, target, step, allowed)
    index = source_index(source, target, spans)
    out = bytearray(b'\xd6\xc3\xc4\x00\x00')
    for start in range(0, len(target), WINDOW):
        end = min(start + WINDOW, len(target))
        part = [(max(s, start), min(e, end)) for s, e in spans if s < end and e > start]
        out += window(operations(source, target, part, index, start, end), target, start, end, len(source))
    return bytes(out)
