# YouTube Downloader Portable

[Tiếng Việt](README_vi.md)

A portable Windows GUI for downloading YouTube videos with `yt-dlp`.

The final executable bundles Python, FFmpeg, FFprobe and Deno, so end users do not need to install them separately.

## Features

- Download a single YouTube video.
- Download multiple videos in one batch.
- Multiple URLs can be separated by:
  - spaces
  - commas
  - line breaks
- Video quality selection:
  - 360p
  - 480p
  - 720p
  - 1080p — default
  - 1440p
  - 2160p
  - Best
- Output container selection:
  - MP4 — default
  - MKV
  - WEBM
- Choose the download folder.
- Vietnamese / English interface switch.
- The selected language, quality, file type and download folder are saved automatically.
- Download progress, speed, ETA and log output.
- Parallel download selector: 1 / 2 / 4 / 8 / 16 connections (8 by default).
- Direct HTTP/HTTPS media can use bundled aria2c for multi-connection range downloads.
- DASH/HLS stays on yt-dlp's native downloader and uses concurrent fragments.
- Saved filenames no longer include the YouTube video ID.
- Duplicate videos in the same job and already-existing output files are skipped.
- Pause / resume an active download.
- Quality, output type, download folder and authentication source are locked while downloading.
- Optional authentication from Chrome, Edge, Firefox, Brave, or a Netscape-format `cookies.txt` file.
- Large batches wait a randomized 5–10 seconds between videos.
- The batch stops immediately when YouTube's "confirm you're not a bot" authentication error is detected.
- Automatic retry logic for some YouTube HTTP 403 media URL failures.
- Portable one-file Windows build.

## Requirements for end users

The built application is intended for 64-bit Windows.

End users do **not** need to install:

- Python
- yt-dlp
- FFmpeg
- FFprobe
- Deno
- aria2c
- winget

Just run:

```text
YouTubeDownloader.exe
```

## Download settings

Application settings are stored in:

```text
%APPDATA%\YouTubeDownloader\config.json
```

The application remembers:

- interface language
- video quality
- output file type
- download folder

## Pause / resume behavior

While data is actively transferring, **Quality**, **File type**, **Download folder**, authentication and their related controls are locked. When you press **Pause**, these settings become editable again. Changes are applied from the **next video** in the batch; the currently paused video keeps the options it started with.

Use **Pause** to temporarily stop the transfer and **Resume** to continue it.
The pause is cooperative: the current network chunk or fragment may finish before
the download thread enters the paused state. FFmpeg post-processing/merging is not
paused once that stage has already started.

## UI performance for long batches

Version 4.12 changes the GUI update architecture to keep long download batches
responsive.

Download threads no longer enqueue a Tk callback for every yt-dlp progress
event, fragment update, title update or log line.

Instead:

```text
yt-dlp / aria2 worker threads
        ↓
thread-safe latest-state buffers
        ↓
Tk main-loop refresh every 200 ms
        ↓
GUI
```

This limits high-frequency visual updates to about **5 refreshes per second**
even when yt-dlp produces many more callbacks.

Additional changes:

- progress, speed and ETA keep only the newest snapshot;
- repeated `Downloading` state updates no longer redraw the same queue row;
- queue summary is recalculated only when a video's state actually changes;
- queue focus/scroll requests are coalesced;
- log messages are inserted into the Tk Text widget in batches;
- the visible log is capped at the most recent **2,500 lines** so the text
  widget cannot grow indefinitely during very large batches.

These changes are specifically intended to prevent the UI from becoming
unresponsive after dozens of videos while leaving the download worker running.

## Accurate speed and ETA display

Version 4.10 changes how the Progress section calculates download speed and ETA.

### Native yt-dlp / DASH / HLS

The application now measures the actual downloaded-byte delta over a rolling
4-second window. This provides a steadier speed than displaying a single
instantaneous callback value.

ETA is recalculated from:

```text
remaining bytes / measured rolling speed
```

If yt-dlp only knows an estimated total size, the application marks the ETA as
approximate with `~`.

Pause time is excluded by resetting the estimator when pausing/resuming, so a
long pause no longer makes the displayed speed artificially low.

### aria2 multi-connection downloads

yt-dlp's external-downloader progress hook is normally emitted only after the
external downloader finishes, so it cannot provide accurate live aria2 speed
and ETA by itself.

Version 4.10 reads aria2's own documented console progress output while aria2
is running. Values such as:

```text
DL:11.5MiB ETA:42s
```

are therefore shown live in the GUI.

The same aria2 progress feed is also used to tell the startup watchdog that
aria2 is genuinely receiving data, preventing a healthy aria2 transfer from
being mistaken for a stalled one.

