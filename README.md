# Goggles 3 Analog RX — research notes

Reverse-engineering notes and tooling toward an **open-source analog FPV receiver** for the DJI Goggles 3 — a
[natartos](https://github.com/grom-labs/natartos) plugin that would add an "Analog" menu to tune/search a normal 5.8 GHz
analog video signal on the goggles' **own** radio, no extra hardware.

Visor's closed, unreleased "Analog VRX" beta (Dec 2026) shows the hardware can do it. This repo is an attempt to work out
*how*, in the open. **It is incomplete** — see the honest conclusion below.

> **Scope:** this is about the goggles' *internal* radio. If you just want analog in a Goggles 3 today, that is already
> solved open-source with an external ~€15 Wi-Fi-SDR dongle piped in over USB — see **Related work**. The internal-radio
> route (no extra hardware, goggles standing alone) is the part still unsolved, and what this repo chases.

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

## Related work (Dec 2026)

The open-source Goggles 3 scene moved fast in late 2026. **None of these do analog on the goggles' *own* radio** — that is
still only Visor (closed) — but they are the state of the art, and the external-dongle route below already works today:

| Project | What it is |
|---|---|
| [gilankpam/kepyur](https://github.com/gilankpam/kepyur) | An RTL8812BU/8822B Wi-Fi chip used as an SDR to receive analog + HDZero FPV. The receiver engine. |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | kepyur → Mac → Goggles 3 over the tinkerglass PC Display USB bridge. Flown, 60 fps, ~47 ms glass-to-glass. External dongle + Mac tether; the goggles are a USB monitor, not the receiver. |
| [Pwn3dP4nd4/FPV-PitScope](https://github.com/Pwn3dP4nd4/FPV-PitScope) | Another kepyur-based analog RX (Windows/Linux). |
| [tinkerglass-org/tinkerglass](https://github.com/tinkerglass-org/tinkerglass) | Non-destructive G3 mod platform (SDK `tg.h`, `./tg` CLI, WebUSB installer, health-check rollback; same AGPL lineage as natartos). A better base than raw natartos for the eventual "Analog" menu. Targets fw `01.00.1600`, Visor's analog-beta firmware. |
| [wdunn001/dji-goggles3-device-reference](https://github.com/wdunn001/dji-goggles3-device-reference) | Sanitized device reference + DUML host tools over USB bulk iface 4; same ADB-enable packet this repo validated, plus a kallsyms-from-`/dev/mem` tool and capstone disasm. |

How these fit the internal-radio goal, and the concrete next moves: [`PLAN.md`](PLAN.md) → *Related work* and *How to continue*.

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
[grom-labs/natartos](https://github.com/grom-labs/natartos) (AGPL-3.0), the
[tinkerglass](https://github.com/tinkerglass-org/tinkerglass) mod platform, the
[kepyur](https://github.com/gilankpam/kepyur) Wi-Fi-SDR receiver, and
[wdunn001/dji-goggles3-device-reference](https://github.com/wdunn001/dji-goggles3-device-reference). This repo copies no
code from them; it references their protocol and plugin model. No license is set yet — pick one before you rely on it.
