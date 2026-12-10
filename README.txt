PLAYTHRU STUDIO v0.3 — Local gameplay highlight editor

WINDOWS QUICK START
Run SETUP_WINDOWS.bat, then open START_PLAYTHRU.bat in a fresh window.
Setup uses winget for Python 3.12 and FFmpeg. It installs the core, AI
and subtitle Python requirements in a project-local .venv. Internet is
needed only for missing dependencies.
For manual setup, put ffmpeg and ffprobe on PATH or in bin next to studio.py,
create a virtual environment and install requirements-ai.txt in it.
Start with .venv\Scripts\python studio.py. Keep the console open.

DETECTION AND REFERENCE LIBRARY
General Mode is the first-run default. Its 3 fps movement/scene analysis
and selected audio track rank 30-, 45- or 60-second windows as before.
Pick a game above Import gameplay to use only that profile's references.

1. Open Reference Library. Type a game name and click Create profile, or
   select Valorant in the main selector and open its empty library.
2. Upload one or more full gameplay screenshots (PNG, JPG or WEBP).
   For each screenshot, drag a tight HUD crop around a distinctive icon.
   Avoid plain colors, animation effects and changing text or backgrounds.
3. Choose Scan region, then drag a box where the icon can appear.
   Allow room for mild changes in HUD size and position. A smaller region
   speeds up scanning and avoids matching lookalike icons elsewhere.
4. Enter the actual event label and save. Repeat for each queued image.
   Alternate appearances can share a label. Use separate reference evidence
   for Ace, Clutch or Victory. Edit a card to change either rectangle or label.
5. Advanced detection settings apply to the active game. Higher thresholds
   require closer visual matches. Default margins are 20s before and 10s
   after. Optional activity scoring uses a second pass for ranking clips.
   Settings, screenshots and last selection persist in library.sqlite3 in
   %USERPROFILE%\PlayThruStudio. PLAYTHRU_DATA overrides this location.

PYTHON DEPENDENCIES
The launcher prefers .venv\Scripts\python.exe in the app folder. When
that is absent, it falls back to a Python on your PC. The launcher and
AI Setup display the exact executable in use. If you see a missing
package message, close the app, run SETUP_WINDOWS.bat from the copy you
intend to use, then reopen that copy's launcher. If needed, run
.venv\Scripts\python.exe studio.py --check-dependencies in that folder.
The setup installs Python packages into the app's .venv. It leaves all
installed model weights and stored app data in their existing locations.
Use SETUP_AI_WINDOWS.bat if you also need the optional Ollama runtime.

LOCAL AI AGENT
General Mode and game profiles work independently of AI packages and models.
For AI, run SETUP_AI_WINDOWS.bat, start Ollama, then select AI Agent in the
main detection selector. Open AI Setup for hardware, model inventory and a
real arithmetic/image check. Each Install button asks before downloading.
The Qwen3-VL Instruct tags are local quantized models. Express and Fast
use 2B, while Balanced and Deep Analysis use 4B. A model override applies
to all presets.
On AMD Windows systems, START_PLAYTHRU_AMD.bat starts a dedicated local
Ollama server with Vulkan available and one model/one request at a time.
It uses the installed model files and stops with the app. Close other
Ollama sessions if they are holding unused weights. Run the probe to
measure your actual hardware. The probe shows elapsed time,
generation rate and Ollama's loaded model/VRAM allocations. Zero reported
VRAM indicates CPU allocation. Windows driver/backend support varies.

Import a recording, select the content type and one or more categories,
enter your request, choose the desired count and duration, and Analyze video.
For example, request the quiet reunion dialogue and exclude the racing scene.
The selected source audio track supplies dialogue. Hybrid progress shows
candidate and screenshot counts, elapsed time and a rate-based estimate
after it has measured candidate processing. Choosing No audio runs
visual-only analysis. Suggestions include a frame, title, category, review
score, explanation and available transcript. Scores measure model relevance.
V1.0 CINEMATIC REVIEW
Open Cinematic Extractor after importing a recording. Detect cutscenes
suggests ranges from sustained letterboxing or, when that cue is absent,
quiet audible scenes between visual cuts. If you have a matching game
profile, select it to exclude confirmed gameplay HUD activity. Review
the suggested start and end times and approve the regions you want.
You can also add a range from the clip editor. Save review stores the
approved regions for this version of the recording. Combine & export
creates a chronological MP4 with the selected original audio track.

