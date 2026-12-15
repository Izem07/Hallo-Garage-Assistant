<p align="center"><img src="web/icon-192.png" width="96" alt="Halo"></p>

<h1 align="center">Halo</h1>
<p align="center"><b>Smart home automation for the garage.</b><br>
A Raspberry Pi + CC1101 that becomes a real Chamberlain Security+ 1.0 remote, with an iOS-style app, built-in Apple Home, Google Home, built-in Setup Guide &amp; Automations, and local Zigbee2MQTT / Wyze sensor ground truth.</p>

---

Halo drives Chamberlain, LiftMaster and Craftsman openers that use **Security+ 1.0** rolling codes. No relay wired into the opener: Halo pairs as a new remote, the same way a handheld one does.

## Opener Compatibility (Learn Button Color)

Check the color of the **Learn** button on your ceiling motor before buying hardware:

| Learn Button Color | Years | Protocol &amp; Frequency | Halo Support | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Purple** | 2005–2014 | Security+ 1.0 · **315 MHz** | **Supported** | Recommended default. Native 315 MHz CC1101. |
| **Red / Orange** | 1997–2005 | Security+ 1.0 · **390 MHz** | **Supported** | Select Red/Orange in **Device → Remote &amp; RF** (tunes CC1101 to 390 MHz; 390/433 MHz antenna gives best range). |
| **Yellow** | 2011–present | Security+ 2.0 · Tri-band (310/315/390 MHz) | **Not supported** | Uses encrypted Security+ 2.0 packets; cannot be emulated by simple 315 MHz CC1101 replay. Use a Security+ 2.0 bridge (e.g. ratgdo). |
| **Green** | 1993–1997 | Billion Code · 390 MHz | **Not supported** | Legacy fixed-frame protocol, different from Security+ 1.0. |

## Prerequisites

* **Raspberry Pi** with Raspberry Pi OS (Bookworm 64-bit Lite or Desktop recommended), flashed with **Raspberry Pi Imager** with SSH and Wi-Fi configured.
* **Optional (for sensors):** Docker + Mosquitto MQTT broker + **Zigbee2MQTT** (with a ZigStar Stick Pro `ZBStick-P`) or `wyzesense2mqtt`.
* **Optional (for away-from-home &amp; Push notifications):** **Tailscale** (free personal plan) for encrypted remote access and HTTPS certificates.
* **Optional (for voice / smart home):** Apple Home (built-in via `HAP-python`, or Homebridge) and/or Home Assistant / Google Home.

## Highlights

* **Real virtual remote.** Generates valid Security+ 1.0 rolling codes and transmits them from the CC1101's hardware FIFO, so Linux scheduling jitter never touches the waveform.
* **The Halo app.** An iOS-style web app you add to your Home Screen: a live door view, Apple Home–style accessory tiles, an activity feed and a full device admin page (pairing, rolling-code resync, RF test, new remote ID). It follows the system light/dark setting and becomes an iPad-style sidebar layout on wide screens.
* **Instant.** Every tap changes the screen immediately (measured at 1-4 ms). The command goes to the Pi in the background, and if it fails the change is undone with a clear message.
* **Live, not polled.** The server pushes state over Server-Sent Events only when something changes. The app is idle while nothing happens and disconnects when it is in the background.
* **Courtesy light.** One tap presses the opener's light button (remote button 1). Halo can't see the light, so it shows **Possibly on**, with Chamberlain's 4.5-minute auto-off as a countdown.
* **Door alerts.** Notifications when the garage door opens, closes or is left open, with a Close button. No Apple home hub needed.
* **Local-first.** Door, light, sensor and HomeKit all run on your LAN. Losing the internet or Tailscale never stops the garage, and Halo reconnects within seconds when the network blips.
* **Ground-truth sensing.** A Wyze Sense v2 contact sensor over MQTT (or any integration that POSTs to `/api/sensor`) overrides the simulated door position.
* **Is the car home?** Two ceiling distance sensors measure what's parked below. A car is tall **and** wide, so a tall person is never mistaken for one. A Wyze motion sensor can give an estimate instead. Either way, you can correct it with a tap.
* **Auto-close.** Closes the door after it's been left open, but only when the contact sensor confirms it's open, after a warning with **Keep Open**, and not while someone's moving in the garage.
* **Sensors & bridge.** Pair Wyze sensors and choose what each one does from the app. If the USB bridge drops or is replugged, Halo reconnects it automatically.
* **Real sign-in &amp; Passkeys.** The Pi checks a 4-digit or 6-digit PIN (or native **WebAuthn Passkey** — Face ID, Touch ID, security key) before anyone can use Halo. Admin has full control; an optional Guest PIN allows only the door, the light and live status. PINs are stored as salted hashes, and repeated wrong PINs lock sign-in for a while.

### Passkeys (Face ID / Touch ID) over HTTPS &amp; Reverse Proxy
Halo supports native WebAuthn Passkeys for Admin sign-in (with your 6-digit PIN always available as a fallback). Because browsers require a secure HTTPS origin for Passkeys:
1. Ensure `webauthn>=2.1.0` is installed (`pip3 install -r requirements.txt --break-system-packages`).
2. Access Halo over **HTTPS** — either via Tailscale HTTPS (`https://<pi-hostname>.<tailnet>.ts.net:8443`) or your own HTTPS reverse proxy (e.g. Caddy / nginx) with a custom domain.
3. If using a reverse proxy with a custom domain, set `"public_domain": "garage.example.com"` in `remote_config.json` and ensure your proxy forwards `Host` and `X-Forwarded-Proto: https` headers so Halo verifies the WebAuthn origin and sets `Secure` session cookies properly.
4. Sign in as Admin, open **Device → Account → Passkeys**, and tap **Add Passkey for This Device**.
* **Remote lock.** While it is on, every door command is refused, including from HomeKit.
* **Apple Home & Siri.** Bundled Homebridge plugin exposes the door and the light.

## Architecture

```mermaid
flowchart TD
    subgraph UI ["Clients"]
        App["Halo app (Safari / Home Screen)"]
        iOS["Apple Home / Siri"]
        CLI["garage_door.py CLI"]
    end

    subgraph Pi ["Raspberry Pi 3B+"]
        Halo["Halo server<br/>web_server.py :8080"]
        HB["Homebridge<br/>homebridge-chamberlain-cc1101"]
        MQTT["Mosquitto :1883"]
        W2M["wyzesense2mqtt"]
        CC["TI CC1101 on SPI0<br/>315.00 MHz"]
    end

    Opener["Chamberlain opener<br/>(purple Learn button)"]
    Sensor["Wyze Sense v2 contact sensor"]

    App <-->|REST + SSE /api/events| Halo
    iOS <-->|HAP| HB
    HB <-->|REST + garage_state.json| Halo
    CLI --> CC
    Halo -->|SPI FIFO| CC -->|Security+ 1.0 RF| Opener
    Sensor -->|RF| W2M -->|MQTT| MQTT --> Halo
```

---

## Hardware

1. **Raspberry Pi 3B+** (or Pi 4 / Pi Zero 2 W / any 40-pin Pi running Raspberry Pi OS).
2. **microSD card** (16 GB+ A1/Application Class recommended) and a **5 V 2.5 A+ Raspberry Pi power supply**.
3. **TI CC1101** sub-1 GHz module (**315 MHz** version for Purple Learn buttons, or **390/433 MHz** for Red/Orange) with an **SMA antenna** tuned to the matching band.
   > [!WARNING]
   > **Check the module frequency &amp; pinout!** Many inexpensive CC1101 boards online are **433 MHz** (which have poor range at 315 MHz) and use varying header layouts. Verify the crystal/silkscreen says 315 MHz and check the pin labels on your specific PCB before wiring. Adding an external 315 MHz SMA whip antenna dramatically improves range over tiny PCB/coil antennas.
4. *(Recommended)* **Local ground-truth sensors:**
   * **Modern Zigbee2MQTT option:** **ZigStar Stick Pro (`ZBStick-P`)** USB coordinator + an affordable Zigbee contact sensor (e.g. Tuya/Aqara door sensor) + optional **SONOFF SNZB-06P** (24 GHz mmWave Zigbee Human Presence Sensor).
   * **Legacy Wyze option:** **Wyze Sense v1 USB bridge (`WHSB1`)** + **Wyze Sense v2** contact/motion sensors *(note: the WHSB1 bridge is discontinued and can only be sourced secondhand; Zigbee2MQTT is recommended for new builds)*.
