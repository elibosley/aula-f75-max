# Share S75 Pro diagnostics

S75 Pro firmware is experimental. Source builds and emulation pass, but physical
recovery, screen wiring, radio and charging behavior have not been validated.
Normal installation stays disabled until those checks pass on real hardware.

1. Download the desktop application for your operating system from GitHub Releases.
2. Connect one S75 Pro using a USB data cable and select its wired mode.
3. Open **Keyboard → Install Custom Firmware**, then **Share S75 diagnostics**.
4. Select **Collect USB diagnostics** and review the report. It contains the app
   version, operating system family and allowlisted USB descriptor fields. It
   excludes serial numbers, HID paths, key input, settings and firmware dumps.
5. Select **Open GitHub issue draft**. Sign in to GitHub, add your keyboard
   revision/product link and observations, then submit the issue. Issues are
   public; nothing is submitted by the app automatically.

Collection only enumerates USB descriptors. It does not open the keyboard,
enter recovery or change firmware. If detection fails, use a different data cable
and USB port, select wired mode, then collect again. The failed-detection report
can also be shared through the issue draft.

## Record a stock recovery check on Windows

The standalone [recovery reporter](../scripts/s75_recovery_report.py) records
three USB snapshots while you move the keyboard from stock mode to recovery
and back. If factory recovery appears, it queries the MCU family, chip
revision, boot options, security state and installed firmware checksum. The
expected S1-2808 V1.10 checksum is `d100`. A missing recovery interface,
unexpected reply or different checksum is useful evidence too.

Save the reporter in a local folder. Open PowerShell in that folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install hidapi==0.15.0
.\.venv\Scripts\python.exe .\s75_recovery_report.py
```

Keep the keyboard case closed. Connect only the S75 Pro over a USB data cable
in wired mode and close Studio and the vendor utility. Press Enter when the
reporter asks to enter recovery. After the query, unplug the USB cable and
reconnect normally with the wheel released. Press Enter once the keyboard
settles. If recovery does not appear, finish the prompts and share that result.
The tool requests recovery and sends only identity and checksum queries once
the bootloader appears. It never erases or programs firmware. The report
records whether the same stock USB descriptors reappear and excludes serial
numbers, paths, arbitrary device strings and raw HID data.

Review `s75-recovery-report.json`, then paste it into your existing diagnostics
issue as a code block. Add the purchase link or model code from the outside
label or box if available. Leave out serial numbers. Say whether the stock
screen and typing worked after reconnecting. Leave the PCB revision unknown
if it cannot be established from those details.

## Hardware acceptance still needed

An initial descriptor report helps identify the device; it does not prove that a
firmware image is safe for that board. Before opening installer admission, the
release owner must validate the exact board/revision and stock firmware, recovery
entry and successful return, USB typing, matrix and wheel, screen dimensions and
colors, settings persistence, Bluetooth pairing and wake, selector routing, and
charging/unplug indicators. Preserve settings and recovery evidence for each
candidate. The owner can submit results asynchronously. The maintainer must
review the stock recovery evidence before sending a candidate for hardware
testing.