## Download queue and per-video status

Version 4.9 adds a dedicated **Download queue** tab.

Every submitted URL is listed with:

- queue number
- video title
- current status
- reason/details

The title is filled as soon as yt-dlp extracts the video's metadata, without
making a separate metadata-only request before the download.

Typical states include:

```text
Waiting
Reading metadata
Downloading
Processing
Completed
Skip - Duplicate
Skip - Already exists
Error
Not downloaded
Paused
```

Duplicate YouTube URLs that point to the same video ID remain visible in the
queue and are marked as `Skip - Duplicate`.

If a download fails, the error reason is stored on that video's row. If a batch
is stopped because of anti-bot authentication or cookie access problems, the
remaining videos are marked as `Not downloaded` with the stop reason.

The Progress section also shows the current video's title so long batches are
easy to follow.

### Existing-file scan before downloads in v4.14

The batch startup order is now strictly:

```text
1. Parse all submitted URLs
2. Mark duplicate YouTube video IDs
3. Resolve all available video titles
4. Scan the selected download folder
5. Mark any matching title as Skip - Already exists
6. Finish checking the whole queue
7. Start downloading only the remaining videos
```

The folder scan happens **before the first real video download**.

Filename comparison uses yt-dlp's own output-template preparation for:

```text
%(title).180B.%(ext)s
```

and compares the resulting filename stem case-insensitively. Therefore a file
such as:

```text
Example Video.mp4
```

causes another queue item titled `Example Video` to be skipped even if the
currently selected output container is different.

Temporary `.part`, `.aria2`, thumbnail, subtitle and metadata files are ignored.

### Title prefetch anti-bot fix in v4.13

Previous versions used `yt-dlp.extract_info()` for every video before the
download started in order to populate all titles. On a large queue this caused
a second full YouTube extraction pass before the real downloads and could
trigger YouTube's guest-session anti-bot/rate limit early.

Version 4.13 changes the initial title pass:

```text
Queue URLs
   ↓
YouTube oEmbed title metadata
(up to 4 lightweight requests in parallel)
   ↓
Queue titles
   ↓
real yt-dlp download/extraction begins
```

The title pass no longer invokes yt-dlp's webpage/player extraction.

There is no retry loop for title prefetch. If oEmbed cannot return a title
(private/restricted/unavailable video, temporary network problem, etc.), the
queue shows a short message and the normal yt-dlp download path is still
allowed to resolve the title later.

This prevents metadata prefetch errors such as `Sign in to confirm you're not a
bot` from filling the queue before downloading even begins.

### Queue improvements in v4.11

- The current video title is displayed only once in the Progress section.
- The queue table uses fixed wide columns, so the horizontal scrollbar can be
  used for long titles and detailed error messages.
- Before downloading starts, the app resolves the titles of all unique videos
  in the queue. Duplicate rows automatically inherit the same title.
- A **✕ Remove** button can remove selected waiting videos while another video
  is downloading; pausing is not required.
- The currently downloading video cannot be removed with this button, but any
  upcoming queue items can be removed immediately.
- Removed rows are skipped by the worker and the visible queue numbering is
  recalculated automatically.

Title prefetch is metadata-only. If a title cannot be resolved in advance, the
row keeps the prefetch error detail and the normal download path is still
allowed to try that video.

## Simultaneous video downloads

In **Multiple videos**, choose **Simultaneous videos** from **1 to 8** before
starting a batch. The default is **1**, and the app remembers the selection.
This setting controls how many videos are processed together; **Parallel
connections** still controls connections/fragments within each video.

Each video has its own yt-dlp session, progress estimator, archive and aria2
watchdog. Queue rows show each video's state and progress; the main Progress
section shows batch completion and combined transfer speed. **Pause/Resume**
applies to every active video. The simultaneous-video limit stays locked until
the batch ends; other allowed settings changes while paused apply to upcoming
videos.

Waiting rows can be removed; active rows are protected. Different videos whose
sanitized output names collide are serialized to avoid writing the same file.
An ordinary video error does not stop the others. Authentication, anti-bot or
persistent player errors stop new jobs and cancel active transfers at their next
cancellation check; aria2 processes are stopped immediately. A freed worker waits
5–10 seconds before starting another video, without blocking the other workers.
Each session uses a private temporary copy of a selected cookies.txt file.

See [implementation and validation](docs/concurrent-videos.md).

## Batch downloads

In the **Multiple videos** tab, any of the following formats are accepted.

Space-separated:

```text
https://youtube.com/watch?v=AAA https://youtube.com/watch?v=BBB
```

Comma-separated:

```text
https://youtube.com/watch?v=AAA, https://youtube.com/watch?v=BBB
```