Use Highlight source to scan the entire recording, only approved
cinematics, or sections outside the approved regions. Screen for
highlights separately from exporting the complete cutscenes. Use Save
current frame while a preview is displayed to save a PNG from the video.
Automatic subtitles stay disabled until enabled for your session. Save
as default appearance applies your preferred caption styling to new
subtitle clips. Playback overlays are separate from the original video.

AI screening can skip obvious black screens, repeated transitions, prolonged
silent still images and recognizable loading or menu text. For scans using a
reference profile, labels such as Loading Screen, Main Menu or Pause Menu can
identify unwanted footage. Low movement alone does not exclude a scene.
If the AI returns fewer clips than requested, Find more highlights continues
through unused candidates when available. The Live Activity Monitor shows
search counts and reasons footage was skipped.
Use the clip editor to check and adjust boundaries before exporting.

PySceneDetect examines a bounded 2 fps video stream. Whisper Small uses
CPU INT8 in a separate process that exits before vision inference starts.
Low Memory Mode uses three threads, one decoding beam, 45-second chunks,
smaller frame samples and a 3,072-token context. The standard mode uses
five threads and 90-second chunks. The AI card displays available RAM,
Windows dedicated GPU usage when available, processor and the current stage.
Hybrid AI is the default. It scans the full recording using General Mode's
motion, audio and scene signals, then asks Qwen to judge shortlisted moments.
Express starts at 10 candidates / 2 frames each, Fast at 20 / 3, and Balanced
at 40 / 4. Limits, dialogue screening and an optional HUD profile are under
Advanced Hybrid settings. Quiet categories reserve room in the shortlist.
Auto transcribes relevant chunks for dialogue-capable categories. Transcript
first transcribes the full selected track before candidate screening and
can surface quiet spoken moments. Off skips Whisper. A selected game profile
adds confirmed HUD evidence and prioritizes its events in the shortlist.
If an AI response is invalid, the app retries it twice and continues
past candidates it still cannot evaluate. The recovery panel lists the
incomplete time ranges. Retry there to reuse valid analysis already saved
for the same request. General Mode suggestions are labeled separately
whenever an incomplete AI scan needs them. Technical diagnostics are in
%USERPROFILE%\PlayThruStudio\cache\ai-diagnostics.log (or PLAYTHRU_DATA).

Lightweight screening can miss scenes. Deep Analysis retains the broader
whole-recording sampling and refinement pipeline. No model has editing or
shell tools. Only validated video frame and transcript IDs anchor clips.
Cancel analysis to stop the worker. Completed scene, transcript and visual
observations remain available for the next scan. Matching ranking and
review results are also reused. Sustained pressure unloads the model and
restarts from available cache after memory recovers. If 4B starts below
4.5 GiB available RAM or runs into memory pressure, the app announces its
switch to the installed 2B model. The 250 MiB hard stop remains in place.
Changing the request or ratings reruns ranking and refinement from the available cached evidence.

The default AI folder is %USERPROFILE%\PlayThruStudio\ai. AI Setup can
select a local SSD folder for Whisper and the SQLite evidence cache. Changing
folders selects a new cache. To move Ollama weights separately, configure
OLLAMA_MODELS in Ollama's environment and restart Ollama. User settings and
clip ratings stay in ai.sqlite3 inside PLAYTHRU_DATA. Love It, Decent and
Skip affect future category weighting. Review, edit or reset ratings in AI
Setup. Video analysis runs offline using an already installed local model at
127.0.0.1:11434. Cloud-tagged and remotely hosted models are rejected.

Sampling can miss short events. Check transcriptions and AI interpretations
against the preview. Timing, RAM and VRAM depend on model, codec, settings,
background applications and scene complexity. See the V0.3 test report.

AUTOMATIC SUBTITLES
Automatic Subtitles starts off. Import and select a clip, then turn it on
in the preview panel. Pick a method and click Generate subtitles.

- Screen Detection uses Tesseract and its English language data. On
  Windows, install it with: winget install --id UB-Mannheim.TesseractOCR -e
  Click Select screen region and draw a tight rectangle around the
  original captions. Tesseract samples the selected clip at 4 fps.
  Repeated text is held as one cue, and words share its display time.
- Audio Detection uses the existing Faster Whisper Small model from AI
  Setup and the selected original audio track. It runs locally using CPU
  INT8, and does not need the Ollama runtime or vision weights.

