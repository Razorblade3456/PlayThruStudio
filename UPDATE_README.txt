PLAYTHRU STUDIO — WINDOWS UPDATE

1. Close PlayThru Studio and wait for any current analysis or exports.
2. Extract the whole ZIP into a separate folder.
3. Double-click UPDATE_WINDOWS.bat. Paste the path of the existing
   PlayThru Studio app folder containing studio.py and START_PLAYTHRU.bat.
4. Review the displayed target and enter Y. Start the app from its
   existing folder after the updater reports success.

The update checks the package contents, prepares dependencies and backs
up replaced files under _update_backups\<timestamp>\files in the app
folder. It rolls back file changes if an update fails. Read any warnings
and use the backup if Windows also prevented a rollback.

Saved profiles, reference images, preferences, subtitle projects,
cached analysis, recordings, exports and model weights remain in their
existing locations. The updater reuses a working .venv and creates one
when needed. It checks or installs Python, FFmpeg, OpenCV, optional
AI/Whisper libraries, Ollama and Tesseract. Package installers may need
internet access and can show Windows prompts. No AI model downloads.

To update with core dependencies only, open Command Prompt in the
extracted folder and run:
    UPDATE_WINDOWS.bat "C:\Path\To\PlayThruStudio" -CoreOnly

If Windows blocks the batch or script, check the ZIP source and run it
only if you trust the package. The ZIP contains application source and
setup scripts. Install any model weights separately through AI Setup.