One URL per line:

```text
https://youtube.com/watch?v=AAA
https://youtube.com/watch?v=BBB
```

## Output formats

### MP4

Recommended for the widest playback compatibility.

### MKV

Useful when the selected video and audio codecs do not fit naturally into MP4.

### WEBM

Useful when you specifically want WebM output.

If the application has to use its HLS fallback and the source codecs are not compatible with WebM, FFmpeg may need to convert the media. This can take longer than remuxing.

## Parallel downloads

The **Parallel connections** setting offers:

```text
1
2
4
8
16
```

The default is **8**.

- `1` disables the aria2 acceleration path and uses yt-dlp's native downloader.
- For direct HTTP/HTTPS media, values above `1` use the bundled `aria2c.exe`
  with multiple connections/ranges.
- DASH/HLS manifest downloads remain on yt-dlp's native downloader and use
  `concurrent_fragment_downloads` with the selected value.

This hybrid design is intentional. Current yt-dlp releases no longer use aria2c
for HLS/DASH manifest downloads; native concurrent fragments are used there instead.

More connections do not always mean more speed. If one connection already saturates
your internet connection, 8 or 16 may provide little or no additional benefit.

### File-size-aware connections

The connection selector is an **upper limit per file**, not a promise that all
connections will be opened. For direct HTTP/HTTPS files with an exact size,
files below 2 MiB use one aria2 connection; larger files use at most one
connection per whole MiB, capped by your selection. Unknown or estimated sizes
keep the selected limit and let aria2 schedule the ranges. Video and audio files
are considered separately. This uses metadata already supplied by yt-dlp and
adds no size-probing requests.

DASH/HLS still use yt-dlp's native concurrent fragment downloader. The aria2
piece scheduler and timeouts remain unchanged. Live aria2 output is processed
as it arrives so the startup watchdog can recognize a healthy transfer.

See [measured results and development checks](docs/download-speed-benchmark.md).
Local simulations cannot establish a speedup on YouTube or overcome a saturated
connection, CDN limits, or authentication requirements.

### Fast fallback when aria2 stalls

Version 4.7 adds a startup watchdog for the aria2 acceleration path.

When aria2 is selected:

- connection timeout: 8 seconds
- transfer timeout: 15 seconds
- maximum tries: 2
- retry wait: 1 second
- if no download progress is observed within the first 10 seconds, aria2 is
  terminated and the video is retried with yt-dlp's native downloader.

This prevents the application from appearing stuck after yt-dlp prepares its
temporary cookie file for the external downloader.

The technical log line:

```text
Writing temporary cookies file to ...
```

is hidden from the GUI because it is an internal yt-dlp/aria2 implementation
detail rather than meaningful user progress.

### aria2 automatic fallback

Some YouTube/CDN media URLs may reject aria2's multi-connection HTTP request and
yt-dlp may report:

```text
ERROR: aria2c exited with code 22
```

aria2 defines exit code `22` as a bad or unexpected HTTP response header.

Version 4.6 handles this automatically:

1. try the selected multi-connection aria2 download;
2. if aria2 exits with an error, retry that video with yt-dlp's native downloader;
3. disable aria2 for the rest of the current job to avoid repeating the same failure;
4. if the native path then receives HTTP 403, use the existing HLS fallback.

The application still keeps native concurrent fragment downloading for DASH/HLS,
so disabling aria2 does not disable all parallel downloading.

### HLS fallback changes in v4.8

YouTube can omit `hlsManifestUrl` from `web_safari` responses. When this happens, yt-dlp can show:

```text
WARNING: Only images are available for download.
ERROR: Requested format is not available.
```

Version 4.8.1 no longer retries HLS three times; it performs one combined fallback attempt and one default-client attempt.

The fallback now:

1. uses the current yt-dlp client combination `default + web_safari`;
2. uses a broader HLS selector that supports both muxed HLS and separate
   HLS video/audio streams;
3. if that fallback still has no usable format, tries the default YouTube
   client once;
4. shows a clear authentication recommendation instead of only reporting
   `Requested format is not available`.

If this error repeats while Authentication is set to **None**, signing in to
YouTube in a supported browser and selecting that browser under Authentication
may improve the fallback.

## Filenames and duplicate handling

The saved filename is now:

```text
Video title.mp4
```

instead of:

```text
Video title [YouTubeID].mp4
```

The application does not overwrite an existing output file. It also keeps an
in-memory yt-dlp download archive for the current job, so the same video ID is
skipped if it appears again in that batch.

## YouTube authentication

By default, **Authentication** is set to **None**.

If YouTube returns an error similar to:

