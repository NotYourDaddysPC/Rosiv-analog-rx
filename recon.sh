#!/usr/bin/env bash
# Read-only probe of a rooted DJI Goggles 3 (toolya ADB enabled).
# Answers the one question the analog mod depends on: can we get raw radio samples
# (IQ / ADC / diag capture) out of the Sparrow2 modem, and can it tune 5645-5945 MHz?
# Writes nothing to the goggles. Output goes to ./recon-out/
set -u
OUT="$(dirname "$0")/recon-out"
mkdir -p "$OUT/pulled"
adb get-state >/dev/null 2>&1 || { echo "No ADB device. Enable ADB with toolya first."; exit 1; }

# G3's interactive shell is broken, so every command is one-shot.
run() { echo "== $1" ; adb shell "$1" 2>&1; echo; }

{
  run 'getprop | grep -iE "version|build|product|board|platform"'
  run 'ps -A -o PID,NAME,ARGS 2>/dev/null || ps -A'
  run 'ls -la /vendor/modem_firmware /vendor/modem_firmware/sparrow2'
  run 'cat /etc/wlm_cfg.json /system/etc/dji.json 2>/dev/null'
  run 'ls -la /dev | grep -iE "sdr|modem|sparrow|pigeon|iq|adc|diag|spi|dma|cp|sprd|rf|wlm|bb"'
  run 'ls /sys/kernel/debug 2>/dev/null; mount | grep -i debugfs'
  run 'ls /sys/class; ls /sys/bus/platform/devices | grep -iE "modem|sparrow|sdr|rf|bb|cp"'
  run 'cat /proc/interrupts | grep -iE "modem|sdr|sparrow|bb|rf|dma"'
  run 'cat /proc/iomem 2>/dev/null | head -80'
  # Debug/test tools DJI often ships: anything with iq/sdr/capture/diag/test/freq in the name.
  run 'for d in /system/bin /system/xbin /vendor/bin /usr/bin /bin; do ls $d 2>/dev/null | grep -iE "sdr|iq|capture|diag|test|freq|rf|modem|sparrow|pigeon|wlm|gfsk|dump|calib" | sed "s|^|$d/|"; done'
  run 'ls /system/lib64 /vendor/lib64 2>/dev/null | grep -iE "sdr|wlm|modem|sparrow|pigeon|rf|bb"'
  # Which process owns the radio: whoever holds the modem device nodes is what we hook/talk to.
  run 'for p in /proc/[0-9]*; do l=$(ls -l $p/fd 2>/dev/null | grep -iE "/dev/[^ ]*(sdr|modem|sparrow|pigeon|bb|cp|rf|wlm|dma|spi|uio|mem)"); [ -n "$l" ] && echo "### $(cat $p/cmdline | tr "\0" " ")" && echo "$l"; done'
  run 'for p in /proc/[0-9]*; do grep -lqE "wlm|sdr|sparrow|modem" $p/maps 2>/dev/null && echo "$(basename $p) $(cat $p/cmdline | tr "\0" " ")"; done'
  run 'ls -la /vendor/natartos /vendor/natartos/mods 2>/dev/null'
  # Free space and CPU: software FM + composite decode needs headroom.
  run 'df -h; cat /proc/cpuinfo | grep -iE "processor|hardware|features" | head; free 2>/dev/null'
} > "$OUT/probe.txt"

# Pull the modem firmware and link-layer binaries for offline string search (read-only on device).
adb pull /vendor/modem_firmware "$OUT/pulled/" >/dev/null 2>&1
for f in $(adb shell 'ls /system/bin/*sdr* /system/bin/*wlm* /vendor/bin/*sdr* /vendor/bin/*wlm* /system/lib64/libwlm* /vendor/lib64/*sdr* 2>/dev/null' | tr -d '\r'); do
  adb pull "$f" "$OUT/pulled/" >/dev/null 2>&1
done

# Offline: which pulled files mention sample capture or tuning?
grep -rliaE "iq_?(dump|capture|sample)|adc_?(dump|capture)|raw_?sample|diag|loopback|set_?freq|center_?freq|5745|5658|5645" "$OUT/pulled" > "$OUT/interesting-files.txt" 2>/dev/null
grep -rhaoE "[A-Za-z_]*(iq|IQ|adc|ADC|capture|freq|Freq|diag)[A-Za-z_]*" "$OUT/pulled" 2>/dev/null | sort | uniq -c | sort -rn | head -200 > "$OUT/interesting-strings.txt"

echo "Done. Send me recon-out/probe.txt, interesting-files.txt and interesting-strings.txt."
