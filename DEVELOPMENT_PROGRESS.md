# Development progress

## Starting point

Commit `ca833fa` already contained Find Best Thumbnails, Rank Highlights, the Shorts text editor, a text timeline, saved and built-in text styles, and shared libass text rendering for preview and export. The previous session had verified the FFmpeg export coverage but had not completed a live Ollama run or a browser end-to-end pass.

## Implemented in this session

- Image Reveal imports PNG, JPEG and WebP. Projects store the imported image identifier and the source-timed reveal settings. The editor supports multiple reveals, a draggable track, adjustable edges, Fit and Fill, vertical background blur, position and size, game-audio modes, and an optional end on the image. Defaults are 0.5 seconds of fade, 3 seconds of display, Fit, continued game audio and a return to footage.
- The normal clip exporter and the mascot exporter use the same image composition code as the preview. Image Reveal timing maps through existing Reveal freeze frames. Audio attenuation runs before sound effects are mixed.
- The preview toolbar groups Save Current Frame with the frame and five-second navigation controls. Frame stepping reads original presentation timestamps and carries the selected timestamp through to Save Current Frame.
- Assistant rating requests allow more time for a cold Ollama load and limit the score to half-point increments. Existing text and AI controls remain in the clip workflow.

## Verification

- All 55 Python tests passed. Image Reveal coverage includes PNG, JPEG and WebP imports, multiple fades, fade and mute audio modes, an image ending the export, blurred vertical framing, text layers, subtitles, mascot composition, Reveal zoom and freeze timing, a sound cue, and a variable-rate frame step followed by an exact PNG capture. The suite also exercises Footage Cleaner exports and source preservation.
- An AOT3 Part 11 recording stepped from 25.416667 s to 25.433333 s and saved a 1724 × 1080 frame. A six-second 1080 × 1920 export with Image Reveal and text retained one audio track and decoded successfully with FFmpeg.
- JavaScript control tests used a simulated DOM to check text dragging and resizing, style persistence, project restoration, text timeline trimming, Image Reveal timeline movement and preview audio gain. A full browser click-through remains open. Headless Edge timed out, and the browser automation provider could not open the isolated local preview.
- The installed Qwen 2B model completed both Assistant jobs on AOT3 Part 11. The cold thumbnail run took 244.38 seconds and returned two candidates rated 8.0 and 7.0 at 21.666667 s and 31.000000 s. The warm ranking of two clips took 4.19 seconds and returned 10.0 and 7.5. Earlier cold runs exceeded the old timeout during model startup and image processing. Live browser end-to-end Assistant and layout checks remain open.

## Studio 2.0

### Audit and checkpoint

The checkpoint stores the Git history and the uncommitted Image Reveal work separately in `.venv/pre-2.0.bundle` and `.venv/pre-2.0-working-tree.zip`. The audit found existing Cleaner decode validation, stream-copy and hardware fallback, reconnectable scan/export jobs, and source-timed editing tracks. The Git updater, offline tutorials, manual thumbnail comparison and optional AI match verification were missing. The Windows ZIP builder also omitted modules required at application startup.


### Editing, exports and Cleaner

- Fixed the subtitle export guard to compare the same settings shape on both sides of the asynchronous save. Added cancellation and playback validation to clip and mascot exports, including joins when confirmed removals intersect a Short. Generic job polling now retries transient status failures without resubmitting the job.
- Tried moving a whole-frame rejection ahead of Cleaner tile calculations. An initial pair took 7.469 s before and 5.937 s after, but three alternating before-and-after runs on the same AOT3 excerpt measured medians of 3.264 s and 3.269 s with identical intervals. Restored the original matcher because the gain did not repeat. A 76-minute AOT3 Part 6 validation scan returned 13 confirmed detections plus 14 review candidates with 10 active references. Visually verified the 3673.5–3681.8 s section against Loading Screen 7.
- The final scan with the original matcher took 283.515 seconds. Its process tree peaked at 255.8 MiB of resident memory, including decoding processes. The cached scan took 0.235 seconds and returned identical confirmed and review sections.
- Kept pending autosaves associated with their original recording when switching media. The update flow flushes the current project and subtitle changes before leaving the editor.
- Corrected the classification of FFmpeg errors after an audio-only retry. A video DTS error was attributed to the previous audio failure, bypassing Precise Export. The regression reproduces the two errors in order and verifies a playable 10-second fallback with two audio tracks.
- Verified a real AOT3 source of 4568.267 seconds remained 4568.267 seconds with its original audio track after a 19.359-second stream copy without removals. A separate 23-second excerpt containing the verified loading screen exported to exactly 14.7 seconds with audio after a precise cut.
- Exported the same full 76-minute recording with the verified 8.3-second loading-screen removal. Fast Export selected the NVENC precise fallback. It finished in 739.516 seconds and FFprobe reported the expected 4559.967 seconds with one playable, synchronized audio track. The start, join and tail decoded successfully. The source file's size and modification time were unchanged.