```text
Sign in to confirm you're not a bot.
Use --cookies-from-browser or --cookies for the authentication.
```

sign in to YouTube in one of the supported browsers and select it in the app:

```text
None
Chrome
Edge
Firefox
Brave
```

The app passes the selected browser to yt-dlp through `cookiesfrombrowser`.

The selected authentication source is saved in the application settings, but the project does not export a `cookies.txt` file itself.

When YouTube's anti-bot authentication error is detected during a batch, the application stops the batch immediately instead of continuing with the remaining URLs.

For large batches, the application also waits a randomized **5–10 seconds** between videos to reduce request bursts.

If a Chromium-based browser's cookie database cannot be read, fully closing the browser before retrying may help.

### Browser cookie database errors

For Chromium browsers, the app now scans common Windows profile locations and passes the
actual profile folder to yt-dlp instead of relying only on the browser default.

This includes common Stable/Beta/Dev/Canary-style profile locations for Chrome and Edge,
and Stable/Beta/Nightly locations for Brave.

If no cookie database can be found, the batch stops immediately instead of failing every
remaining URL. You can then:

1. make sure you are signed in to YouTube in the selected browser;
2. fully close the browser and retry if the cookie database is locked;
3. try Firefox; or
4. select **Cookies.txt** and choose a Netscape/Mozilla-format cookie file.

The app stores only the selected cookie file **path** in its config, not the cookie contents.

## HTTP 403 fallback

YouTube delivery behavior changes over time and some direct media URLs may return:

```text
HTTP Error 403: Forbidden
```

The application first tries the normal yt-dlp download path.

If that specific failure occurs, it automatically retries the affected video with an HLS / `web_safari` fallback.

This improves reliability but cannot guarantee that every future YouTube restriction can be bypassed. Keeping the project rebuilt with a recent yt-dlp version is recommended.

## Build note for PyInstaller 6.22+

Version 4.4 uses a permanent `YouTubeDownloader.spec` file to bundle FFmpeg,
FFprobe and Deno. This avoids command-line `--add-binary` path separator and
quoting issues on newer PyInstaller versions.

`build.bat` still creates:

```text
build/
dist/
```

at the same level as `build.bat`.

## Build from source

### Build requirements

The computer used to build the project needs:

- 64-bit Windows
- Python
- Internet access

### Build

Run:

```text
build.bat
```

The script will:

1. create a Python virtual environment
2. update pip
3. install the latest `yt-dlp[default]`
4. install PyInstaller
5. download portable FFmpeg and FFprobe
6. download portable Deno and aria2
7. bundle all required components
8. build the Windows executable

The output is:

```text
dist\YouTubeDownloader.exe
```

## Project layout

After building:

```text
YouTubeDownloaderPortable/
├── build.bat
├── main.py
├── prepare_runtime.ps1
├── YouTubeDownloader.spec
├── requirements.txt
├── README.md
├── README_vi.md
├── runtime/
├── build/
└── dist/
    └── YouTubeDownloader.exe
```

`build/` and `dist/` are created at the same directory level as `build.bat`.

## Run from source

After dependencies and the portable runtime have been prepared, run:

```text
run_source.bat
```

or:

```bat
.venv\Scripts\activate
python main.py
```

## Third-party software

This project uses or bundles third-party software including:

- yt-dlp
- yt-dlp-ejs
- FFmpeg / FFprobe
- Deno
- aria2c

See `THIRD_PARTY_NOTICES.txt` and the upstream projects for current license information.

## Responsible use

Download only content that you are allowed to download and use. You are responsible for complying with applicable laws, copyright rules, platform terms and the rights of content owners.


### aria2 regex fix in v4.13.1

Fixes the runtime error:

```text
missing ), unterminated subpattern at position 62
```

The aria2 console-progress regular expressions were accidentally double-escaped.
The percentage, speed, ETA and transferred-size patterns now use the correct
regular-expression syntax.


## Page-reload recovery and responsive UI in v4.14.1

This release continues directly from **v4.14**.

For YouTube's `The page needs to be reloaded` player response, the app waits
2 seconds and retries exactly once with a fresh `YoutubeDL` session. If the
same error persists, the batch stops and remaining queue rows are marked
Not downloaded instead of repeatedly sending failing requests.

The build script upgrades `yt-dlp[default]` with pip's
`--upgrade-strategy eager` so yt-dlp and compatible EJS dependencies are
updated together.

The aria2 watchdog now starts only when the aria2 process itself launches.

The window is also responsive: initial size is calculated from the display,
Settings reflow below a 980 px breakpoint, current-video wrapping follows the
window width, Download queue columns adapt on wide windows, and horizontal
scrolling remains available on compact windows.
