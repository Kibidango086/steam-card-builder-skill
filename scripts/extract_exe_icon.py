#!/usr/bin/env python3
"""Extract the product icon from a Windows .exe without needing icoutils.

A galgame's exe usually carries a single icon group holding 16/24/32/48/256px
frames. This walks the PE resource directory, rebuilds an .ico from those
frames, and writes the largest one as a PNG that build_artwork.py can use.

Requires either `pefile` (preferred) or nothing at all — the fallback parser
reads the PE headers directly. Requires Pillow only to write the PNG.

Usage:
    python3 extract_exe_icon.py --exe "/games/Game.exe" --out icon.png
    python3 extract_exe_icon.py --exe "/games/Game.exe" --out icon.png --also-ico
"""

import argparse
import struct
import sys
from pathlib import Path

RT_ICON = 3
RT_GROUP_ICON = 14


# --- PE parsing -------------------------------------------------------------


class PeResources:
    """Minimal PE resource-table reader: ICON and GROUP_ICON entries only."""

    def __init__(self, blob):
        self.data = blob
        if blob[:2] != b"MZ":
            raise ValueError("not a PE file (missing MZ signature)")
        pe_off = struct.unpack_from("<I", blob, 0x3C)[0]
        if blob[pe_off : pe_off + 4] != b"PE\0\0":
            raise ValueError("not a PE file (missing PE signature)")

        coff = pe_off + 4
        num_sections = struct.unpack_from("<H", blob, coff + 2)[0]
        opt_size = struct.unpack_from("<H", blob, coff + 16)[0]
        opt_off = coff + 20
        magic = struct.unpack_from("<H", blob, opt_off)[0]
        dd_off = opt_off + (96 if magic == 0x10B else 112)
        self.sections_off = opt_off + opt_size
        self.num_sections = num_sections

        res_rva, res_size = struct.unpack_from("<II", blob, dd_off + 2 * 8)
        if res_rva == 0:
            raise ValueError("no resource directory in this PE")
        self.res_base = self._rva_to_offset(res_rva)
        self.res_size = res_size

    def _rva_to_offset(self, rva):
        for i in range(self.num_sections):
            off = self.sections_off + i * 40
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", self.data, off + 8)
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return rawptr + (rva - vaddr)
        raise ValueError(f"RVA {rva:#x} is not inside any section")

    def _entries(self, dir_off):
        named, ids = struct.unpack_from("<HH", self.data, dir_off + 12)
        for i in range(named + ids):
            yield struct.unpack_from("<II", self.data, dir_off + 16 + i * 8)

    def _collect(self, dir_off, depth, path, out):
        if depth > 3:
            return
        for name_id, data_off in self._entries(dir_off):
            # The high bit of the *offset* field marks a subdirectory; the high
            # bit of the *name* field marks a string name instead of an ID.
            is_dir = bool(data_off & 0x80000000)
            ident = name_id & 0x7FFFFFFF
            if is_dir:
                self._collect(
                    self.res_base + (data_off & 0x7FFFFFFF), depth + 1, path + [ident], out
                )
            else:
                data_entry = self.res_base + data_off
                rva, size = struct.unpack_from("<II", self.data, data_entry)
                out.append((tuple(path), self._rva_to_offset(rva), size))

    def entries(self):
        found = []
        self._collect(self.res_base, 0, [], found)
        return found


def build_ico(frames):
    """Assemble an .ico from (width, height, bpp, blob) frames."""
    count = len(frames)
    header = struct.pack("<HHH", 0, 1, count)
    directory = b""
    images = b""
    offset = 6 + 16 * count
    for width, height, bpp, blob in frames:
        directory += struct.pack(
            "<BBBBHHII",
            0 if width >= 256 else width,
            0 if height >= 256 else height,
            0,
            0,
            1,
            bpp,
            len(blob),
            offset + len(images),
        )
        images += blob
    return header + directory + images


def extract(blob):
    """Return (largest_png_frame_bytes, ico_bytes, summary) from an exe blob."""
    res = PeResources(blob)
    groups, icons = {}, {}
    for path, offset, size in res.entries():
        if len(path) < 2 or path[0] not in (RT_ICON, RT_GROUP_ICON):
            continue
        rid = path[1]
        payload = blob[offset : offset + size]
        if path[0] == RT_GROUP_ICON:
            groups.setdefault(rid, payload)
        else:
            icons.setdefault(rid, payload)

    if not groups:
        raise ValueError("this exe has no icon resource")
    if not icons:
        raise ValueError("icon group found but no icon images")

    best_frames, best_area = [], -1
    for payload in groups.values():
        count = struct.unpack_from("<H", payload, 4)[0]
        frames = []
        for i in range(count):
            off = 6 + i * 14
            width, height, _colors, _res, _planes, bpp, size, idx = struct.unpack_from(
                "<BBBBHHIH", payload, off
            )
            body = icons.get(idx)
            if body is None:
                continue
            width = width or 256
            height = height or 256
            # Some resource compilers write bHeight as twice the real height
            # (the DIB stores the XOR and AND masks in one bitmap). Trust the
            # width for those so the frame list is not misleading.
            if height == width * 2:
                height = width
            frames.append((width, height, bpp, body))
        area = max((w * h for w, h, _b, _d in frames), default=0)
        if area > best_area:
            best_frames, best_area = frames, area

    if not best_frames:
        raise ValueError("icon group referenced no readable frames")

    best_frames.sort(key=lambda f: f[0] * f[1], reverse=True)
    return best_frames, build_ico(best_frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, help="Path to the game .exe")
    parser.add_argument("--out", required=True, help="Output PNG path")
    parser.add_argument("--also-ico", action="store_true", help="Also write an .ico next to the PNG")
    args = parser.parse_args()

    exe = Path(args.exe).expanduser()
    if not exe.is_file():
        sys.exit(f"No such exe: {exe}")

    frames, ico = extract(exe.read_bytes())
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)

    try:
        from PIL import Image
    except ImportError:
        sys.exit("Pillow is required: pip install Pillow")

    if args.also_ico:
        ico_path = out.with_suffix(".ico")
        ico_path.write_bytes(ico)
        print(f"ico -> {ico_path}")

    ico_path = out.with_suffix(".orig.ico")
    ico_path.write_bytes(ico)
    try:
        img = Image.open(ico_path)
        img.load()
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        img.save(out, "PNG")
    finally:
        ico_path.unlink(missing_ok=True)

    sizes = ", ".join(f"{w}x{h}@{bpp}" for w, h, bpp, _ in frames)
    print(f"png -> {out} ({img.width}x{img.height})")
    print(f"frames available: {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