Click a word to edit it. Times in the editor are seconds from the start
of the clip. Insert or delete words and use Save corrections to keep the
text and appearance for this exact source and trim range. Generate a
preview and play or seek to review the live subtitle overlay. Export
saves the current edits and burns them into either aspect ratio using
FFmpeg's ASS filter. Turning the toggle off exports without a new layer.

OCR timings are approximate. Very short captions may fall between samples.
Source text already burned into the pixels remains visible. Whisper text
also needs review on unclear audio. Subtitles are not translated.

LIVE ACTIVITY MONITOR
Open Live Activity Monitor above the workspace while a job runs or after
it finishes. The log shows real tool events, interim match discoveries,
transcribed or recognized text, warnings and valid cache hits. Timing is
an estimate from measured job progress. System counters show available
readings for RAM, CPU, the busiest GPU engine and dedicated GPU memory.

Expand Technical details to view the latest Ollama prompt, recent images
actually sent to the model, and the model's streamed output. Raw AI output
is displayed as text and can be incomplete or incorrect. A cache-only job
has no new prompts or images. The monitor keeps recent events in memory
and stops polling after you collapse it. No additional model is required.

REVIEW AND EXPORT
Import an MP4 or MKV (also MOV, M4V and WebM) via picker or full file path.
Select an audio track and scan. Profile scans sample at 5 fps and compare
grayscale crops at three sizes within each reference's normalized region.
Timeline marks show detected timestamps, labels and scores on hover.
A persistent symbol counts once until its score falls below the release
threshold. Very short flashes, back-to-back identical indicators, altered
aspect ratios or animated HUDs can be missed. Background details can match.
Scores express similarity or ranking strength, not probabilities.

Select a suggestion or enter your own timestamps (seconds or HH:MM:SS.mmm).
Move the clip on the timeline or use shift buttons. Generate preview after
adjusting times, audio, fit/crop or orientation. Export H.264 MP4 at 1920x1080
or 1080x1920 with the selected original track re-encoded to stereo AAC.
Clips must be 0.25–180 seconds. Exports stay in the exports subfolder.
Previews older than seven days are cleaned on startup.

TESTING
Run .venv\Scripts\python -m unittest discover -s tests -v
Optional Windows browser check: install playwright in the test environment,
install Edge, then run python tests/browser_workflow.py.
Optional benchmark: install psutil, then run python tests/benchmark_scan.py.
See TEST_REPORT.txt for tested conditions and remaining limitations.

MASCOT STUDIO
Import a recording or select a generated highlight. Open Mascot Studio and use
Preview selected clip. Drag Remy on the video and insert reactions at the
playhead. Drag timeline markers or edit the time beside a cue. Export with
mascot uses the editor layout, selected audio and enabled clip subtitles.
Entire imported video uses the whole recording and skips clip subtitles.
The transparent MOV contains only a 128 x 128 alpha sprite at 12 fps.

Use the advanced library controls to import a local JSON file. An alternate
rig palette uses {"name":"Dusk","skin":"#d8aa92","accent":"#54879a"}.
For custom artwork, use name and sheet (PNG data URL, 1536 x 1280).
Rows correspond to the ten library poses; each row contains twelve 128px
square frames. A new motion uses name and strip (1536 x 128 PNG data URL).
Start and end external strips at neutral. Imported raster artwork retains
its baked colors. Remy's editable clothing layer supports all six colors.

EDITING WORKSPACE
Import a recording to play it directly. The browser chooses its decoder.
Generate preview creates a reusable proxy for the current trim, framing,
quality and audio track. Select Original to keep using source playback.
360, 480 and 720 refer to the shorter output dimension. On Windows,
large-source proxies try D3D11VA decoding and retry in software if needed.
Final exports read the source recording.

Open Editing timeline and project for the video, effects, subtitle, mascot,
audio and sound-effect tracks. Drag across a track to scrub. Sample visible
footage reads one thumbnail and up to twelve seconds of audio at the playhead.
Split creates two source ranges accessible with Previous/Next highlight.
I/O set in/out, S splits, comma/period step by nominal frame duration,
Space plays or pauses and F enters fullscreen. Ctrl+Z and Ctrl+Shift+Z undo
and redo. Place one Tap or Chime at the playhead. Volume, picture zoom and
framing apply to the standard and mascot exports.

Local projects reopen source files by path and check the source revision.
Save named project makes a checkpoint; committed edits also autosave.
