#!/usr/bin/env python3
"""Find xrefs in a stripped aarch64 ELF: to a .rodata string, or to an immediate constant.

  re_xref.py <elf> str "<substring>"      # code sites that load a string containing substring
  re_xref.py <elf> imm 0x8018 [0x8001..]  # code sites that materialize these immediates (movz/movk)
  re_xref.py <elf> dis 0x1234 0x80        # disassemble 0x80 bytes at vaddr 0x1234
"""
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN

elf = ELFFile(open(sys.argv[1], "rb"))
text = elf.get_section_by_name(".text")
TADDR = text["sh_addr"]
code = text.data()
md = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
md.detail = True


def rodata_find(sub):
    """vaddrs of C strings in rodata/data.rel.ro containing sub (bytes)."""
    hits = []
    for sn in (".rodata", ".data.rel.ro", ".data"):
        s = elf.get_section_by_name(sn)
        if not s:
            continue
        d, base = s.data(), s["sh_addr"]
        start = 0
        for i, b in enumerate(d):
            if b == 0:
                if sub in d[start:i]:
                    hits.append((base + start, bytes(d[start:i])))
                start = i + 1
    return hits


def adrp_add_targets():
    """Map each code vaddr that finishes an ADRP(+ADD) to the pointer it forms."""
    out = {}
    pageregs = {}
    for ins in md.disasm(code, TADDR):
        m = ins.mnemonic
        if m == "adrp":
            rd = ins.operands[0].reg
            pageregs[rd] = ins.operands[1].imm
        elif m == "add" and len(ins.operands) == 3 and ins.operands[2].type == 2:  # imm
            rn = ins.operands[1].reg
            if rn in pageregs:
                out[ins.address] = pageregs[rn] + ins.operands[2].imm
        elif m in ("ldr",) and len(ins.operands) == 2 and ins.operands[1].type == 3:  # mem
            base = ins.operands[1].mem.base
            if base in pageregs:
                out[ins.address] = pageregs[base] + ins.operands[1].mem.disp
    return out


def func_start(vaddr):
    """Walk back to the nearest stp x29 (frame setup) as a cheap function-start guess."""
    off = vaddr - TADDR
    for a in range(off & ~3, max(0, off - 0x800), -4):
        for ins in md.disasm(code[a:a + 4], TADDR + a):
            if ins.mnemonic == "stp" and "x29" in ins.op_str and "sp" in ins.op_str:
                return TADDR + a
    return None


cmd = sys.argv[2]
if cmd == "str":
    sub = sys.argv[3].encode()
    strs = rodata_find(sub)
    print(f"# {len(strs)} string(s) matching {sub!r}:")
    for a, s in strs[:20]:
        print(f"  {a:#010x} {s[:70]!r}")
    targets = {a for a, _ in strs}
    xr = adrp_add_targets()
    print("# code xrefs:")
    for site, tgt in sorted(xr.items()):
        if tgt in targets:
            fs = func_start(site)
            print(f"  ref@{site:#010x} -> {tgt:#010x}" + (f"  (func ~{fs:#010x})" if fs else ""))
elif cmd == "imm":
    wants = {int(x, 0) for x in sys.argv[3:]}
    pend = {}
    for ins in md.disasm(code, TADDR):
        if ins.mnemonic in ("mov", "movz", "movk", "orr") and len(ins.operands) >= 2 and ins.operands[-1].type == 2:
            rd = ins.operands[0].reg
            imm = ins.operands[-1].imm
            if ins.mnemonic == "movk":
                sh = ins.operands[-1].shift.value if ins.operands[-1].shift.value else 0
                pend[rd] = (pend.get(rd, 0)) | (imm << sh)
            else:
                pend[rd] = imm
            if pend.get(rd) in wants:
                fs = func_start(ins.address)
                print(f"  {ins.address:#010x}: {ins.mnemonic} {ins.op_str}  => {pend[rd]:#x}" + (f"  (func ~{fs:#010x})" if fs else ""))
elif cmd == "dis":
    va, n = int(sys.argv[3], 0), int(sys.argv[4], 0)
    off = va - TADDR
    for ins in md.disasm(code[off:off + n], va):
        print(f"  {ins.address:#010x}: {ins.mnemonic:8} {ins.op_str}")
