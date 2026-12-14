# Handoff

See the [README](README.md) for setup, tests, and the docs. The [screenshot guide](shots/README.md) lists the board captures.

## Known gaps

- The board shows a fallback card when it detects a site blocking an embed. It can only detect some cross-origin blocks.
- Dropping an image file creates a `/media/...` stub. Place the file in `web/media/` by hand.
- Timers count down in the browser from page load and reset on reload.
- GitHub star counts use public API rate limits unless you set `DESKBOARD_GITHUB_TOKEN` in the environment.