### Settings, tutorials and updates

- Added 17 searchable offline tutorials, with shortcuts from editing and review controls. Updates show the branch version, commit, check time, recent commit notes, and installation status. Automatic checking is optional and installation requires an explicit restart action.
- The updater fetches the configured upstream and stages a dependency check before a fast-forward. It refuses a dirty checkout, divergence, tracked changes to personal-data paths, and updates during an active job. A verified restart uses the same loopback port. If the new version fails to start, the updater can switch to the saved recovery branch without rewriting the tracked branch.
- Tested a real fast-forward and HTTP startup using a disposable clone and bundle upstream. Six personal files were preserved byte for byte. Fixture checks covered a failed fetch, uncommitted changes, interrupted preflight, and failed-startup recovery. The Windows sandbox blocked the Git shell used by local repository transport, so the disposable tests use Git’s built-in bundle transport.

### AI Content Assistant

- Added comparison of two to four local screenshots, a rating for the manually selected range, and an explicit AI Second Opinion button beside Cleaner references. The second opinion is advisory and does not drive removal decisions. Ordinary scans and exports do not call Ollama.
- Live Qwen 2B on AOT3 rated two distinct screenshots in 222.64 s on a cold start, two highlights in 7.20 s once loaded, and scored a frame-versus-reference example in 2.31 s. The model called its evidence identical, illustrating that high similarity scores can overstate certainty. A warm thumbnail search took 23.95 s. The four repeated jobs returned their cached results in 0.26–0.31 s.

### Regression and review

- All 62 Python tests passed in 99.931 seconds on the final run. The JavaScript harness verified subtitle export with text and image effects, recovery after a transient status failure, and the offline tutorial inventory. All frontend JavaScript passed syntax checks. The staged Windows ZIP had 85 entries and passed the startup dependency check.
- The controlled Cleaner run detected both references in three consecutive uncached scans, with identical boundaries, then replayed the cached results. A synthetic three-hour recording returned the expected loading screen near the end. The rotating, shifting, varying-brightness reference remained one continuous match. A new HTTP client reconnected to a running scan without duplicating the job and retrieved identical results after completion.
- In Edge, imported AOT3 footage, stepped one original frame, and saved two separate 1920 × 1080 PNGs at 00:00:00.033. Both decoded successfully. Verified the context help, tutorial search and installed version display. Fixed the contextual Settings entry point to also load update information. Complete browser workflow and desktop-width coverage remain open. The optional Playwright suite was unavailable in this environment.
- The updater was exercised with a disposable Git upstream. An in-app installation over authenticated GitHub transport remains untested.

## Editor experience and quality of life

### Editing controls and timeline

- Moved clip creation, start and end marking, split, delete, history and export beside the frame controls. Added a single Help button that opens the existing searchable tutorials. Updated the editor tutorials with range selection, shortcuts and transitions.
- Manual highlights can use the current marks or a Shift-dragged source range. The edited timeline keeps source splits and removals in the project and displays the shortened clock alongside source time. Instant cut is the default. Fade to Black uses half of the selected duration on each side of the join without adding frames. With Ripple Delete off, the source gap stays visible for editing. Playback and export still skip the removed footage.
- Filmstrip zoom now reaches a two-second view on long recordings. It stays centered on the playhead where the source allows it. The strip requests only visible thumbnails, fills them progressively near the playhead, caches up to 96 in memory, and pauses new requests during playback or scrubbing.

### Text, Image Reveal and export

- Double-click a text box or choose Add Text to type on the video. Text supports four resize handles, arrow-key movement, line and letter spacing, and bold or italic formatting for selected words. Drag guides use the canvas edges, center lines and other visible text boxes. Alt bypasses the guides. The settled preview and export share the libass renderer.
- Vertical Image Reveal now defaults to a sharp, fitted foreground over a blurred copy of the same image. Its background uses the gameplay blur-strength setting. The complete composition fades together.
- Compatible effect-free manual edits use packet-verified Stream Copy. Other edits use the existing source-timed composition and a validated segment join. Cutting through an effect removes the part inside the cut. The remaining portions keep their source timing. Manual joins verify the output duration, audio alignment, decoded audio and playback near the cuts.

