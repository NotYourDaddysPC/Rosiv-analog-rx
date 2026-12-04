# Goggles 3 Analog RX — research notes

Reverse-engineering notes and tooling toward an **open-source analog FPV receiver** for the DJI Goggles 3 — a
[natartos](https://github.com/grom-labs/natartos) plugin that would add an "Analog" menu to tune/search a normal 5.8 GHz
analog video signal on the goggles' **own** radio, no extra hardware.

Visor's closed, unreleased "Analog VRX" beta (Dec 2026) shows the hardware can do it. This repo is an attempt to work out
*how*, in the open. **It is incomplete** — see the honest conclusion below.

## Status: blocked at the firmware boundary

- ✅ Root + ADB via [toolya](https://github.com/grom-labs/toolya); console/DUML access to the **Sparrow2** radio works.
- ✅ Confirmed we can send DUML commands to the radio and read replies (e.g. hw-version query returns ASCII `Sparrow`).
- ✅ Mapped the radio's behaviour from its own console log: a continuous PHY **RX "capture"** (`[LOCAL_CMD][capture][RX] 0x8018`),
  frequency-index hopping, link states, and a control command surface (`cmd 0x…… set to cp`).
- ❌ **The make-or-break capability — getting raw IQ out of that capture and retuning to analog — lives inside the Sparrow2
  CP firmware, which is encrypted and not dumpable at this access level.** The e3t-side Linux binaries only forward opaque
  payloads. So this can't be finished by reading the files on the device alone.

Full write-up, findings, and every dead end: [`PLAN.md`](PLAN.md).

## Tooling (all read-only toward the device)

| File | What it does |
|------|--------------|
| `duml.py` | Build/send one DUML command over the goggles' USB serial and print replies. CRC/framing are protocol facts; the test vector is from toolya. |
| `recon.sh` | Read-only probe of a rooted G3: services, device nodes, modem firmware, radio binaries. Writes nothing to the device. |
| `recon-out/re_xref.py` | capstone + pyelftools xref/disassembly for the stripped aarch64 binaries (string refs, immediates, disasm). |

## Not included (on purpose)

- **DJI's proprietary binaries** pulled from the goggles (`dji_wlm`, `dji_sdrs_agent`, …) — copyright; pull your own from your device.
- **Raw firmware/console log dumps** — large, and contain device identifiers. The relevant lines are quoted in `PLAN.md`.

## ⚠️ Safety

- Modding your goggles may **void warranty / get your DJI account banned** (see toolya's notice).
- **Never** run the Sparrow2 reflash/OTP scripts (`burn_otp_sparrow2_0.sh`, `pro_sparrow2_0.sh`, `get_upload_sparrow2_0.sh`)
  and **never write to `/system`** — dm-verity can brick the device with no known recovery.
- Do radio work **receive-only**; don't transmit.

## Credits

Builds on the work of [grom-labs/toolya](https://github.com/grom-labs/toolya) and
[grom-labs/natartos](https://github.com/grom-labs/natartos) (AGPL-3.0). This repo copies no code from them; it references
their protocol and plugin model. No license is set yet — pick one before you rely on it.
