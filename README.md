# Jellysports

### **For Educational Purposes Only**

## Description

Stream sports events straight from your Jellyfin server. Jellysports reads the live schedule from
[gostreameast.one](https://gostreameast.one), checks which events are on air, and writes an `.m3u` playlist and an
XMLTV guide that Jellyfin's Live TV can use. Team logos are downloaded once and cached, and used to build a thumbnail
for each event.

Jellysports covers every sport the source lists (NBA, NFL, NHL, soccer, college sports, and more). Streams are only
available around game time, so Jellysports checks each event from a few minutes before kickoff, then keeps retrying
for a while after it.

Video is served through a small local proxy built into Jellysports. Jellyfin plays
`http://<host>:8099/stream/<id>.m3u8`; the proxy rebuilds the HLS playlist and converts the source's image-based
segments into regular MPEG-TS on request. Nothing is fetched from the source for a channel nobody is watching.

## Requirements

- Python 3.9 or newer
- Google Chrome or Chromium (used only to read the event listing)
- ffmpeg is not required by Jellysports itself, but Jellyfin needs it to play the streams

## Installation

### Pip

```bash
git clone https://github.com/peaceful-octopus/jellysports.git
cd jellysports
pip install .
```

### Docker

```bash
git clone https://github.com/peaceful-octopus/jellysports.git
cd jellysports
docker build --tag jellysports .
docker run -p 8099:8099 -v <Path Where You Want Output>:/jellysports/output jellysports     python3 -m jellysports run -a -o /jellysports/output --proxy-host 0.0.0.0 --public-url http://<this machine's address>:8099
```

`--public-url` must be an address your Jellyfin server can reach, because it is written into the playlist.

## Usage

Start the service and leave it running (tmux or a similar tool is recommended):

```bash
python3 -m jellysports run -o ~/jellysports-output
```

Useful options:

| Option | Meaning |
|---|---|
| `-l`, `--league TEXT` | Only events whose sport, league or title contains `TEXT` (repeatable), e.g. `-l nba -l hockey` |
| `-a`, `--all` | All sports (the default) |
| `-d`, `--once` | Check every matching event once, ignoring kickoff times, then exit |
| `--lead MIN` / `--window MIN` | Start checking this many minutes before kickoff (5) / keep checking this long after (15) |
| `--horizon HOURS` | List events this long before kickoff, even though their stream does not exist yet, so Jellyfin can tune them between guide refreshes (24) |
| `--interval SEC` | Seconds between checks (30) |
| `-n`, `--channel-number N` | Number channels `N.1`, `N.2`, ... in kickoff order so they sit at a chosen position in a guide with other channels (default: no numbers) |
| `--proxy-host`, `--proxy-port` | Where the stream proxy listens (default `127.0.0.1:8099`; use `0.0.0.0` to serve other machines) |
| `--admin-token TOKEN` | Password for the admin panel (default `$JELLYSPORTS_ADMIN_TOKEN`). Without one, the panel only answers requests from the machine Jellysports runs on |
| `--log-retention HOURS` | How long the admin panel keeps log lines and request records (default 24) |
| `--no-admin` | Turn the admin panel off |
| `--public-url URL` | Address players use to reach the proxy (default `http://localhost:8099`) |
| `--site URL` | Listing site, in case the domain changes |
| `-v` / `-q` | Verbose / errors only |

The playlist and guide are written to `<output>/docs/jellysports.m3u` and `<output>/docs/jellysports.xml`. An event
appears there once a working stream is found and is removed several hours after kickoff.

The proxy also serves both files, plus the event images, so a single base URL is all Jellyfin needs:

- Playlist: `http://<host>:8099/jellysports.m3u`
- Guide: `http://<host>:8099/jellysports.xml`

Chrome is located automatically. Set `CHROME_BIN` and `CHROMEDRIVER` to use a specific browser and driver.

Once you have run the program, make sure to link to the .m3u's in the Jellyfin dashboard:

`Dashboard > Live TV > Tuner Devices (+) > Tuner Type (M3U Tuner) > File or URL (enter the playlist URL above)`

!['Dashboard'](https://i.ibb.co/7Vxvqkp/Screen-Shot-2022-01-11-at-10-47-26-AM.png)

!['Dashboard'](https://i.ibb.co/VH6b0Hc/Screen-Shot-2022-01-11-at-10-47-42-AM.png)

Additionally, make sure to change the "Refresh Guide" setting under:

`Dashboard > Scheduled Tasks > Live TV > Refresh Guide > Task Triggers`


!['Dashboard'](https://i.ibb.co/q7mhTMt/Screen-Shot-2022-01-11-at-10-58-57-AM.png)

!['Dashboard'](https://i.ibb.co/JxcdXC3/Screen-Shot-2022-01-11-at-10-59-11-AM.png)

Once the path has been defined and the settings have been updated, you can check out your streams under:

`Home > Live TV > Channels (at the top)`

!['Dashboard'](https://i.ibb.co/yS5ycS6/Screen-Shot-2022-01-11-at-11-08-08-AM.png)

## Admin panel

The proxy serves a debugging page at `http://<host>:8099/admin`. It shows:

- **Overview**: uptime, events tracked, streams on air, active viewers, request and error counts, segment cache hit rate, the state of the last event listing fetch, and the age of the playlist and guide files.
- **Events**: every tracked event with its kickoff, state (on air, in playlist, site says live, being checked), check count and last result. Buttons recheck an event now, probe its upstream stream (fetches the index and shows the generated HLS playlist and channel counters) or copy its stream URL.
- **Requests**: the last 300 requests to the proxy with client, status, size and duration.
- **Logs**: the last 2000 log lines, including debug lines that are hidden on the console without `-v`.
- **Config**: the effective settings.

Buttons on the Overview tab refresh the event listing, recheck all events and rewrite the playlist and guide.

Access: set `--admin-token` (or `JELLYSPORTS_ADMIN_TOKEN`). The browser then asks for a login through HTTP Basic authentication: enter any user name and the token as the password. Basic authentication sends the token with every request without encryption, so put the proxy behind HTTPS if it is reachable outside a trusted network. Without a token, only requests from the machine itself are served, so inside Docker the panel needs a token. The page shows data from an unauthenticated network port, so use a long random token and do not expose the port to the internet. Data is kept in memory and cleared on restart.

Housekeeping for long-running instances: log lines and request records are limited to 2000 and 300 entries and are dropped after `--log-retention` hours (default 24). Event images of events that are gone are deleted after 7 days. Channels of expired events are released. Console output is not rotated by Jellysports; `docker-compose.yml` limits Docker's own copy to 3 files of 10 MB, and `docker run` needs `--log-opt max-size=10m --log-opt max-file=3` for the same.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

## Acknowledgements

Jellysports is a fork of [Sportyfin](https://github.com/axelmierczuk/sportyfin) by Axel Mierczuk, released under the
MIT License. The original project is archived. The command-line structure, m3u/XMLTV output and event image generation
come from that project; the event source, stream handling and proxy were rewritten for this fork. See `LICENSE` for the
copyright notices.
