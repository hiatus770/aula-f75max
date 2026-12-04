# aula-f75max

Linux control tool for the **AULA F75 Max** keyboard (USB `0c45:800a`, Sonix chip):
sync the screen clock, set backlight modes, and upload images/GIFs to the 128×128 TFT screen.

The protocol was reverse engineered from the vendor's Windows driver
(`AULA F75 Max Gasket Mechanical Keyboard Driver 1.0.0.5`).

## Setup

```sh
sudo cp 99-aula-f75max.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger   # then replug the keyboard
pip install pillow                                       # only needed for `screen`
```

The keyboard must be connected by **USB cable**.

## Usage

```sh
./aula.py find                       # show hidraw nodes
./aula.py -v time                    # sync screen clock (-v dumps packets)
./aula.py light ripple -b 5 -s 3     # backlight effect by name (or id), brightness 5, speed 3
./aula.py light 1 -c ff0000          # mode 1, solid red
./aula.py screen my.gif              # upload GIF/image to the screen
./aula.py screen my.gif --swap       # if colours look wrong (RGB565 byte order)
./aula.py raw "04 13 00 00 00 00 00 00 01"   # send raw command packets
```

### Lighting modes (verified on hardware)

| Id | Name | Effect |
|---|---|---|
| 0 | `off` | backlight off |
| 1 | `static` | static rainbow |
| 2 | `single-on` | reactive: typed key lights up |
| 3 | `static2` | static rainbow (second variant) |
| 4 | `raindrops` | raindrops / moving rainbow |
| 5 | `sparkle` | random keys flash random colours |
| 6 | `colourful` | moving rainbow |
| 7 | `breath` | single-colour breathing (red by default) |
| 8 | `spectrum` | rainbow breathing |
| 9 | `outward` | rainbow spreading from the centre |
| 10 | `wave-down` | rainbow wave top to bottom |
| 11 | `default` | factory default effect |
| 12 | `pinwheel` | rotating rainbow pinwheel |
| 13 | `row` | reactive: typed key lights up its row |
| 14 | `scatter` | reactive: rainbow scatters around the typed key |
| 15 | `ripple` | reactive: colour ripple from the typed key |
| 16 | `shoot` | lines shooting left to right |
| 17 | `wave` | wave |
| 18 | `flow` | moving wave |
| 19 | `gradient` | rainbow gradient |

Ids above 19 are ignored (the keyboard keeps the previous effect).

Win/Mac mode is not a driver setting; use the keyboard combo **Fn+W** (Windows) / **Fn+E** (Mac).

## Protocol notes

| USB iface | hidraw usage page | Reports | Role |
|---|---|---|---|
| 0 | Keyboard | boot kbd | typing |
| 1 | Consumer/System/Mouse | various | media keys, NKRO |
| 2 | `0xFF68` | 64 B in, 4096 B out | bulk data (screen) |
| 3 | `0xFF13` | 64 B in/out, 64 B feature | commands |

- **Commands** are 64-byte feature reports (report ID 0) on iface 3, read back with GET_FEATURE.
  The driver waits 35 ms before each one. Every transaction is wrapped as
  `04 18` (begin) … `04 02` (end/apply).
- **Bulk data** is sent as 4096-byte output reports (report ID 0) on iface 2, each followed by a 64-byte input read (300 ms timeout).

Known opcodes (byte 1 after `04`):

| Op | Meaning | Status |
|---|---|---|
| `18` | begin transaction | confirmed in driver |
| `02` | end / apply | confirmed in driver |
| `13` | lighting mode (next packet: mode, R, G, B, …, [8]=colorful, [9]=brightness, [10]=speed, [11]=direction, [14..15]=`AA 55`) | **verified on hardware** |
| `f0` | sent after lighting change | implemented |
| `28` | clock sync (next packet: `00 slot 5A YY MM DD hh mm ss 00 DOW`) | **verified on hardware** |
| `72` | screen upload (`[2]`=slot, `[8..9]`=page count LE), then N×4096 B pages | implemented |
| `17` | system settings (Win-lock, Alt+F4/Alt+Tab lock, response time, sleep) | layout partly known |
| `15`, `19` | key mapping / Fn layer (probably) | not decoded |
| `20`, `23`, `2b` | per-key / music lighting (probably) | not decoded |

Screen blob: 256-byte header (`[0]` = frame count, `[1+i]` = frame delay in 2 ms units, rest `FF`),
then frames as 128×128 RGB565, padded with `FF` to a multiple of 4096.

## Unverified

- RGB565 byte order (`--swap`)
- Position of the ACK byte in command replies
