# Goggles 3 analog receiver mod (open source)

Goal: a natartos mod that adds an **Analog** entry to the More menu on DJI Goggles 3 (fw v01.00.1600).
It receives a normal 5.8 GHz analog FPV signal on the goggles' own radio, with band/channel tuning and Search.

Proof that the hardware can do it: Visor's closed, unreleased "Analog VRX" beta (Dec 2026) uses the
goggles' own software-defined radio with no extra hardware. Nothing open source exists yet.

## Pieces

| Piece | Status | How |
|---|---|---|
| Root + ADB | solved | toolya |
| Menu entry | solved | natartos `natartos_menu_register` (see `mods/template`) |
| Full-screen video out | solved | natartos `app` type: write BGRA to `/data/local/tmp/fb_shared`, overlay mod injects it (see `mods/doom`, `mods/stream`) |
| Joystick input | solved | `/dev/input/event*` gpio_keys (see `doomgeneric_goggles.c`) |
| **Tune radio to 5645-5945 MHz** | unknown | find the control path that the `sdr_agent` / libwlm / Sparrow2 modem uses |
| **Get raw IQ/ADC samples out** | unknown, this is the whole project | probe for a diag/capture path (C5VRX does it on an ESP32 via MODEM_DIAG) |
| FM demod + PAL/NTSC decode | normal DSP | runs on 4x Cortex-A55; test offline on recorded captures first |
| Band/channel/Search UI | easy once tuning works | Search = sweep 48 channels, rank by power |

## Findings from the real goggles (2026-12-03, fw build 32055)

- The radio is a separate chip, **Sparrow2** (a.k.a. S2 / pigeon / P1), driven by the `dji_sdrs_agent`, `dji_wlm` and `dji_amt` services.
- The goggles talk to it with DUML: `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 0x9 -c <cmd> <hex payload>` (host 14 = own S2, 9 = peer).
- **`/system/bin/sdr_shell`** sends a text command to a CLI running *inside* the S2: cmd set 0x9, cmd id 0x55, payload `00640018` + ASCII + `\r`.
  The reply comes back as hex. This is the most likely way to tune the radio and find any IQ/ADC capture command.
- The modem has an **AMT** state (factory RF test, CPS state 0x06). Factory RF test modes usually allow fixed-frequency receive.
- S2 console logs are in `/blackbox/flightNNNN/sdrs/SDRUART-*.log`.
- Blocker: the ADB shell (`u:r:su:s0`) can't write `/tmp`, so `dji_mb_ctrl` fails on its lock file, and SELinux blocks mounts.
  Ways round it: send the same DUML packet from the Mac over USB (like toolya does), or run it from inside `dji_glasses` via a natartos mod.
