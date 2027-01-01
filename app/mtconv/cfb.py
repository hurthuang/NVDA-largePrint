# 最小的 OLE 複合文件（CFB）讀取：列出 stream、讀出某個 stream
import struct

FREE, ENDCHAIN = 0xFFFFFFFF, 0xFFFFFFFE


def read_streams(data):
	ssz = 1 << struct.unpack_from("<H", data, 30)[0]
	mssz = 1 << struct.unpack_from("<H", data, 32)[0]
	nfat = struct.unpack_from("<I", data, 44)[0]
	dirStart = struct.unpack_from("<I", data, 48)[0]
	cutoff = struct.unpack_from("<I", data, 56)[0]
	minifatStart, nminifat = struct.unpack_from("<II", data, 60)
	difatStart, ndifat = struct.unpack_from("<II", data, 68)
	difat = list(struct.unpack_from("<109I", data, 76))
	s = difatStart
	for _ in range(ndifat):
		off = 512 + s * ssz
		vals = struct.unpack_from("<%dI" % (ssz // 4), data, off)
		difat += vals[:-1]
		s = vals[-1]
	difat = [x for x in difat if x not in (FREE, ENDCHAIN)][:nfat]

	def sector(i):
		off = 512 + i * ssz
		return data[off:off + ssz]

	fat = []
	for i in difat:
		fat += struct.unpack("<%dI" % (ssz // 4), sector(i))

	def chain(start):
		out, seen = [], set()
		while start not in (ENDCHAIN, FREE) and start < len(fat) and start not in seen:
			seen.add(start)
			out.append(start)
			start = fat[start]
		return out

	def big(start):
		return b"".join(sector(i) for i in chain(start))

	dirdata = big(dirStart)
	entries = []
	for k in range(len(dirdata) // 128):
		e = dirdata[k * 128:(k + 1) * 128]
		nlen = struct.unpack_from("<H", e, 64)[0]
		name = e[:max(0, nlen - 2)].decode("utf-16-le", "replace")
		typ = e[66]
		start, size = struct.unpack_from("<IQ", e, 116)
		entries.append((name, typ, start, size & 0xFFFFFFFF))
	root = entries[0]
	ministream = big(root[2])
	minifat = []
	for i in chain(minifatStart):
		minifat += struct.unpack("<%dI" % (ssz // 4), sector(i))

	def small(start, size):
		out, seen = [], set()
		while start not in (ENDCHAIN, FREE) and start < len(minifat) and start not in seen:
			seen.add(start)
			out.append(ministream[start * mssz:(start + 1) * mssz])
			start = minifat[start]
		return b"".join(out)[:size]

	result = {}
	for name, typ, start, size in entries[1:]:
		if typ != 2:
			continue
		result[name] = small(start, size) if size < cutoff else big(start)[:size]
	return result