5. **6–7 female-to-female jumper wires** and an optional **3D-printed Raspberry Pi + CC1101 enclosure** (if your case has an SMA lid, mount the CC1101 SMA bulkhead cleanly through the lid away from the Pi's Wi-Fi antenna).

> [!CAUTION]
> **3.3 V only.** Connecting the CC1101's VCC to 5 V destroys it.

```text
   CC1101 Module (verify labels on your PCB)        Raspberry Pi 40-Pin Header
   ┌──────────────────┐                             ┌────────────────────────┐
   │ VCC (3.3V only!) │ ──────────────────────────► │ Pin 1  (3.3V Power)    │
   │ GND              │ ──────────────────────────► │ Pin 6  (GND)           │
   │ MOSI / SI        │ ──────────────────────────► │ Pin 19 (GPIO 10 MOSI)  │
   │ MISO / SO        │ ──────────────────────────► │ Pin 21 (GPIO 9  MISO)  │
   │ SCK  / SCLK      │ ──────────────────────────► │ Pin 23 (GPIO 11 SCLK)  │
   │ CSN  / CS        │ ──────────────────────────► │ Pin 24 (GPIO 8  CE0)   │
   │ GDO0 (optional)  │ ──────────────────────────► │ Pin 18 (GPIO 24)       │
   └──────────────────┘                             └────────────────────────┘
```

| CC1101 | Raspberry Pi | Header pin | Notes |
| :--- | :--- | :--- | :--- |
| **VCC** | 3.3 V | **1** (or 17) | 3.3 V only |
| **GND** | Ground | **6** (or 9, 14, 20, 25) | |
| **CSN** | GPIO 8 (SPI0 CE0) | **24** | Chip select |
| **SCK** | GPIO 11 (SPI0 SCLK) | **23** | Clock |
| **MOSI** | GPIO 10 (SPI0 MOSI) | **19** | |
| **MISO** | GPIO 9 (SPI0 MISO) | **21** | |
| *GDO0* | *GPIO 24* | *18* | *Only for `--mode async`* |
| *GDO2* | — | — | *Not connected* |

---

## Install

```bash
# 1. Enable SPI: Interface Options → SPI → Enable, then reboot
sudo raspi-config
ls -l /dev/spidev0.*          # expect /dev/spidev0.0 /dev/spidev0.1

# 2. Get Halo
cd ~
git clone https://github.com/Izem07/Hallo-Garage-Assistant.git
cd Hallo-Garage-Assistant
sudo apt update
sudo apt install -y python3-pip python3-spidev python3-paho-mqtt mosquitto-clients
pip3 install -r requirements.txt --break-system-packages
# (Optional) remote_config.json is auto-generated with a unique remote ID on first run,
# or you can copy remote_config.example.json if you want to customize settings upfront:
cp remote_config.example.json remote_config.json

# 3. Check the radio
python3 garage_door.py status
```

```text
============================================================
 Halo - Security+ 1.0 (Purple Button 315MHz)
============================================================
Remote Fixed ID   : 0x25BAC093
Rolling Counter   : 1000
CC1101 Hardware   : CONNECTED
Chip Version      : 0x14 (Valid CC1101 silicon)
Radio State       : 0x01 (0x01 = IDLE)
============================================================
```

You can run the same check from the app at any time: **Device → Radio → Check Radio Now**. It reads the CC1101 over SPI without changing anything, and reports plainly:

| Check | Healthy | If not |
| :--- | :--- | :--- |
| SPI connection | Chip is answering | Reads all 0x00 or 0xFF: check 3.3 V, GND and the four SPI wires |
| Chip identity | Part 0x00, version 0x14 (or 0x04 on older chips) | Not a recognised CC1101 |
| Frequency | Tuned to 315.000 MHz | Shows what it's tuned to, e.g. 433.920 MHz |
| State | Idle (or transmitting during a press) | Shows the stuck state, e.g. *Receive overflow*; restart Halo |

Halo also runs this check every time it starts.

**"Connected" means verified.** At startup Halo reads back the settings it wrote to the chip; that only matches if power, ground, all four SPI wires and the chip are good. Every press then checks the chip really took the 50-byte burst and sent all of it. If anything fails, the app shows **Radio problem** with the reason, and the door isn't shown as moving when nothing was sent.

---

## The Halo App

```bash
python3 garage_door.py web --port 8080
```

Open `http://<PI_IP>:8080` on any phone, tablet or computer on your network. With no CC1101 attached (for example on a laptop), Halo runs in **simulation mode** so you can try the app safely; the status pill in the top right shows **Simulation**.

| Tab | What's there |
| :--- | :--- |
| **Home** | Door state and position, one-tap Open/Close, Light / Remote Lock / Contact / Car tiles, recent events |
| **Activity** | Last 20 events grouped by day, with source and result. **Clear** removes them all |
| **Device** | Remote ID and rolling code, a **radio health check** (Check Radio Now), CC1101 registers, door and motion sensor battery and signal, pairing guides, rolling-code resync, RF test, new remote ID, appearance |

**Add to iPhone Home Screen:** open the URL in Safari → **Share** → **Add to Home Screen**. Halo then launches full screen with its own icon, like a native app.

**Changing the icon:** replace the images in `web/` (or run `python tools/make_icons.py web`). Halo tags every icon link with a fingerprint of the images, so phones can't keep showing a cached old icon. iOS never updates an icon that's already on the Home Screen, though: **delete the old Halo icon and add it again**. If it still looks old, clear Safari's data for the Pi (Settings > Safari > Advanced > Website Data) first.

### Signing in

The first time you open Halo it asks you to **choose a 6-digit Admin PIN** on Halo's keypad, entered twice. Sign-in uses the same keypad and submits as soon as the 6th digit is in. A PIN set before 6-digit PINs still works: the keypad shows an **OK** key for it until you change it. Do this right after installing or updating: until a PIN is set, whoever opens Halo first chooses it. After that, every request is checked by the Pi, not the page:

* **Admin** can do everything. **Guest** (off until you set a Guest PIN in **Settings > Account > Guest Access**) can open and close the door, use the light, tap Keep Open, see live status, and turn on Halo notifications and pick the theme on their own device (Settings shows only those for them). **Allow Guest Without a PIN** (same screen) lets anyone who can open Halo sign in as Guest with one tap. Only use it if you trust everyone on your Wi-Fi and Tailscale, because Guest can open the door. Guests can't change other settings, pairing or the remote lock, and they don't see the remote's codes.
* Signing in gives the device a session cookie that the page itself can't read. It stays signed in (for up to a year of not being used) until you **Sign Out**. **Sign Out All Devices** ends every session, for example after losing a phone.
* **Changing the Admin PIN** signs out other Admin devices. Setting a new Guest PIN, or turning Guest off, signs out every guest.
* After **5 wrong PINs** sign-in pauses for 30 s, then 1, 2, 4... up to 15 minutes, per device address.
* PINs are stored only as salted PBKDF2-SHA256 hashes in `halo_auth.json` (owner-only, never committed). Use the **https** address when you can, so the PIN isn't sent in plain text over Wi-Fi.

**What doesn't need a sign-in:**

* **Programs on the Pi itself**, such as Homebridge or a script calling `http://127.0.0.1:8080`. Requests that come through a proxy (with `X-Forwarded-For` and similar headers) don't count as local.
* **Alert buttons.** **Close Door** and **Keep Open** carry a signed command that works for 6 hours, only for that one action, and only once. In **ntfy** the button sends it through ntfy itself (see [Door Alerts](#door-alerts-notifications)), so it works anywhere, without Tailscale. In Halo notifications it goes straight to the Pi.
* **MQTT and the Wyze sensors**, which talk to Halo through the local broker, not the web server.
* **Other devices or programs** (an ESPHome sensor posting to `/api/sensor`, Homebridge on another computer) send the **Integration Token** from **Settings > Account** as the header `Authorization: Bearer <token>`. It works like an Admin sign-in for the API, so keep it private; **Replace Token** cancels the old one.

**Forgot the Admin PIN?** On the Pi:

```bash
sudo systemctl stop halo            # or garage-door, whatever your service is called
cd ~/Hallo-Garage-Assistant      # the Halo folder
python3 web_server.py --reset-auth
sudo systemctl start halo
```

Then open Halo and choose a new PIN. `python3 web_server.py --show-token` prints the Integration Token.

### Configuration (`remote_config.json`)
Halo keeps the rolling code in this file. Optional keys:

| Key | Default | Purpose |
| :--- | :--- | :--- |
| `repeats_per_press` | `8` | Bursts per button press |
| `sensor_mac` | — | Door contact sensor MAC. When set, only this sensor can change the door state |
| `car_sensor_mac` | — | Motion sensor MAC used for car presence |
| `clock_24h` | `false` | 24-hour time in the app and alerts (set from the app) |
| `timezone` | `America/New_York` | Time zone for the app, activity and alerts (any IANA name; set from the app) |
| `auto_close.enabled` / `minutes` | off / `10` | Close the door if left open (set from the app) |
| `bridge.watchdog` / `container` | on / `wyzesense2mqtt` | Wyze bridge auto-reconnect |
| `notifications.*` | off | Door alerts: `enabled`, `server`, `topic`, `left_open_minutes`, `on_open`, `on_close` (set from the app) |
| `sensor_name` / `car_sensor_name` | `Garage Door Sensor` / `Car Bay Motion` | Friendly names shown in the app and activity log (rename in **Device → Name**) |
| `car_detection.before_open_sec` / `after_close_sec` | `120` / `120` | How far before opening and after closing Halo looks for motion |
| `distance_sensor.enabled` | off | Car height & width sensors (set from the app) |
| `distance_sensor.sensors` | front: GPIO 17/27 at 0 cm, back: GPIO 22/23 at 120 cm | Each sensor's `id`, `driver` (`hcsr04`, `api` or `grid`), pins, position `x_cm`/`y_cm`, and calibrated `floor_cm` |
| `distance_sensor.min_height_cm` / `min_width_cm` / `stable_seconds` | `50` / `100` / `20` | What counts as a car, and how long it must hold steady |
| `mqtt.enabled` / `broker` / `port` | `true` / `127.0.0.1` / `1883` | Local MQTT broker (use a LAN IP, never a Tailscale address) |
| `mqtt.topic` | `wyzesense2mqtt/#` | Wyze sensor topic |
| `mqtt.base_topic` | `halo/garage` | Prefix for Halo's state and command topics |
| `mqtt.username` / `password` | — | Broker login, if your broker requires one |

### Run on boot (systemd)

Halo listens on every interface from the moment it starts, so it doesn't wait for Wi-Fi or the internet at boot. It works the moment the LAN is up.

```bash
sudo tee /etc/systemd/system/halo.service > /dev/null << EOF
[Unit]
Description=Halo smart garage
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$HOME/Hallo-Garage-Assistant
ExecStart=/usr/bin/python3 garage_door.py web --port 8080
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now halo.service
```

> Upgrading from the old `garage-door.service`? Run `sudo systemctl disable --now garage-door.service` first so both don't try to bind port 8080. Note: `After=network-online.target` avoids blocking boot if Mosquitto runs in Docker rather than as a host systemd unit.

### Updating Halo
Copy the new files onto the Pi (e.g. `git pull`). **Halo restarts itself**:
1. It notices its code changed and waits until the copy has finished.
2. It checks the new code compiles. If it doesn't, Halo keeps running the old version and shows the error in the app.
3. It waits until the door isn't moving and the radio isn't transmitting, then restarts in place.

Open apps reconnect within a second and load the new page by themselves.

To turn self-restart off, set `"auto_restart_on_update": false` in `remote_config.json`.

### Two copies of Halo / Halo keeps restarting
If **Device > System** shows **Halo Restarts** climbing and an uptime of a few seconds, two things on the Pi are starting Halo, for example both `garage-door.service` and `halo.service`, or a service plus a cron job or a startup script. Older versions then fought over the port, the GPIO pins and the radio: each start reset the CC1101 and took the pins, which showed up as "GPIO busy" and a radio that seemed connected but didn't work.

**Halo now allows only one copy.** The first holds a lock (`halo.lock`). Any other copy **waits** without touching the radio, pins or port, and only takes over if the first one stops. The Home screen then shows a banner naming both and the command to remove the extra one. To check and fix it yourself:
```bash
pgrep -af "garage_door|web_server"
systemctl list-units --all --type=service | grep -iE "halo|garage"
crontab -l; sudo crontab -l
```
Keep one service and remove the rest, e.g. `sudo systemctl disable --now halo.service`, or delete the Halo line from `crontab -e`.

### "GPIO busy" for the distance sensors
The error message names who holds the pins:
* **Halo itself from before it restarted:** fixed with one `sudo systemctl restart garage-door.service`. Halo also releases leftover pin handles when it starts, and a self-update no longer carries any over.
* **Another copy of Halo:** see *Two copies of Halo* above.
* **Another program:** check with `gpioinfo | grep -E "line +(17|22|23|27):"`.

### "Address already in use" / the app still shows old behaviour
This means another copy of Halo is still running on port 8080 (for example one started by hand with `python3 garage_door.py web`), so the app keeps talking to old code and the new one can't start.

* **Halo fixes this itself:** when it finds an older copy of Halo holding the port, it stops it and takes over. Your service retries every 5 s, so this happens automatically after a `git pull`.
* **If the port is held by something else** (or a copy started with `sudo`), Halo leaves it alone and logs exactly what it is. To see and stop it yourself:
  ```bash
  sudo ss -ltnp 'sport = :8080'
  sudo kill <PID>
  ```
* **Check the right version is running:** `curl -s localhost:8080/api/status | grep -o '"app_build"'` prints `"app_build"`.
* **Service name:** older installs use `garage-door.service`; the README's setup creates `halo.service`. Use whichever `systemctl status` finds.

### The app keeps switching between Live and Offline
The status pill only shows **Reconnecting** after 1.5 s without the live link, and **Offline** after 6 s without any answer, so quick blips don't flash. To see what's happening, open **Device → System**:

* **Halo Uptime keeps resetting / Halo Restarts rising:** Halo itself is restarting. Look for the reason with `journalctl -u garage-door.service -n 50 --no-pager` (or `halo.service`), and check that only one copy is running: `pgrep -af "garage_door|web_server"`.
* **Uptime keeps growing but Connection Drops rise:** the network link is dropping. On a Raspberry Pi this is usually **Wi-Fi power saving**. Check with `iw wlan0 get power_save`. If it says *on*, turn it off:
  ```bash
  sudo iw wlan0 set power_save off
  sudo nmcli connection modify "$(nmcli -t -f NAME connection show --active | head -1)" 802-11-wireless.powersave 2
  ```
  The first line takes effect now; the second keeps it off after reboots.

---

## Pairing

You can also do both of these from **Device → Remote & RF** (or the **Guide** tab) in the app, which walks you through each step.

> [!TIP]
> **Pairing range:** Hold the Pi **1–2 feet** away from the ceiling motor's hanging antenna wire during pairing. Once paired, normal operation works from anywhere in the garage.

### Door (button 0)
1. In **Device → Remote & RF**, select your motor's **Learn button color** (Purple = 315 MHz, Red/Orange = 390 MHz).
2. Press and release the **Learn** button on the ceiling motor. Its LED stays on for 30 s.
3. Within 30 s: `python3 garage_door.py pair` (or tap **Pair Door → Send Pairing Signal** in the app).
4. The opener lights blink when the code is accepted.

> [!NOTE]
> **Closing without a contact sensor:** Because Chamberlain's wireless RF button is a toggle, if you command Halo to "Close" without a contact sensor installed and Halo's tracked door state is out of sync (for example, someone used a wall button), it could **open** the door instead. Adding a contact sensor prevents this.

### Courtesy light (button 1)
The light requires a Chamberlain/LiftMaster **LIGHT + LOCK** multi-function wall console (it cannot be paired from the motor's Learn button):
1. Make sure the door is **closed**.
2. On the wall console, hold **LIGHT**, then also hold **LOCK**.
3. While holding both: `python3 garage_door.py pair-light` (or tap **Pair Light** in the app).
4. Keep holding until the opener lights flash.

---

## Wyze Sensors: Door Contact (Ground Truth) & Car Motion

A Wyze Sense v2 contact sensor reports the real door position, and an optional Wyze Sense motion sensor lets Halo estimate whether the car is in the garage. Both pair to a Wyze v1 USB bridge (`1a86:e024`) on the Pi, and Halo receives them over MQTT. Halo tells the two apart by MAC, so motion can never be mistaken for the door opening.

### Where to put the contact sensor
Put it at the **top of the door**:
* **Sensor body:** on the wall or header just above the door opening, near the top centre or a top corner.
* **Magnet:** on the top edge of the **top door panel**, lined up with the sensor and within about 2 cm when the door is closed.
* The top panel only meets the header when the door is fully down, so the sensor reads **open** if the door stops even a little way up. Up there it's also clear of cars, bikes, water and road salt.
* **Steel door?** If the magnet sticks to the panel and the reading is flaky, put a 3–5 mm plastic or wood spacer under the magnet.
* **Check it before you stick it down:** open and close the door a few times and watch **Device → Contact Sensor** in Halo.
* **If it's ever wrong,** tap the door sensor tile on the Home screen and choose **It's Open** or **It's Closed**. This only corrects what Halo shows: no signal is sent to the opener, no alert goes out, and it doesn't count as a trip for the car. The next real report from the sensor takes over again.
* Garages get cold, and the sensor's coin cell fades faster in winter. Halo shows its battery level.

### Where to put the motion sensor (car presence)
A motion sensor sees **movement and warm bodies**, not a parked car, so it can't simply "see" whether the car is there. Halo works it out from motion around each door cycle instead:

| What happened | Halo concludes |
| :--- | :--- |
| Motion **before** the door opened, none **after** it closed | Someone got in and drove out: **car away** |
| No motion before opening, motion **after** it closed | Someone drove in and got out: **car in the garage** |
| Motion before **and** after, or none at all | Someone walked through: **no change** |

Motion that starts while the door is open and is still going when it closes (the sensor stays "active" while you get out) counts as **after**, so a car driving in is recognized even though the sensor never sends a fresh trigger.

**Test Motion Sensor** (Settings > Sensors & Car) checks that the sensor, the bridge and Halo are talking: tap it and wave at the sensor within 45 s. It can't tell you whether a car is parked; nothing can force a motion sensor to see a car that isn't moving.

It's an estimate, so you can tap **Car** in the app to correct it at any time. For the estimate to work:
* **Mount it at the back of the bay**, about 2 m up on the back wall or the wall beside the car, **facing the driver's door and the path to the house door**.
* **Under the opener on the ceiling works too.** Mount it a little **behind** the opener (on the house side), tilt it down, and **face it away from the garage door, toward the back wall and the house door**. Two things to avoid:
  * **Facing the garage door:** the panels roll back along the ceiling rails right past the opener when the door opens, and sunlight, heat and passing cars come in through the open door. It would trigger on every door movement.
  * **Right next to the opener's light:** the sensor sees heat, and a bulb switching on beside it can set it off.
* **Don't let it see the garage door.** Moving door panels, sunlight and street heat through the open door all cause false triggers.
* Keep it away from heater vents, the water heater and the opener motor.
* If you usually take more than 2 minutes to get in and leave, raise `car_detection.before_open_sec`.

> For a definite answer instead of an estimate, use the [car height & width sensors](#car-height--width-sensors) below. When they're working, Halo uses them and ignores the motion estimate.

### Car height & width sensors
A motion sensor can't measure anything. It only notices movement and body heat. To know whether a car is parked, Halo uses **distance sensors on the ceiling, pointing straight down** at the parking spot:

* Each sensor measures how far away the first thing below it is. **Height = distance to the empty floor - current reading.**
* **A car is tall _and_ wide.** Two sensors about **1.2 m (4 ft) apart along the car** both see something tall at the same time. Halo combines them into an estimated width (the gap between the sensors plus each beam's footprint).
* **A person is narrow** (about 50 cm), so they can only be under one sensor at a time. A 1.75 m person standing under one sensor measures roughly **35 cm wide: not a car**. A parked car measures about **1.5 m tall × 1.8 m wide: car**.
* The reading must hold steady for **20 seconds** before the car status changes, so walking under the sensors never counts.

**Parts (per sensor):** an HC-SR04 ultrasonic module (a few dollars), a 1 kΩ and a 2 kΩ resistor, and jumper wire.

| HC-SR04 pin | "front" sensor | "back" sensor | Notes |
| :--- | :--- | :--- | :--- |
| VCC | 5 V (pin 2) | 5 V (pin 4) | The module needs 5 V |
| Trig | GPIO 17 (pin 11) | GPIO 22 (pin 15) | |
| Echo | GPIO 27 (pin 13) **through a divider** | GPIO 23 (pin 16) **through a divider** | Echo outputs 5 V; the Pi's pins take **3.3 V max** |
| GND | GND (pin 9) | GND (pin 14) | |

**Voltage divider for Echo:** Echo → 1 kΩ → GPIO pin, and GPIO pin → 2 kΩ → GND. That brings the 5 V pulse down to 3.3 V. Skipping it can damage the Pi. These pins don't clash with the CC1101 (SPI on GPIO 8–11, optional GDO0 on GPIO 24).

**Mounting:**
1. Put both sensors on the ceiling over the **centre line of where the car parks**, 1.2 m apart front to back: one over the hood, one over the roof or windshield.
2. Keep them **behind where the open garage door rests** on its rails. The open door would otherwise sit right under them.
3. Point them straight down, with nothing else (shelves, a bike lift) in the beam.

**Setup in the app:** **Device → Car Height & Width Sensors** → turn on **Use Distance Sensors**, then calibrate one or both ways:

* **Calibrate: Car Is Parked**: park where you normally do, with nobody under the sensors, and tap it. **No need to move the car.** Halo learns what "car under the sensors" looks like and counts a car when the readings come back to that.
* **Calibrate: Garage Is Empty**: with the car out, tap it. This also lets Halo show the object's **height**.
* **Both** is the most accurate: Halo then puts the car/no-car line exactly halfway between your floor and your car. Halo refuses a "car parked" calibration if the sensors see about the same as the empty floor.

Then park. You'll see e.g. *Under the Sensors: Car, 1.45 m tall × 1.83 m wide*. If your car is unusually narrow or the sensors are closer together, change **A Car Is Wider Than** (80 cm / 1 m / 1.3 m).

**With only one sensor,** Halo can measure height but not width. The app warns you, and a tall person standing still under it for 20 s could look like a car.

**Other sensors:** anything that can make an HTTP request can feed Halo, such as an ESPHome board or a script for a VL53L1X laser sensor. Set that sensor's `driver` to `api` and send `POST /api/distance {"id": "front", "distance_cm": 182}`. A **multi-zone** sensor such as the VL53L5CX (8×8 grid) can send its whole grid as `{"id": "grid", "zones": [...64 values in cm...]}` with `driver: "grid"`. Halo then counts a car when its roof fills most of the view (more than 60% of the zones), while a person's head and shoulders fill only a small part.

## Sensors: Zigbee2MQTT (Recommended) &amp; Wyze Sense

Halo receives door contact and car/presence sensor reports over a local **Mosquitto MQTT broker** (used by **both** the door contact sensor and any motion/presence sensor).

### 1. Start Mosquitto (required for MQTT sensors)

```bash
sudo docker run -d --name=mosquitto --restart=always --net=host eclipse-mosquitto:latest
```
*(Or install natively on the Pi with `sudo apt install -y mosquitto`.)*

### 2. Option A: Zigbee2MQTT + ZigStar Stick Pro (`ZBStick-P`) *(Recommended)*

Because the Wyze v1 USB bridge (`WHSB1`) is discontinued, **Zigbee2MQTT** with a **ZigStar Stick Pro (`ZBStick-P`)** is the recommended local sensor setup:
* **Door Contact:** Any affordable Zigbee2MQTT door/window sensor (e.g., Tuya `TS0203` or Aqara `MCCGQ11LM`).
* **Car / Human Presence:** **SONOFF SNZB-06P** (24 GHz mmWave Zigbee Human Presence Sensor) — reports continuous `occupancy` and `illumination` over `zigbee2mqtt/#` for reliable car-bay presence and automatic courtesy lighting.
  * *24/7 Placement &amp; Tuning:* Aim the SNZB-06P toward the car bay rather than the moving garage door rails, HVAC vents, or metal reflections. To prevent a missed clear packet from leaving motion stuck `Detected` forever, Halo includes `"motion": {"max_hold_sec": 600}` in `remote_config.json` (auto-clears after 10 minutes without a fresh update; set `0` to disable).

1. Plug in your **ZigStar Stick Pro (`ZBStick-P`)** and run Zigbee2MQTT pointed at `mqtt://127.0.0.1:1883` with base topic `zigbee2mqtt`.
2. In the Halo app, open **Device → Sensors &amp; Car → Add Sensor → Start Pairing** (this enables Zigbee2MQTT `permit_join` for 60 s automatically).
3. Put your contact sensor or **SONOFF SNZB-06P** into pairing mode. When it appears, tap it and assign it as **Garage Door** or **Car (Motion)**.

### 3. Option B: Wyze Sense v1 (`WHSB1`) + `wyzesense2mqtt` *(Legacy)*

```bash
mkdir -p ~/wyzesense-config
```

`~/wyzesense-config/config.yaml`:
```yaml
mqtt_host: 127.0.0.1
mqtt_port: 1883
mqtt_client_id: wyzesense2mqtt
self_topic_root: wyzesense2mqtt
usb_dongle: auto
hass_discovery: true
```

`~/wyzesense-config/sensors.yaml` (replace with the 8-character MAC printed on your own sensors):
```yaml
<DOOR_SENSOR_MAC>:
  name: Garage Door
  sensor_type: switch
<MOTION_SENSOR_MAC>:
  name: Garage Car Bay
  sensor_type: motion
```

The easiest way to tell Halo which sensor is which is from the app (see [Adding sensors](#adding-sensors-from-the-app)). You can also set them in `remote_config.json`:
```json
"sensor_mac": "<DOOR_SENSOR_MAC>",
"car_sensor_mac": "<MOTION_SENSOR_MAC>"
```

Each sensor shows up in the app under a friendly name (**Garage Door Sensor** and **Car Bay Motion** by default). To rename one, tap **Device → Name** (or **Motion Sensor**). The sensor's ID (MAC) is still listed underneath so you can match it to the label on the sensor.

```bash
sudo docker run -d --name=wyzesense2mqtt --restart=unless-stopped --privileged --net=host \
  -v /dev:/dev -v ~/wyzesense-config:/app/config \
  -e MQTT_HOST=127.0.0.1 -e MQTT_PORT=1883 \
  raetha/wyzesense2mqtt:latest
```

Halo understands both the classic `wyzesense2mqtt/<MAC>` topics and the newer `ws2m/sensor/<MAC>` layout.

### Adding sensors from the app
**Device → Sensors** lists every Wyze sensor the bridge knows about, with its type, battery and last report.

* **Add Sensor:** tap **Start Pairing**, then hold the new sensor's reset button with a pin until its light blinks. It appears in the sheet within a few seconds. Tap it and choose **Use for Garage Door** (contact sensors) or **Use for Car** (motion sensors). That's saved to `remote_config.json` for you.
* **Tap any sensor** to change its job, rename it, stop using it, or **Remove from Bridge** (unpairs it).
* Pairing goes through the Wyze bridge (`wyzesense2mqtt/scan` and `/remove` over MQTT), so the MQTT broker and wyzesense2mqtt must be running.

### Bridge auto-reconnect
USB bridges drop off: a loose cable, a power blip, or the Pi renumbering USB devices. Halo watches for this every 15 s and fixes it:

| What Halo sees | What it does |
| :--- | :--- |
| Bridge unplugged | Shows **Unplugged** in the app, then restarts wyzesense2mqtt as soon as it's plugged back in |
| wyzesense2mqtt container stopped | Restarts it |
| Restart doesn't work | Tries again after 30 s, 1, 2, 5, then every 15 min, so a broken bridge isn't hammered |

Sensors are paired inside the bridge itself, so after a reconnect they report again on their own with **no re-pairing**. **Device → Wyze Bridge** shows the status and a **Restart Bridge Now** button, and lets you turn auto-reconnect off.

Halo needs permission to restart the container. Give your user Docker access once, then reboot:
```bash
sudo usermod -aG docker "$USER"
```

Also install this udev rule. It gives the bridge a stable name and restarts wyzesense2mqtt the instant the bridge is plugged in, even if Halo isn't running. `systemd-run --no-block` keeps udev from stalling while Docker restarts:
```bash
sudo bash -c 'cat << "EOF" > /etc/udev/rules.d/99-wyzesense.rules
KERNEL=="hidraw*", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="e024", MODE="0666", SYMLINK+="wyzesense", TAG+="systemd", RUN+="/usr/bin/systemd-run --no-block /usr/bin/docker restart wyzesense2mqtt"
EOF'
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Different container name or no Docker? Set `bridge.container`, or your own `bridge.restart_command` / `bridge.status_command`, in `remote_config.json`.

No Wyze hardware? Any integration can report the door with `POST /api/sensor {"state": "open"}` and motion with `POST /api/motion {"motion": true}`.

---

## Apple Home (Built-In — Easiest)

Halo includes native Apple HomeKit support out of the box (`HAP-python` is already listed in `requirements.txt`), so you don't need Homebridge unless you already run it:

1. Open the **Automations** tab (or **Device → Smart Home**) in Halo and turn on **Built-in Apple Home**.
2. In the Apple **Home** app: **+ → Add Accessory → More Options**, pick **Halo**, and enter the setup code shown in Halo.
3. Halo appears as a native bridge with the **Garage Door** and **Garage Light** switch.
4. *(Away from home)* Apple Home requires an Apple TV or HomePod on your home network, or you can use the Halo app over Tailscale.

## Apple Home via Homebridge (Optional)

If you already run Homebridge, the bundled plugin lives in `homebridge-chamberlain-cc1101/`. (Turn off Built-in Apple Home if using Homebridge so the door doesn't appear twice.)

**Standard / bare-metal Homebridge install:**
```bash
cd ~/Hallo-Garage-Assistant/homebridge-chamberlain-cc1101
sudo npm install -g .
sudo systemctl restart homebridge
```

**Docker Homebridge install:**
Copy `homebridge-chamberlain-cc1101/` into your Homebridge config/data directory (e.g. `/path/to/homebridge/homebridge-chamberlain-cc1101`), then install it inside your container:
```bash
sudo docker exec -w /homebridge <homebridge-container> npm install /homebridge/homebridge-chamberlain-cc1101
sudo docker restart <homebridge-container>
```

Add to `"accessories"` in Homebridge's `config.json` (or use the plugin's settings page in the Homebridge UI):
```json
{
  "accessory": "ChamberlainCC1101",
  "name": "Garage Door",
  "apiUrl": "http://127.0.0.1:8080",
  "lightName": "Garage Light"
}
```

`127.0.0.1` works when Homebridge's container uses host networking (`--net=host`). Otherwise use the Pi's home-network IP.

**Sign-in:** with host networking (or Homebridge installed directly on the Pi), Halo sees Homebridge as a program on the Pi and needs nothing more. If Homebridge's log says *Halo refused the connection*, Homebridge is in a separate container network or on another computer: copy the token from **Halo > Settings > Account > Integration Token** into the plugin's **Integration Token** setting (`"token": "..."` in `config.json`). **Copy Homebridge Settings** on that screen copies the whole accessory block, token included, ready to paste into Homebridge's Config. Halo also counts every address of the Pi (LAN, Tailscale, Docker) as local, so a Homebridge on the Pi works whichever of its addresses `apiUrl` uses. Use `http://127.0.0.1:8080` anyway, so Homebridge never depends on Tailscale. If Home shows **No Response** when you tap the door, Homebridge's log says what Halo answered.

What you get in Apple Home:

* **Garage Door**, which follows Halo live. Halo pushes every change to the plugin instantly (with polling every 3 s as a fallback if that connection drops). A door opened by the wall button or a handheld remote shows up in Home within about a second, as soon as the contact sensor reports it.
* **Garage Light**, a button-style switch. Tap it and Halo presses the opener's light button; the switch flips back off by itself. Halo can't see the light, so there's no on/off state to get wrong. "Hey Siri, turn on Garage Light" works, and "turn off" presses the same button.
* Open and close are explicit, so "open" never closes an already-open door. If Halo's remote lock is on, Home shows an error and snaps back instead of pretending the door moved.
* Halo is the only thing that writes `garage_state.json`; the plugin just follows Halo.
* Siri: *"Hey Siri, open the garage door"*, *"Is the garage door closed?"*, *"Turn on Garage Light."*

> **Upgrading from plugin 1.x:** the light used to be a lightbulb called "Garage Door Light". It's now a switch called "Garage Light", so re-add it to any scenes or automations that used the old one.

**Notifications:** Apple Home only sends accessory notifications through a home hub (Apple TV or HomePod). Without one, use Halo's own [door alerts](#door-alerts-notifications) instead.
* Away from home: an Apple Home hub, or the Halo app over Tailscale. See [Local-first](#local-first-no-internet-or-tailscale-required).

---

## Smart Home (Settings > Smart Home)

### Who can reach Halo
**Only your home network and Tailscale.** Halo refuses everything else before it even shows the sign-in page: the open internet, and public tunnels such as Tailscale Funnel or Cloudflare Tunnel (Halo spots them by the headers they add). Away from home, turn Tailscale on and open Halo as usual. Don't forward a router port to the Pi or put Halo behind a public tunnel: it won't answer there.

The ntfy alert buttons still work anywhere, because they never reach the Pi from outside: **Close Door** and **Keep Open** go through ntfy, are signed, expire, and can only close the door or keep it open, never open it.

### Automations &amp; Google Home
Use the dedicated **Automations** tab in Halo to manage Built-in Apple Home, Google Home setup, and Halo's own rules:
* **Google Home (Local, No Subscription):**
  * **Matterbridge (MQTT-to-Matter):** Bridge Halo's local MQTT topics (`halo/garage/door/set`, `halo/garage/light/set`, `halo/garage/door/state`) into Matter and scan the QR code in the Google Home app.
  * **Home Assistant:** Add Home Assistant's MQTT integration (`127.0.0.1:1883`) — Halo auto-discovers as **Halo Garage** — and link Home Assistant to Google Home.
  * **Homebridge:** Install `homebridge-gsh` alongside `homebridge-chamberlain-cc1101`.
* **Interactive Setup Guide &amp; Readiness:** On first sign-in, Halo walks you through your live customizations and a Setup Readiness Checklist (with a **Skip** button and a **Show Setup Guide** replay button on the Sign-In screen and **Guide** tab). Admins can also export or reset customizations in **Device → Date, Time &amp; Appearance**.
* **Halo Rules:** **When** (a time of day, the door opens or closes, the car arrives or leaves), **only if** (the door is open or closed, the car is home or away), **do** (close the door, press the light, turn the remote lock on or off, send an alert). Examples: close the door at 22:00 if it's open; turn the remote lock on when the car leaves.
* Automations **never open the door**, and **Close the door** only runs when the contact sensor confirms the door is open.

## Home Assistant

Halo announces itself to Home Assistant over MQTT (MQTT discovery), so there's nothing to install on the Halo side. Home Assistant adds one device, **Halo Garage**, with:

| Entity | Type | What it does |
| :--- | :--- | :--- |
| Halo Garage Door | Garage door (cover) | Open / close, and shows opening / closing / open / closed |
| Halo Garage Light | Button | Presses the opener's light button (Halo can't see the light, so it's a press, not on/off) |
| Halo Garage Remote Lock | Switch | Turns Halo's remote lock on and off |
| Halo Garage Car | Presence sensor | Car in the garage or away |
| Halo Garage Motion | Motion sensor | The car bay motion sensor |

Your Wyze sensors show up too, because `wyzesense2mqtt` announces them the same way.

**Set up** (Home Assistant in Docker on the Pi, next to the broker):

```bash
sudo docker run -d --name homeassistant --restart=unless-stopped --net=host   -v ~/homeassistant:/config -e TZ=America/New_York   ghcr.io/home-assistant/home-assistant:stable
```

Open `http://<pi-ip>:8123`, create your account, then **Settings > Devices & services > Add integration > MQTT**, broker `127.0.0.1`, port `1883`. **Halo Garage** appears within a few seconds.

* **From anywhere without Tailscale** (skip this to keep everything Tailscale-only): turn on **Home Assistant Cloud** (Nabu Casa, paid) in Home Assistant's settings. The Home Assistant app then works on mobile data. This puts your garage door on the internet behind your Home Assistant login: turn on two-step login (multi-factor authentication) for your Home Assistant user.
* **Apple Home:** Home Assistant's **HomeKit Bridge** integration can share Halo Garage with Apple Home, instead of Homebridge. Use one of the two, not both, or the door shows up twice. Apple Home away from home still needs an Apple TV or HomePod.
* The Pi 3B+ has 1 GB of memory. Home Assistant needs a few hundred MB, so if memory runs short, drop Homebridge in favour of the HomeKit Bridge.

---

## Auto-Close

Halo can close the garage door if it's been left open. Turn it on in **Device → Auto-Close** and pick 5, 10, 15, 30 or 60 minutes.

The opener's remote is a toggle: the same press opens a closed door. So auto-close has strict rules:

* **It only closes when the contact sensor confirms the door is open.** If Halo can't confirm it, it waits and tells you why. It never acts on a guess.
* **It warns you first.** A minute before closing, the Home screen shows **Closing in 0:59 · Keep Open**, and if [door alerts](#door-alerts-notifications) are on you get a notification with a **Keep Open** button. Keep Open lasts until the door next closes.
* **It waits while someone's in the garage.** If the car motion sensor saw movement in the last 2 minutes, it holds off and checks again a minute later.
* **It tries once.** If the door is still open shortly after (for example, the safety sensors saw something and the opener reversed), you get a **Garage Door Did Not Close** alert and Halo doesn't try again until the next time the door opens.
* It works even with the remote lock on, because closing is the safe direction.

> ⚠️ Closing a door nobody is watching is only safe with working **safety sensors** (the photo-eyes near the floor). Test them before relying on auto-close: block the beam while the door is closing and it must reverse.

---

## Door Alerts (Notifications)

Halo can notify you when the door opens, closes, or is left open via **Halo Web Push**, **ntfy**, and **Home Assistant Critical Alerts** (with automatic retry backoff and bounce debouncing).

* **Apple Home Notifications:** You can also enable **Status &amp; Notifications → Activity Notifications** on the Garage Door accessory in the Apple **Home** app. Note that Apple Home requires an **Apple TV** or **HomePod** Home Hub for dependable remote/away notifications; combining Apple Home with Halo's own alerts gives reliable coverage everywhere.

Halo can notify your phone when the **garage door** opens, closes, or is left open. Only the door sends alerts: the light, motion sensor and car never do. Alerts go through the free **ntfy** app, so no Apple home hub is needed.

1. Install **ntfy** on your iPhone (App Store) and allow notifications.
2. In Halo, go to **Device → Door Alerts** and turn on **Notify Me**. Halo creates a private, hard-to-guess topic name such as `halo-5d887f447e0c0a1b`.
3. Tap **ntfy Topic** to copy it. In ntfy, tap **+**, paste the topic, and subscribe.
4. Tap **Send Test Notification** in Halo.

| Alert | When |
| :--- | :--- |
| **Garage Door Opened** | *The garage door was opened at 7:42 PM using the Halo app.* (Also Apple Home, an MQTT command, or a handheld remote or the wall button, as seen by the contact sensor.) |
| **Garage Door Closed** | *The garage door was closed at 7:55 PM. It was open for 13 minutes.* |
| **Garage Door Left Open** | *The garage door has been open since 7:42 PM (10 minutes). Select Close Door to close it.* Sent after 5, 10 or 30 minutes (your choice), up to 3 times. The **Close Door** button works anywhere, without Tailscale: see below. |
| **Garage Door Closing Soon** | *The garage door will close automatically in 60 seconds. Select Keep Open to leave it open.* (Auto-close only) |

**ntfy buttons without Tailscale.** Your phone never talks to the Pi for these. Tapping **Close Door** or **Keep Open** posts a short signed command to a second ntfy topic, `<your topic>-cmd`. Halo keeps an outgoing connection to that topic open, so it hears the tap within a second, with no Tailscale and no open port on your router. Halo only acts on commands it signed itself, within 6 hours, and each button works once. Someone who knows your topic name could at most close the door or delay auto-close, never open it.
| **Garage Door Closed Automatically** | *Halo closed the garage door at 8:05 PM because it was left open. It was open for 10 minutes.* |

Alerts are plain, professional text: no emoji, no tags, and no priority markers (ntfy shows icons for high-priority alerts, so every alert is sent at normal priority).

You can switch "When Opened" and "When Closed" off and keep only the left-open reminder.

* Alerts are sent from a background thread and retried for about a minute, so a slow or missing internet connection never delays the door. Opening and closing keep working with no internet; only the alert has to wait.
* Want everything self-hosted? Run your own ntfy server and set its address in `remote_config.json` (`notifications.server`).
* Tapping an alert opens Halo at the address you used when you turned alerts on.
* Alerts show the local time in your chosen [time zone](#date--time), e.g. *"The garage door was opened at 7:42 PM using the Halo app."*

### Troubleshooting: alerts not showing up
**Device → Door Alerts** shows **Last Alert** (*Delivered 7:42 PM* or *Failed 7:42 PM*) with the reason underneath, and **Send Test Notification** only says "Delivered" once ntfy has actually accepted the alert.

| What the app says | Fix |
| :--- | :--- |
| *Delivered*, but nothing on the phone | In the ntfy app, check you subscribed to the **exact** topic shown in Halo, on server `ntfy.sh`. Then check iPhone **Settings → Notifications → ntfy** is allowed, and Focus/Do Not Disturb isn't hiding it |
| *Certificate problem* | Update the Pi's certificates: `sudo apt update && sudo apt install --reinstall ca-certificates`. Halo also retries with expired root certificates left out (an expired "ISRG Root X2" copy in the system store is a known cause) |
| *Clock is wrong* | The Pi's time is off, so secure connections fail. Check `timedatectl`; it should say *System clock synchronized: yes* |
| *No internet / DNS* or *Couldn't connect* | The Pi can't reach the alert server. Door control still works; alerts resume when the connection does |

---

### Severity and critical alerts
Every alert has a severity:

| Severity | Alerts | On iPhone |
| :--- | :--- | :--- |
| **Info** | Door opened, closed, closed automatically, automations, test | Normal notification |
| **Warning** | Left open, closing soon | Time-sensitive: breaks through Focus (ntfy priority 4) |
| **Critical** | Did not close, auto-close failed | Title starts with "Critical:". Through the Home Assistant app: a real critical alert that sounds even on silent (ntfy priority 5) |

iPhone doesn't let any app colour notification text, so severity shows in the wording and in how the alert arrives.

**Real critical alerts need the Home Assistant app**: Apple only allows approved apps to sound through silent mode, and ntfy and web notifications aren't among them. With Home Assistant running (see [Home Assistant](#home-assistant)) and its app on your iPhone:

1. In the Home Assistant app, allow notifications and **Critical Alerts** (iPhone Settings > Home Assistant > Notifications).
2. In Home Assistant: your profile > **Security** > **Long-lived access tokens** > **Create**. Copy it.
3. Find your phone's notify service: Developer Tools > Actions, search for `notify.mobile_app_`. Use the part after `notify.`, e.g. `mobile_app_izems_iphone`.
4. In Halo: **Settings > Alerts & Auto-Close > Critical Alerts > Home Assistant App**. Enter `http://127.0.0.1:8123`, the notify service and the token, then **Save & Send Test Critical Alert**.

Halo then sends every alert to the Home Assistant app too, at the right level, next to ntfy and Halo notifications. Turn ntfy off in Door Alerts if you only want the Home Assistant app. The token is stored in `remote_config.json` on the Pi and never shown again in the app.

## Halo Notifications (with the Halo icon)

ntfy alerts always show the **ntfy** icon on iPhone, because iOS doesn't let an app change it. (On Android, ntfy alerts do show the Halo icon.) For alerts that come from **Halo itself**, with the Halo icon and "Halo" as the sender, turn on Halo notifications. Both run side by side: every door alert goes to ntfy **and** to every device with Halo notifications on. You can turn ntfy off in **Device > Door Alerts > Send to ntfy** if you only want Halo's own alerts.

iPhones only allow notifications from web apps that are **added to the Home Screen** and opened over **HTTPS**. Halo gets a free trusted certificate from Tailscale and serves the same app over HTTPS on port **8443**. Plain HTTP on 8080 keeps working exactly as before, for Homebridge and local use.

### One-time setup
1. **Tailscale admin console** (login.tailscale.com > DNS): turn on **MagicDNS** and **HTTPS Certificates**.
2. **On the Pi**, find the Pi's Tailscale name (it looks like `<pi-hostname>.<tailnet>.ts.net`):
   ```bash
   tailscale status --self --json | grep -m1 DNSName
   ```
3. **Create the certificate** next to Halo (replace the name with yours) and let Halo read it:
   ```bash
   cd ~/Hallo-Garage-Assistant
   sudo tailscale cert --cert-file halo.crt --key-file halo.key <pi-hostname>.<tailnet>.ts.net
   sudo chown "$USER": halo.crt halo.key
   ```
   Halo notices the certificate within 30 seconds and starts HTTPS. No restart needed.
4. **Encryption library** (usually already installed on Raspberry Pi OS):
   ```bash
   sudo apt install python3-cryptography
   ```
5. **On the iPhone**, with Tailscale connected:
   1. Open `https://<pi-hostname>.<tailnet>.ts.net:8443` in Safari.
   2. Tap **Share > Add to Home Screen**, then open **Halo from the Home Screen**.
   3. Go to **Device > Halo Notifications > On This Device**, and tap **Allow**.
   4. Tap **Send Test Notification**.

   On Android or a computer, just open the same address in Chrome and turn the switch on.

### Good to know
* **The certificate lasts 90 days.** Renew it monthly with a root cron job (`sudo crontab -e`, replacing `<user>` and `<pi-hostname>.<tailnet>.ts.net`). Halo reloads the new certificate by itself:
  ```text
  0 3 1 * * cd /home/<user>/Hallo-Garage-Assistant && tailscale cert --cert-file halo.crt --key-file halo.key <pi-hostname>.<tailnet>.ts.net && chown <user>: halo.crt halo.key
  ```
* **The HTTPS address works wherever Tailscale is connected** on the phone, so keep Tailscale on (VPN On Demand: *Always*) for the Home Screen app. Alerts themselves arrive through Apple's or Google's push service, even when Tailscale is off. The plain `http://<pi-ip>:8080` address still works on home Wi-Fi without Tailscale.
* **Buttons:** Close Door and Keep Open appear on Android and desktop. On iPhone, tapping the alert opens Halo instead (iOS doesn't show web app buttons).
* **Devices** lists every phone that turned this on. If a phone removes the Home Screen app or turns notifications off, Halo forgets it automatically.
* Halo signs its alerts with its own key (`halo_vapid.pem`) and keeps the list of devices in `push_subscriptions.json`. Both stay on the Pi and are never committed.

---

## Date & Time

**Device → Date & Time → Time Zone** picks the zone Halo shows times in. It defaults to **New York (Eastern)**, and **This device** is offered at the top of the list.

* Halo stores every event in UTC and shows it in your zone using the standard IANA time-zone database. **Daylight saving is automatic:** on spring-forward night 1:59 AM EST is followed by 3:00 AM EDT, and in the fall 1:30 AM happens twice (EDT, then EST). Each event still appears in the right order and under the right day.
* The activity list is grouped by day (**Today**, **Yesterday**, then dates) in your zone. A 10:30 PM event stays under *today* even though it's already tomorrow in UTC.
* Timers (auto-close, left-open reminders, light auto-off) count real elapsed time, so a DST change never makes them early or late. A door open from 1:50 to 3:10 AM on spring-forward night counts as 20 minutes.
* **24-hour time:** turn on **Device → Date & Time → 24-Hour Time** to show 19:42 instead of 7:42 PM, in the app and in alerts.
* "Last Motion" and "Last Seen" show the exact time (to the second) and count up live: *Just now*, *45 sec ago*, *3 min ago*.
* Raspberry Pi OS includes the time-zone database. If the app says it's missing, run `sudo apt install tzdata` (or `pip install tzdata` on Windows).

---

## Local-first: No Internet or Tailscale Required

Everything that opens the door stays on your LAN. The internet and Tailscale are optional extras on top, never in the path:

```text
Siri / Home app ──HAP (Wi-Fi)──► Homebridge ──127.0.0.1──► Halo ──SPI──► CC1101 ──315 MHz──► opener
Halo app ──────────LAN─────────────────────────────────────► Halo
Wyze sensor ──► wyzesense2mqtt ──► Mosquitto (127.0.0.1) ──► Halo
```

When your modem loses internet or the router reboots, every one of those hops keeps working, and Halo recovers within seconds:

| Piece | How it stays local | Recovery |
| :--- | :--- | :--- |
| Halo server | Binds `0.0.0.0` with no cloud calls. The app loads nothing from the web | Starts at boot without waiting for the network |
| MQTT | Broker on the Pi (`127.0.0.1`) | Reconnects every 1–5 s (keep-alive 15 s) |
| Homebridge plugin | Talks to Halo on `127.0.0.1` | 3 s timeout, fresh connection per request |
| Halo app | Same-origin requests to the Pi | Live push reconnects in 1 s, polls every 2 s meanwhile, reconnects the moment Wi-Fi returns |

### One-time network setup (on your router)
1. **Reserve fixed IPs.** Create a DHCP reservation for the Pi (and the Homebridge host if it's a separate machine) so the address never changes after a router reboot.
2. **Use the LAN address everywhere.** Bookmark `http://<pi-ip>:8080` or `http://<pi-hostname>.local:8080` for the app, and point `apiUrl` and `mqtt.broker` at `127.0.0.1` or the Pi's LAN IP, **never a Tailscale `100.x` / `.ts.net` address**.
3. **Pair Homebridge on Wi-Fi.** Add the bridge in the Home app while on your home network. Apple Home talks to it directly over HAP.

### Away from home
* **Apple Home:** an Apple Home hub on your LAN relays commands, so no Tailscale is needed on your phone.
* **Halo app, SSH, admin:** use Tailscale. It's only an overlay for remote access, so turning it off on your phone at home changes nothing.

**Quick test:** unplug the modem's internet cable (leave the router and Wi-Fi on). Opening and closing from the Home app, Siri and the Halo app should all still work instantly on Wi-Fi.

### MQTT topics (local broker)
Use these with any local MQTT client, such as Homebridge `mqttthing` or Home Assistant, as an alternative to the Homebridge plugin.

| Topic | Direction | Payload |
| :--- | :--- | :--- |
| `halo/status` | Halo → broker (retained, last-will) | `online` / `offline` |
| `halo/garage/state` | Halo → broker (retained) | `{"door":"closed","percent":0,"light":"off","lock":"off",...}` |
| `halo/garage/door` | Halo → broker (retained) | `open` · `closed` · `opening` · `closing` |
| `halo/garage/light` · `halo/garage/lock` | Halo → broker (retained) | `on` · `off` |
| `halo/garage/door/set` | you → Halo | `open` · `close` · `toggle` |
| `halo/garage/light/set` | you → Halo | any payload presses the light button (toggle) |
| `halo/garage/lock/set` | you → Halo | `on` · `off` |
| `halo/garage/car` | Halo → broker (retained) | `present` · `away` · `unknown` |
| `halo/garage/motion` | Halo → broker (retained) | `on` · `off` |
| `halo/garage/car/set` | you → Halo | `present` · `away` (manual correction) |

`open` while the door is already open (or opening) does nothing, and likewise for `close` and light `on`/`off`. Retained `/set` messages are ignored, so a stale command can never replay after a reconnect. The remote lock blocks door commands here too.

---

## CLI Reference

| Command | Description |
| :--- | :--- |
| `python3 garage_door.py toggle` | Open/close the door (advances the rolling code) |
| `python3 garage_door.py light` | Toggle the courtesy light (button 1) |
| `python3 garage_door.py pair` | Send door pairing bursts (after pressing Learn) |
| `python3 garage_door.py pair-light` | Send light pairing bursts (wall console) |
| `python3 garage_door.py status` | Remote ID, rolling code and CC1101 registers |
| `python3 garage_door.py set-counter <n>` | Resync the rolling code |
| `python3 garage_door.py reset-remote` | Generate a new virtual remote ID |
| `python3 garage_door.py test-rf -d 5` | Transmit test bursts for SDR verification |
| `python3 garage_door.py web --port 8080` | Start the Halo server |

Global flags: `--config`, `--spi-bus`, `--spi-device`, `--mode fifo|async`, `--gdo0 <bcm-pin>`.

---

## REST API

Every endpoint except `/api/auth/status`, `/api/auth/setup`, `/api/auth/login` and `/api/auth/logout` needs a signed-in session, the Integration Token (`Authorization: Bearer <token>`), or a request from the Pi itself (see **Signing in**). Without one Halo answers **401**; a Guest asking for an Admin-only endpoint gets **403**.

| Endpoint | Method | Body | Description |
| :--- | :--- | :--- | :--- |
| `/api/auth/status` | GET | — | `setup_required`, `guest_enabled`, `signed_in`, `role` (no sign-in needed) |
| `/api/auth/setup` | POST | `{"pin": "..."}` | First start only: set the Admin PIN and sign in |
| `/api/auth/login` | POST | `{"role": "admin", "pin": "..."}` | Sign in as `admin` or `guest`. **401** wrong PIN, **429** locked (see `Retry-After`) |
| `/api/auth/logout` · `/api/auth/logout-all` | POST | — | Sign out this device / every device (all devices: Admin only) |
| `/api/auth/pin` · `/api/auth/guest` | POST | `{"current", "new"}` · `{"pin": "..." or null}` | Change the Admin PIN / set or turn off the Guest PIN (Admin only) |
| `/api/auth/token` · `/api/auth/token/regenerate` | GET · POST | — | Show / replace the Integration Token (Admin only) |
| `/api/status` | GET | — | Full state: door, light, sensor, lock, radio, recent events |
| `/api/events` | GET | — | Server-Sent Events: a full status object on every change, keep-alive every 15 s |
| `/api/logs` | GET | — | Last 50 events |
| `/api/toggle` | POST | `{"source": "Shortcut"}` | One door-button press. Returns **423** while the remote lock is on |
| `/api/open` · `/api/close` | POST | — | Open / close, and does nothing if the door is already there or heading there. **423** when locked |
| `/api/light` | POST | `{"source": "Halo app"}` | Press the light button. Always a toggle; the reply's `light_on` is only an estimate |
| `/api/light/state` | POST | `{"on": true}` | Report light state from an external sensor (no RF) |
| `/api/notifications` | POST | `{"enabled": true, "left_open_minutes": 10}` | Door alert settings (also `on_open`, `on_close`, `server`, `topic`) |
| `/api/notifications/test` | POST | — | Send a test alert to every channel and report each result |
| `/api/push/key` | GET | — | Halo's public key for Halo notifications |
| `/api/push/subscribe` | POST | `{"subscription": {...}, "device": "iPhone"}` | Turn on Halo notifications for a device |
| `/api/push/unsubscribe` | POST | `{"endpoint": "..."}` | Turn them off for a device |
| `/api/settings` | POST | `{"timezone": "America/Chicago", "clock_24h": true}` | Time zone and 24-hour time |
| `/api/radio/check` | POST | — | Read the CC1101 (identity, frequency, state) and report whether it's healthy |
| `/api/logs/clear` | POST | — | Clear the activity list |
| `/api/auto-close` | POST | `{"enabled": true, "minutes": 10}` | Auto-close settings |
| `/api/auto-close/hold` | POST | — | Keep the door open until it next closes |
| `/api/sensors/pair` | POST | `{"seconds": 60}` | Put the Wyze bridge in pairing mode |
| `/api/sensors/assign` | POST | `{"mac": "<SENSOR_ID>", "role": "door"}` | Use a sensor for `door`, `car` or `none` |
| `/api/sensors/remove` | POST | `{"mac": "<SENSOR_ID>"}` | Unpair a sensor from the bridge |
| `/api/bridge/restart` | POST | — | Restart the Wyze bridge now |
| `/api/bridge` | POST | `{"watchdog": true}` | Turn bridge auto-reconnect on or off |
| `/api/sensor` | POST | `{"state": "open"}` or `{"contact": false}` | Ground-truth door state |
| `/api/motion` | POST | `{"motion": true}` | Report car-bay motion from any integration |
| `/api/car` | POST | `{"present": true}` | Correct car presence by hand |
| `/api/door/correct` | POST | `{"state": "closed"}` | Correct the door state by hand (no signal sent, no alert) |
| `/api/distance` | POST | `{"id": "front", "distance_cm": 182}` | A reading from a distance sensor (or `zones` for a grid sensor) |
| `/api/distance/calibrate` | POST | — | Remember the current readings as the empty floor |
| `/api/distance/settings` | POST | `{"enabled": true, "min_width_cm": 100}` | Distance sensor settings |
| `/api/sensor-name` | POST | `{"sensor": "door", "name": "Side Door"}` | Rename the `door` or `motion` sensor (1–32 characters) |
| `/api/lock` | POST | `{"locked": true}` | Set the remote lock (omit `locked` to toggle) |
| `/api/pair` | POST | `{"repeats": 16}` | Door pairing bursts |
| `/api/pair-light` | POST | `{"repeats": 24}` | Light pairing bursts |
| `/api/set-counter` | POST | `{"counter": 1200}` | Set the rolling code |
| `/api/reset-remote` | POST | `{"start_counter": 1000}` | New virtual remote ID |
| `/api/test-rf` | POST | `{"duration": 3}` | RF test bursts (0.5–10 s) |

`repeats` is clamped to 1–32.

### Performance notes
* Status reads come from memory. CC1101 identity registers are read once at startup, and the state register only after a transmission, so polling never touches the SPI bus.
* Static files are cached in memory, gzip-compressed once (the app is about 12 KB on the wire) and served with ETags.
* The courtesy-light auto-off is a single timer, not a polling loop. Door travel updates 4×/s, and the UI animates between updates.
* `garage_state.json` is written atomically, so the Homebridge file watcher never reads a partial file.

---

## Security+ 1.0 Protocol

```text
315.00 MHz carrier | OOK | 500 µs base unit | 2 ms per symbol
```

1. **Ternary symbols** (2.0 ms each):
   * `0`: 500 µs on, 1500 µs off
   * `1`: 1000 µs on, 1000 µs off
   * `2`: 1500 µs on, 500 µs off
2. **Two frames per press**, 20 data symbols each:
   * Frame 1 starts with sync `0`, frame 2 with sync `2`. Each frame is followed by ~58 ms of silence.
3. **Payload:** the 40 symbols interleave the **32-bit fixed remote ID**, the **rolling counter** and the **button** (0 = door, 1 = light).
4. **Rolling window:** the opener accepts codes up to ~256 steps ahead. If it stops responding, resync from **Device → Resync Rolling Code** or `set-counter`.

---

## RF Range

* **Antenna.** Most CC1101 modules ship with a 433 MHz spring. For 315 MHz use a quarter-wave wire:
  $$\lambda/4 = \frac{c}{4f} = \frac{3\times10^8}{4 \times 315\times10^6} \approx 23.8\text{ cm } (9.37\text{ in})$$
  Solder a straight 23.8 cm solid copper wire to the antenna pad, or fit a tuned 315 MHz SMA whip.
* **Power.** Use a supply rated for at least 2.5 A to avoid brownouts during transmissions.

---

## Pi Mounting Guide (Power, Wi-Fi &amp; RF Range)

* **Power:** Use a reliable 5 V 2.5 A+ Raspberry Pi power supply plugged into an always-on outlet (avoid switched ceiling light outlets that lose power when the garage light turns off).
* **Wi-Fi reception:** Garages often have insulated walls or metal doors that attenuate 5 GHz Wi-Fi. Mount the Pi high on an interior wall or near the ceiling motor, prefer 2.4 GHz if signal is weak, and disable Wi-Fi power saving (`sudo iw wlan0 set power_save off`).
* **RF range:** Keep the CC1101's 315 MHz (or 390 MHz) SMA antenna vertical and away from metal garage door tracks, steel beams, and USB 3.0 cables. Hold the Pi **1–2 feet** from the opener's hanging antenna wire during initial pairing.

## Legacy / Reference Files

* `Garage_Door_Opener/Garage_Door_Opener.ino` and `Macros for decoding wav File.xlsm` are preserved from the original 2021 Arduino / `.wav` signal-analysis repository for historical reference. They are not used by Halo's Raspberry Pi Python runtime.

## License

MIT. See [LICENSE](LICENSE).
