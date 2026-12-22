# F75 Studio action deck design

Open the [hosted action deck simulator](https://aula-action-deck-simulator.ekbosley.workers.dev/) in a browser. Studio also links to the same simulator from **Firmware and simulator**. All activity in this specimen is simulated. Studio and the keyboard are represented side by side so an assignment, selection or update from the computer is visible in both places.

## Foundations

The desktop shell extends the settings window in [Studio](../ui/hardware.html). Use its system typography, blue selection, light and dark appearance, restrained borders and visible focus. [Tokens](../ui/simulator/tokens.css) define semantic colors, spacing and control sizes for this surface. The simulator gives the existing companion sprites a lavender and rose scene. The action tiles inherit this palette and let each shortcut choose its own color and icon. Keep text and a visible outline or status word whenever color carries information.

Select a tile to edit its action, label, icon or color. Drag or use the move buttons to reorder tiles. Pages and companion choices save in browser storage. The 320 × 480 AULA L99 touchscreen specimen shows 12 slots in a three-column grid. Tap selects a tile in Customize and runs it in Try actions. The 135 × 240 S75 Pro has six slots in two columns. Turn the wheel to select, press to run and use the same selection outline. Native keyboard events provide equivalent input in the browser specimen. Scale the sample view on narrow browser windows. Device input, geometry and action capacity in production come from the active model profile.

## Connection behavior

- USB opens the deck and enables customization. A confirmed wired L99 in Studio switches the preview to USB setup.
- Bluetooth opens the animated companion home with quick actions. Onboard controls and media keys stay available. Studio-only shortcuts show USB only.
- Offline keeps the companion and onboard controls. The public page simulates each mode. Physical L99 Bluetooth action delivery still needs hardware validation.

## Actions and feedback

| State | Studio | Onboard |
| --- | --- | --- |
| Ready | Show the action and latest confirmed value. | Show a short title and the same value where it fits. |
| Pending | Show Running while waiting for the acknowledgement. | Show Wait and ignore a repeated request for the same action. |
| Success | Show the resulting value or Done. | Show the same result or Done. |
| Error | Show Failed and leave the action available to retry. | Show Retry. |
| Unavailable | Explain the missing connection, permission or capability. | Show a short reason such as Offline. Keep local actions available. |

Selection and execution have independent states. Editing or focusing a slot selects it without executing the action. The desktop can update a state directly, such as muting the microphone. The keyboard shows that update in the tile. For an action requested by the keyboard, show success after the computer confirms the result. Preserve the last confirmed value across timeouts, and avoid replaying an earlier action on reconnect.

Use stable action IDs and adapt labels to the available pixels. Example host launch actions are `open-calendar` (Open Calendar), `open-calculator` (Open Calculator), and `open-notes` (Open Notes). The specimen also illustrates media, microphone, profile and onboard controls. Expose an action in the real catalog when its capability is implemented on the selected model and host. A computer action must be explicitly assigned. Showing a preview or changing an assignment never runs it.

The specimen and Studio share the [onboard panel tokens](../ui/simulator/panel-tokens.css). The deployed Studio CSS owns the desktop appearance.

## L99 capabilities and evidence

| Area | Studio design | Hardware work |
| --- | --- | --- |
| Input and device modes | Touch tiles on L99, wheel navigation on S75 Pro, shared focus and status patterns. | Identify the L99 display revision and observe touch, wired input, receiver behavior and Bluetooth on the physical unit. |
| Keyboard settings | Reuse Studio's key mapping, Fn layers, macros, lighting and power controls. | Map the L99 settings transport, read back changes and check which features each connection exposes. |
| Display | Reuse screen appearance and brightness controls. Provide space for media, battery, connection and telemetry. | Verify the L99 display transport, media format, storage and state readback on the exact revision. |
| Computer actions | Assign stable action IDs. Show a pending state, then use the matching host result. Keep local controls available offline. | Capture the device's touch reports and verify a request and reply across disconnect, sleep and reconnect. |
| Recovery | Keep firmware admission tied to the identified model and image. | Verify the keyboard and display recovery paths separately. The vendor publishes distinct update packages. |

The current Studio preview has two pages, 12 L99 slots, six S75 Pro slots and
local brightness and page-switch actions. On macOS it can request Calendar, Calculator and
Notes through Studio. The firmware needs its own capability and transport
validation before those assignments can be sent to a real keyboard.
