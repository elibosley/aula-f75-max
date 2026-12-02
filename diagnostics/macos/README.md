# S75 Pro macOS no-flash recovery check

This check requests the same recovery mode as the AULA updater. It records
the feature report handed to macOS, the IOKit return code, and USB attachment
and removal events. If the factory bootloader appears, it queries its identity
and the installed firmware checksum. The check keeps the case closed and uses
no firmware image, erase command, or programming command.

1. Extract the ZIP and open Terminal in the extracted folder.
2. Close Studio. Connect only one S75 Pro directly by USB with wired mode
   selected. If macOS asks to allow the USB accessory, allow it. Use your Mac’s
   keyboard or a second keyboard for the prompts.
3. Run the check.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install hidapi==0.15.0
   .venv/bin/python capture_macos.py
   ```

4. When asked, unplug the USB cable and reconnect with the wheel released.
   Check whether typing, lights and the screen work again.
5. Review `s75-recovery-report-mac.json`. Post the JSON and your observations in
   [issue #12](https://github.com/elibosley/aula-f75-max/issues/12). Use the
   `--output` flag with a fresh filename for a repeat run.

The report records only the fixed recovery request, USB IDs for this vendor,
timestamps, limited descriptors and bootloader replies. The IOKit return code
is the host API result. A wire capture is still needed to see raw USB packets
and bus-level acknowledgement. This check requires no system security changes.