- Mac-side DUML (`duml.py`, framing checked against toolya's known packet): in ADB mode the goggles expose
  CDC serial (`/dev/cu.usbmodem*`) + ADB, but the serial port never answers DUML, even with toolya's handshake and DTR set.
  toolya's DUML interface (iface 4, EP 0x04/0x85) only exists in DUML (pre-ADB) USB mode.
- toolya has a session-only SELinux permissive toggle (`busybox devmem` poke of `selinux_state`; resets on reboot).
  With it, `dji_mb_ctrl` / `sdr_shell` should run straight from ADB.
- `ps` only shows our own processes (SELinux). Use `getprop | grep init.svc` to see services.
- **Never run** `burn_otp_sparrow2_0.sh`, `pro_sparrow2_0.sh` or `get_upload_sparrow2_0.sh`: they reflash or burn the radio chip.

### CONFIRMED on real goggles (2026-12-03, SELinux set permissive this session via toolya)

- **DUML to the radio works.** Known-good binary query (hw version) replies:
  `dji_mb_ctrl -S test -R diag -g 14 -t 0 -s 9 -c 0x2c 544D190500000000`
  → `Resp message len=28 ... 53 70 61 72 72 6f 77` = ASCII **"Sparrow"**. Routed to machine 0 / host **0x0e00** (sdr_agent).
  So we can send commands to the S2 and read its hex replies straight from an ADB shell (no Mac USB, no mod needed).
- **The text shell (cmd 0x55) is silent.** `sdr_shell help`, `?`, long timeout → always `error -1002` (no response).
  The interactive CLI task isn't listening on the S2 in this state. Easy path is out; use binary DUML instead.
- Mac serial DUML stays a dead end in ADB mode (see above). ADB + `dji_mb_ctrl` is the working transport.

### Static RE of the pulled binaries (2026-12-03, done on the Mac)

- **No raw-sample API in userspace.** `dji_sdrs_agent` / `dji_wlm` / `dji_amt` have *no* `iq`/`adc`/`spectrum`/`capture` RF
  symbols. So raw IQ, if it exists at all, lives inside the **Sparrow2 firmware** and is reachable only by a DUML command
  to the chip — not a userspace call. (Same shape as C5VRX tapping the ESP32 PHY diag path.) This is the make-or-break unknown.
- **Frequency control is DUML-to-S2, and the exact cmd is not a static constant.** `dji_wlm` is the digital link manager:
  "channel" = video-link channel, and RF is picked via an *ability negotiation* (`manual_select_freq`, `freq_band_5_8G`,
  `freq_band_5_2G`, bandwidths 0.5/1.4/3/10/20/40/60/80M). The actual per-tune command must be **observed from DJI's own
  traffic**, not guessed.
- **`dji_amt` factory RF test is gated by `mp_state`** — this unit is `mp_state=production`, `secure_debug=0`, so the factory
  RF shortcut is closed.
- **Red herring:** "freq"/"freq_times"/"real:%.2fHz" in `dji_sdrs_agent` = parameter-manager *poll rate*, not RF frequency.
- **The Sparrow2 has a live, readable console.** `/blackbox/flight0153/sdrs/`:
  - `SDRUART-*.log` — the S2's text console (boot: fastboot image loads, `bsp_init`, gpio). Pulled to `recon-out/s2logs/`.
  - `S2Whole-*.log` — ~100 MB binary, a new one every ~7 min: full S2 telemetry/trace.
  This is the window into the radio. The matching *input* path is the text shell (cmd 0x55) — which still times out, so
  input isn't open yet even though output flows.
- Lead noted, not run: `dji_sdrs_agent` embeds `dji_mb_ctrl ... -g 9 -t 0 -s 6 -c 0x2f -1 0x01` (to peer/UAV, cmd_set 6).

### Live console findings (2026-12-03, radio idle + analog VTX test)

The Sparrow2 console (`SDRUART`) is extremely verbose and structured: lines are `{task}INFO:<SDRAP>[T=TAG]KEY="..."`.
Event tags seen: EVENT, FLOW_CTRL, forward, TEMPERATURE, cp_stat, MEM_DESC, sys, LINK_STATE, MSG_FILTER, HD_PWR, cps, HDVT, FC_OSD.

- **The PHY runs a continuous RX "capture" via a LOCAL_CMD interface:** `[LOCAL_CMD][capture][RX]local cmd: 0x8018`,
  firing every cycle. "capture" is DJI's own word for the receive grab. **This LOCAL_CMD interface is the radio's control
  surface, and 0x8018 is the live RX capture** — the single most promising lead for getting raw samples. (Idle shows only
  0x8018; other local-cmd ids should appear when DJI actively drives the radio.)
- Idle state: `mode: GND`, `cps: link0 search` (searching, unpaired), hopping `REAL_V1_FREQ` 8-11 on `sdr_band:2`.
  `phy_arg_1 0 0 0 0 <hex> 0 300 104 0 0` — the varying hex field is a counter/timestamp, **not** a signal/RSSI reading.
- **Analog VTX test: the stock radio did NOT react at all** — stayed in digital GND search. Confirms stock firmware is blind
  to analog, so there is no stock "analog tune" to observe. Analog RX must be *commanded* (raw-RX mode), not waited for.
- Captures saved: `recon-out/s2logs/baseline_tail.bin`, `vtx_on.bin` (text console), `S2Whole-0153-01.log` (100 MB binary trace,
  different encoding — not plain strings; can be deleted to save space).

### DJI drone connect test (2026-12-03) — what the console showed

- **Link transition captured:** `cps: link0 search → connected`, `cps0` 7→2→8. Connecting works and is visible.
- **Wider frequency hopping once connected:** `REAL_V1_FREQ` jumps from the idle 8-11 set to 9,10,11,18,21,22,26,31,38 —
  the full digital hop set. These are **indices, not MHz**; the index→MHz map is not printed (the CP handles it internally).
- **Second capture variant at connect:** `[LOCAL_CMD][capture][RX] 0x8001` (one-shot, likely RX init/config) vs the periodic
  `0x8018`. Steady-state connected is back to only `0x8018`. So capture has at least two modes.
- **CP control command seen:** `cmd 0x091a set to cp ret 0` — a DUML (cmd_set 0x09, id 0x1a) issued to the coprocessor at
  connect. CP commands fire only at **state transitions**, not in steady state. 0x091a is a concrete RE target.
- `cp_role=2` (glasses/ground), `sdr state=6`, S2 `hw ver=0x8ccd0000`, drone `sdr id 0x37480619`.
- **CORRECTION / caution:** an earlier pass matched "5xxx" as MHz — those were mostly **byte/throughput counters**
  (`rx_size`, FWD tables, usb_heap), NOT frequencies. This log did **not** prove the radio tunes the analog band. Hardware
  feasibility still rests on Visor's external demo, not on anything measured here. Don't repeat the MHz claim without real data.

### Two ways forward (passive analog observation is now exhausted)

1. **Catch a transition, not steady state.** CP commands (like `0x091a`) and the `0x8001` capture-config only fire when the
   link changes. To collect the tune/band command set, capture the console across a **channel or band change** (change the
   drone's channel, or toggle goggles RF settings) — steady state only shows the periodic `0x8018`.
2. **Reverse-engineer the control path in the libraries** (no hardware, no firmware dump needed): find where `dji_wlm` /
   `dji_sdrs_agent` build the `cmd_set 0x09` CP commands (0x1a, 0x2c known) and the `0x8018`/`0x8001` capture local-cmds.
   That reveals the payload format for set-frequency and capture-config, and whether capture output is readable/redirectable.
   This is the make-or-break path to raw IQ + analog retune. `-c 0x2c` style reads stay safe; never fire guessed write cmds.

### Library RE conclusion (2026-12-03) — the critical code is in firmware we can't read

Tooling: `recon-out/re_xref.py` (capstone + pyelftools) does string/immediate xref + disassembly on the stripped aarch64 ELFs.

- **The capture/tune logic is NOT in the readable userspace binaries.** The console strings that name the mechanism —
  `[LOCAL_CMD][capture][RX]`, `cmd 0x%x set to cp` — are printed by the **Sparrow2 CP firmware**, i.e. the encrypted
  `bootarea.img` / `cmpu` blob that only the (brick-risk, off-limits) `*_sparrow2_0.sh` scripts touch. We cannot dump it
  with current access.
- `dji_wlm` / `dji_sdrs_agent` are the e3t-side link manager + SDR agent. They forward opaque payloads to the S2 over the
  message bus; their own code is link management, reporting, and logging. No readable "set frequency = N MHz" table.
- **Immediate-grep for command ids is unreliable here:** `0x91a` in `dji_wlm` is source line 2330 of `wlm_agt_mgr.c`
  (`wlm_recv_bandwith_task`), passed to a logger as `%s(%d)` — a line number, not the CP command id. Reliable RE would mean
  resolving each message-bus send call site and its cmd_set/cmd_id args, a large effort with low yield while the S2 side is dark.

**Bottom line:** the make-or-break capability (raw IQ out of the RX capture + retune to analog) lives inside the Sparrow2
firmware, which is encrypted and not dumpable at this access level. That is why Visor's method isn't obvious from the device:
it is either an S2-firmware patch or a private S2 diag command. Honest options from here, none cheap:
  - get / decrypt the S2 firmware (hard; the reflash/OTP scripts are the brick-risk ones — do not run);
  - black-box probe S2 DUML for a diag/sample-readback command (means guessing write commands — against the no-brick goal);
  - learn Visor's actual method (closed source; not available to us).
Static RE of the files we have has reached its useful limit. The console/DUML read tooling (`duml.py`, `re_xref.py`,
`recon.sh`, the s2logs captures) is all reusable for any of the above.

### Earlier notes

With a signal source (any analog VTX, or a DJI drone for the digital case), `tail -f` the `SDRUART` console and watch for
the frequency/RX lines while the radio changes channel. That reveals the human-readable tune path and, ideally, whether the
S2 can be put into a raw-RX/diag mode. Only after the tune + capture commands are known does the on-goggle demod + menu get built.
Keep sending **read-only** DUML (`-c 0x2c` style) only; never guess write/tune command ids blind.

## Order

1. `./recon.sh` with goggles connected: which process owns the modem, what device nodes and firmware exist,
   and any strings in the binaries that point to sample capture or tuning.
2. Hook that process with a natartos LD_PRELOAD that logs `open`/`ioctl`/`mmap` on the modem nodes while you
   change DJI channels, to learn the tuning call.
3. Find a capture path, record a few seconds of IQ next to an analog VTX, and decode it offline on the Mac.
4. Only then: write the on-goggle demod app plus the menu.

## Safety

- Three rapid crashes of `dji_glasses` drop the goggles into SAFE MODE (natartos `mods/stream/RESEARCH.md`).
  Reset bootcount when testing hooks.
- Never write to `/system`. natartos stays on `/vendor` and `/data`.
- Don't transmit. Receive only.

## Related work (found 2026-12-04)

The open-source Goggles 3 scene grew fast in late Nov–Dec 2026. Two *different* "analog on G3" architectures now exist:

**External Wi-Fi-SDR dongle → PC → goggles (solved, open source):**
- **gilankpam/kepyur** — an RTL8812BU/RTL8822B Wi-Fi chip repurposed as an SDR to receive analog + HDZero FPV (Android/Mac).
  This is the receiver engine.
- **juliensnz/goggles3-analog** — kepyur on a Mac, decoded analog piped into the goggles over the tinkerglass **PC Display**
  USB bridge. Flown, 60 fps, ~47 ms glass-to-glass. A ~€15 dongle does the RX; the goggles are a USB monitor, Mac-tethered.
- **Pwn3dP4nd4/FPV-PitScope** — another kepyur-based analog RX (Windows/Linux).

**The goggles' own Sparrow2 radio (what this repo targets): still nobody, open source.** Only Visor does it (closed,
unreleased beta, fw `01.00.1600`); DJI's FAQ says the goggles don't support analog. The internal-radio route — no extra
hardware, goggles standing alone — is still unclaimed, and still behind the encrypted S2 firmware (see above).

Infra worth reusing:
- **tinkerglass-org/tinkerglass** — a more mature, non-destructive mod platform than natartos (SDK `tg.h`, `./tg` CLI,
  WebUSB installer, health-check rollback, never writes `/system`; same toolya+natartos AGPL lineage). Targets fw
  `01.00.1600` — Visor's analog-beta firmware. Better base than raw natartos for the eventual "Analog" menu.
- **wdunn001/dji-goggles3-device-reference** — sanitized device ref + DUML host tools over USB bulk iface 4; the *same*
  ADB-enable packet we validated (`01 1b 2a 07 64 40`), plus a kallsyms-from-`/dev/mem`-dump tool and capstone disasm.

## How to continue

The blocker is learning the S2 command(s) for analog capture/retune — ideally *without* decrypting firmware. Everything
below is receive-only; none of it writes `/system` or runs the `*_sparrow2_0.sh` scripts.

1. **Trace the stock firmware's own CP commands (do first).** Push `frida-server` (arm64) to `/data/local/tmp` (writes
   nothing to `/system`), hook `write`/`ioctl` on the fd that talks to the CP (`recon.sh` finds which process/fd owns the
   modem node), and **diff the command stream** across boot / link-to-drone / channel-change / signal-loss. Whatever
   precedes the `[capture][RX] 0x8018` events is the capture control; commands unique to a channel change are the tuning
   controls. This records the real protocol instead of guessing from stripped binaries, and needs no firmware dump.
2. **Find the sample buffer.** Locate the `mmap`/`ioctl` that maps CP sample memory into userspace, then dump it under a
   known RF input. The make-or-break question: raw-ish IQ (feed a software FM/analog demod on the A55 cores) or already
   past the digital demodulator? wdunn001's kallsyms-from-`/dev/mem` path helps map kernel symbols for this.
3. **Get the firmware off-device.** Pull the S2 image from a DJI OTA update bundle (not the live device), then it is a
   decryption problem (keys usually in bootrom/secure world on these Unisoc SoCs). Deep secure-boot RE.
4. **Ask the people who did it.** Visor devs, grom-labs (toolya/natartos), the kepyur/tinkerglass authors. One reply could
   say whether analog is a CP command or a buffer tap, and collapse months of RE.
5. **Hardware tap (confirmation only).** Logic analyzer on the CP↔SoC DMA/SPI lines, or an SDR to confirm the front-end tune.

If you only want analog in the goggles *today*, skip all of this: **kepyur + juliensnz/goggles3-analog + a ~€15 TP-Link
Archer T3U Plus** already works (external dongle + Mac tether).