### Validation

- In Edge, imported an AOT3 recording of 76 minutes without a scan, created a 45-second highlight, split it at 5 and 10 seconds, removed the middle segment, and verified Undo and Redo. Set Fade to Black to 0.5 seconds and exported a 40.000-second, 1920 × 1080 clip with stereo AAC. FFmpeg decoded the complete export.
- Verified direct two-line text entry, dragging a text box, displaying two independently positioned overlays, the 9:16 layout, and searching Help for split instructions. Checked both the compact and three-column layouts in Edge. On the long recording, maximum zoom showed the window from 4.000 to 6.000 seconds around the 5.000-second playhead and loaded live thumbnails. Set End placed the boundary at 5.000 seconds.
- A controlled six-second edit took 0.829 seconds with packet-verified Stream Copy and 4.656 seconds with the render-and-join path in one paired run. The copied file measured 6.021 seconds, within one AAC packet of the requested length. A no-cut manual copy of the full 76-minute AOT3 recording took 14.515 seconds and retained its full duration. These are local measurements.
- All 66 automated tests passed in 76.109 seconds. Regressions cover a keyframe-aligned edit, two ripple cuts, fade frames and audio timing, vertical Image Reveal background in preview and rendered pixels, both aspect ratios, and text placement in preview and export. JavaScript syntax, startup dependencies and Git whitespace checks passed. A long manual export with several effect layers and a complete browser interaction pass on a separate laptop and desktop remain unverified.

## Arcade continuation and editing convenience

- Recovered the completed Arcade work on commit `3ffea4b` and verified the interrupted AOT3 9:16 export. FFprobe reported 3.000 seconds at 1080 × 1920 with stereo AAC, and FFmpeg decoded it end to end. Corrected light-theme contrast on the profile selector.
- Added one timeline snap calculation with a seven-pixel tolerance, shared by playhead and overlay moves. Clicking selects an unselected highlight. Dragging it before selection scrubs and keeps its boundaries. Resizing still uses the handles. In the browser, an unselected drag moved the playhead from 0.000 to 4.000 seconds and kept the 0–8 second clip unchanged.
- Defaulted new text to a size of 24 and added presets and custom values. New numerical sizes use the shorter canvas edge so their export pixel size stays consistent between 16:9 and 9:16. Legacy percentage-based text and saved presets retain their existing sizing. Verified 24 and a custom 37 in the browser without moving the playhead.
- Added audio-only extraction to the existing Sound Library. Verified browser audition and WAV creation for a 0.900-second selection, and verified playable PCM, categorization and favorites with a controlled fixture.
- Extended the existing Image Reveal schema into Media Reveal. Images keep their stored settings. Video trim, fades, positioning, vertical backgrounds, and separate gameplay and reference levels use the existing composition and audio mix. Reference audio starts muted. A video reference points to its original local file and needs it to remain available. Browser formats that need conversion use a bounded reference-only proxy.
- Moved the original Cleaner export controls into the review panel when there are detections or confirmed cuts. Docked existing editing controls beside the preview at wide widths and below the sticky player at smaller widths.
- Verified the complete review export flow in the browser. Cleaner found three matches in the 8-second fixture. After one confirmation the review panel showed 1.200 seconds removed and 6.800 seconds expected. Precise Export produced 6.800 seconds with one decoded audio track. The vertical Media Reveal and text export decoded at 8.000 seconds with one audio track. A saved frame decoded as a 640 × 360 PNG.
- Tested the browser at 1440 and 960 pixels. At the smaller width the live player stayed visible during font changes and the document had no horizontal overflow. A text overlay snapped to 0.000–3.000 seconds and the playhead snapped to its end. A separate drag of a selected highlight moved both boundaries together.
- Extracted a 3.000-second, 48 kHz stereo WAV from the 76-minute AOT3 recording in 0.295 seconds in one local run. The Windows update package staged successfully and its bundled application passed the core startup check.
- Passed all 70 automated tests in 173.828 seconds. New coverage includes a trimmed video reveal in 9:16, reference preview conversion, audio mixing and source-aligned fades, WAV catalog integration, and equal numerical font sizing across aspect ratios. JavaScript syntax and Git whitespace checks passed.
