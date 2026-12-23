# Deskboard

Deskboard is a self-hosted desk dashboard for a spare mini PC and monitor. It runs full screen in a kiosk browser, fits its tile grid to the screen, and lets you edit the layout from another machine on your private network.

## Requirements

- Linux or macOS with Python 3.9 or later for the server.
- A web browser for the board and configurator.
- Bash and `curl` for the shell scripts and API examples.
- Ubuntu 24.04, a non-root user who owns the checkout, and an attached display for the kiosk install. See the [Ubuntu kiosk guide](docs/install-ubuntu.md).

The server uses the Python standard library. The frontend uses plain HTML, CSS, and JavaScript with fonts in `web/fonts/`. There is no build step.

## Setup

1. From a fresh checkout, copy the sample config and start the server.

   ```bash
   cp config.example.json config.json
   python3 serve.py
   ```

2. Open the [board](http://127.0.0.1:8730) or the [configurator](http://127.0.0.1:8730/?config).

3. To try the demo, load the sample layout from a second terminal in the repo. This replaces the current layout. Then post a few sample bot lines so Needs you, Fleet, and Grokky have something to show.

   ```bash
   curl -fsS http://127.0.0.1:8730/api/widgets/import \
     -X PUT -H 'Content-Type: application/json' \
     --data-binary @examples/demo-board.json
   curl -fsS http://127.0.0.1:8730/api/fleet \
     -X POST -H 'Content-Type: application/json' \
     -d '{"source":"Scout","text":"Draft needs a look","state":"needs_you"}'
   curl -fsS http://127.0.0.1:8730/api/fleet \
     -X POST -H 'Content-Type: application/json' \
     -d '{"source":"Cue","text":"Recording in progress","state":"working"}'
   ```

For an Ubuntu kiosk, run the installer from the checkout as the non-root desk user. It installs Cage and WebKitGTK, writes the systemd units, and starts the board on the attached display. See the [Ubuntu kiosk guide](docs/install-ubuntu.md).

```bash
sudo DESKBOARD_USER="$USER" ./install.sh
```

## Configuration

Edit `config.json` or use the configurator at `/?config`. Leave `timezone` set to `auto` to use the host's time zone, or set it to an IANA name. Themes include Warm Dark (the default), Tokyo Night, Catppuccin, Gruvbox, Nord, Rose Pine, Tiling, and Paper.

The server binds to loopback by default, supports an optional Tailscale bind, and does not send CORS headers. Any device that can reach the port can read the board. Keep it on loopback or your tailnet, avoid binding to `0.0.0.0`, and keep secrets, tokens, and private mail out of tiles. Add trusted embed hosts to `embed_allowlist`. See the [security guide](docs/security.md).

## Tests

Run the unit tests from the repo root with Node.js on your PATH. The gesture tests use Node's test runner.

```bash
python3 -m unittest discover -s tests -v
```

The overflow checks also need Node.js 22 or later and Chrome or Chromium. This command writes screenshots and a report to a new temp folder. By default, the script writes to `shots/`.

```bash
SHOTS="$(mktemp -d)" bash scripts/run_overflow.sh
```

## Docs

- [API reference](docs/api.md)
- [Widget reference](docs/widgets.md)
- [Tile catalog](docs/tiles.md)
- [Bots and managed tiles](docs/bots.md), including how to get your bot to update your Deskboard
- [MCP server](docs/mcp.md)
- [Theme guide](docs/themes.md)
- [Ubuntu kiosk install](docs/install-ubuntu.md)
- [Security](docs/security.md)
- [Contributing](CONTRIBUTING.md)

## See it in action

The grid fits screens from 1024×600 to 4K, including portrait. The default layout puts what needs you first, then the next meetings, Grokky, the fleet pulse, and quieter ambient tiles. Other tiles can show notes, lists, metrics, Markdown, weather, countdowns, ICS calendars, GitHub stars, embeds, RSS, images, timers, URL status, world clocks, and theme art.

![Deskboard demo at 1920x1080](shots/board-demo-1920x1080.png)

![Needs you layout with Grokky waiting](shots/board-grokky-needs-you-1920x1080.png)

![Idle layout with Grokky quiet](shots/board-grokky-idle-1920x1080.png)

![Paper theme, needs you](shots/board-grokky-needs-you-paper-1920x1080.png)

![Paper theme, idle](shots/board-grokky-idle-paper-1920x1080.png)

![Tiling theme](shots/board-theme-tiling-1920x1080.png)

The configurator is on the left and the board is on the right. Both use the same API as the examples below. The board picks up edits on its next 5-second refresh.

![Configurator and board side by side](docs/media/demo-configurator-board.gif)

![Board updating after each edit](docs/media/demo-board.gif)

Watch the [higher quality video](docs/media/demo-configurator-board.mp4). Rebuild the two GIFs and the video with `bash scripts/record_demo.sh`. It needs Node.js 22 or later, Chrome or Chromium, and ffmpeg.

### Edit tiles

Open `/?config` to see a live preview at the size you pick. Drag a tile or its card in the list to move it. A dashed cell shows where it will land. Stats stay in the footer. Press Escape to cancel a drag. Drag an edge or corner to resize. A readout shows the span as it snaps between 1 and 2 rows or columns. The Edit panel has buttons for 1×1, 2×1, 1×2, and 2×2. Use the pointer to move tiles.

Drop files onto the configurator to make tiles. Press Ctrl+Z or Cmd+Z to undo the last local edit. Press **Apply to board** to send the layout with `PUT /api/widgets/import`. Theme changes save at once.

In a tile's Edit panel, set **Managed by** to None, bots, calendar, tasks, or Custom. Give a custom source a short lowercase name. A managed tile shows the source on the board, the preview, and the tile card. Its text fields are locked and marked with dashed lines. You can still set its size, order, and **Show on board**. Apply keeps text that the source has already posted. Choose None to edit the text again.

![Managed by control, owner tag, and preview resize handles](shots/configurator-managed.png)

### Try the demo edits with the API

Load the sample layout in [Setup](#setup) first. These four calls match the four edits in the demo.

1. Move Next ahead of Grokky.

   ```bash
   curl -fsS http://127.0.0.1:8730/api/widgets/order \
     -X PUT -H 'Content-Type: application/json' \
     -d '{"ids":["waiting","grokky","next","clock","fleet","weather","stars","stats"]}'
   ```

2. Point Next at another calendar. The sample board reads `/media/sample-meetings.ics`. A calendar URL can also be an http or https ICS feed.

   ```bash
   curl -fsS http://127.0.0.1:8730/api/widgets/next \
     -X PATCH -H 'Content-Type: application/json' \
     -d '{"url":"https://example.com/calendar.ics","limit":2}'
   ```

3. Make Fleet two rows tall so more bot lines stay on screen. Both `col_span` and `row_span` take `1` or `2`.

   ```bash
   curl -fsS http://127.0.0.1:8730/api/widgets/fleet \
     -X PATCH -H 'Content-Type: application/json' \
     -d '{"row_span":2}'
   ```

4. Switch to Nord. To list all theme IDs, use `GET /api/themes`. See the [API reference](docs/api.md) for more routes.

   ```bash
   curl -fsS http://127.0.0.1:8730/api/config \
     -X PATCH -H 'Content-Type: application/json' \
     -d '{"theme":"nord"}'
   ```

## Build your own tile

Each custom tile type has a folder under `tiles/` with `tile.json`, `render.js`, `README.md`, and an optional `tile.css`. Create a tile and load it on a running server.

```bash
scripts/new_tile.sh my_tile
scripts/reload.sh
```

Open [tile preview](http://127.0.0.1:8730/?tilepreview=my_tile) to see it at every span. Community tiles go under `tiles/community/` and stay off until you list them in `enabled_community_tiles`. See the [tile guide](docs/tiles.md) and [contributor checklist](CONTRIBUTING.md).

The server scans the tile folders at start. To scan again, run `scripts/reload.sh` or click **Reload tiles**. Both call `POST /api/reload`. The script reports which tiles loaded or were skipped. A broken tile folder is skipped and the board picks up changes within 5 seconds. After a change to server Python files, restart the server. On Ubuntu use `sudo systemctl restart deskboard`. See [reloading tiles](docs/tiles.md#reloading).

## Let bots post

With the demo layout loaded, a script or assistant can post a fleet line.

```bash
curl -fsS http://127.0.0.1:8730/api/fleet \
  -X POST -H 'Content-Type: application/json' \
  -d '{"source":"Backup","text":"Nightly backup finished","state":"done"}'
```

The [bot setup guide](docs/bots.md#how-to-get-your-bot-to-update-your-deskboard) has the curl call and a prompt you can paste into an assistant. The [MCP server](docs/mcp.md) lets assistants post status lines, set Grokky, send flashes, and read tiles. A tap on a Needs you row acknowledges it. A tap on Grokky highlights those rows.

## Flash a message

Use a flash for a notice the room should see right away. It eases in, fills most of the screen, and closes on its own. It stays up for 30 seconds by default and can last 5 to 120 seconds. A thin bar counts down. Tap to close it early if the screen has a pointer.

```bash
curl -fsS -X POST http://127.0.0.1:8730/api/flash \
  -H 'Content-Type: application/json' \
  -d '{"source":"Calendar","title":"Leave in 10 minutes","body":"Downtown review starts soon.","level":"warning","duration":30}'
```

```bash
scripts/flash.sh Calendar "Leave in 10 minutes" "Downtown review starts soon." warning 30
```

Set `level` to `info`, `warning`, or `urgent`. Flashes play one at a time. Repeating the same text within a minute keeps it to one flash. The queue lives in memory. A notice still waiting after its set time plus two minutes is dropped.

## Roadmap

A future hub could let desks in one home share tagged channels. Each board would keep its own room profile, follow the channels for that room, and cache recent lines while things are quiet. An optional MQTT bridge could serve clients that use MQTT. Today, boards can take flashes and tile lines over HTTP without a broker.

## License

MIT. Instrument Sans and Instrument Serif ship under the SIL Open Font License in `web/fonts/`.
