# Sumo: stereo-to-mono for Ableton sets — design

Date: 2026-12-16 · Status: approved (v2: GUI + exe)

## Why

The user wants audio clips on chosen tracks to use true single-channel files: one waveform in Live, no effects baked in. Live's own route (Utility Mono, then Bounce in Place) leaves a stereo file with mono content and renders the track's effects. The user rejects both.

## Goals

- The user picks audio tracks in a Live 12 set. Every stereo clip on those tracks ends up pointing at a mono file.
- Clip settings (warp markers, gain, start/end, loop, fades, pitch) stay exactly as they were. Only the sample reference changes.
- The original set and the source audio files are never modified.

## Non-goals

- No effect processing, rendering or bouncing.
- No Max for Live device; no conversion while Live is open.
- No backup copies of the stereo sources (the user decided this).
- No multichannel (>2 ch) handling.

## Anti-goals (a failure even if it "works")

- Any write to the source audio or to the original `.als`.
- A clip that opens in Live with changed timing, length, warp or gain.
- Silently summing a real stereo source (phase loss) without telling the user.

## Approaches considered

1. **Python script, Live closed (picked).** Edit a copy of the `.als` (gzipped XML) and repoint the `SampleRef`s. Keeps every clip setting, handles any number of tracks, and needs no new installs. Downside: the `.als` format is undocumented and could change in a future Live version; the untouched original is the fallback.
2. **Max for Live device.** Rejected. The Live Object Model's `Clip.file_path` is read-only, and `create_audio_clip` only makes a *new* clip in an *empty* slot. Replacing would mean delete, recreate and copy each setting, and some settings (fades) can't be carried across.
3. **Convert, then relink by hand in Live.** Rejected: the user would redo the clip settings manually.

## Deliverable and interface

- **A double-clickable Windows `.exe`** (the user wants a "deliverable", not a script). Built with PyInstaller as a single file. Python is not needed to run it.
- **GUI: PySide6 (Qt).** The user picked it over Tkinter because they want it to look good, and accepts the larger exe (~100 MB+).
- **Visual style: "Clean light"**, chosen from three mockups (`.superpowers/brainstorm/…/visual-style.html`): warm off-white background (#fafaf9), black accent, white rounded panels with hairline borders (#e7e5e4), rounded status pills (green when a track is selected), Segoe UI. Styled with QSS.
- **One window, top to bottom:**
  1. Title "Sumo" and the subtitle "Pick tracks; clips keep every setting."
  2. **Set:** path field and *Browse* (file picker for `.als`).
  3. **Output:** path field and *Browse* (folder picker). Defaults to `<project>/Samples/Mono` once a set is loaded.
  4. **Track list:** a checkbox per audio track, with a pill showing its stereo-clip count. Tracks with 0 stereo clips are shown but can't be ticked.
  5. **Convert N clips** button, disabled while Live is running, nothing is ticked, or a conversion is in progress. A notice explains why it's disabled.
  6. **Log:** ✓ green (kept L / kept the non-silent side), ⚠ amber (summed: check phase; missing; skipped), and at the end the new set's path with an *Open folder* action.
- Conversion runs on a worker thread so the window stays responsive. A progress indication shows per file.
- **Output folder outside the project:** allowed, with a warning that the set will then hold absolute paths and break if that folder moves. Mono files inside the project get `RelativePathType` 3; files outside it get the absolute `Path` only (match what Live writes for external files: `RelativePathType` 0, empty `RelativePath`).

## Behaviour

- **Engine:** a plain Python module with no GUI code, also runnable as `python -m stereo_to_mono "<set>.als" --tracks 3,4` for testing. The GUI calls the same functions.
- **Live check:** refuses to convert while an Ableton Live process is running.
- **Clips covered:** on each chosen track, Arrangement clips, Session clip slots and take lanes.
- **Per source file** (deduplicated, since several clips can share one file):
  - **Missing:** warn and skip.
  - **Already mono:** skip. (The current test guitar, `78 GTR PRS 24 HVY1 (L).wav`, is already mono.)
  - **L and R identical** (sample-exact): keep L. Lossless.
  - **One channel is digital silence:** keep the other one. *(Builder's call: avoids the 6 dB drop of averaging.)*
  - **Otherwise:** write (L+R)/2 and list the file as a **warning** (possible phase loss).
  - **More than 2 channels:** warn and skip.
- **Output files:** `<output folder>/<original name> (mono).<ext>`, in the same format, sample rate and bit depth as the source. If two different sources share a name, add a number suffix.
- **Output set:** a new `<name> (mono).als` next to the original, numbered if one already exists. Each repointed `FileRef` gets:
  - `Path` set to the absolute path of the mono file;
  - `RelativePath` and `RelativePathType` as described under *Output folder outside the project* (type 3 is what Live writes for project files, checked in this project's backups);
  - `OriginalFileSize`, `OriginalCrc` and `LastModDate` updated to match the new file;
  - `DefaultDuration` and `DefaultSampleRate` unchanged, since the frame count and sample rate are identical.
- **Summary:** prints what was converted, skipped and warned about, and which new set to open.

## Constraints

- Windows 10, Python 3.12, numpy and soundfile are already installed.
- **New dependencies:** PySide6-Essentials (runtime, bundled into the exe; the full PySide6 meta-package adds WebEngine etc. and was dropped) and PyInstaller (build only). Both go in a project-local virtual environment, not the global Python. Pinned in `requirements.txt` and `requirements-dev.txt`.
- Tests use the standard library's `unittest`, because pytest is not installed. TDD for the engine: tests are written first, using small generated WAV fixtures and a minimal `.als` fixture. The GUI gets a smoke test (the window builds, and Convert is disabled with nothing ticked), not pixel tests.
- **Build:** one command (`build.bat`) produces `dist/Sumo.exe`.

## Builder's calls (made during the design check)

- **Lossy sources** (MP3/OGG): write a lossless WAV instead of re-encoding, so the conversion never adds a second generation of compression. Lossless sources (WAV/AIFF/FLAC) keep their format.
- **Frozen tracks:** shown but can't be ticked, with a note to unfreeze first. The frozen audio is Live's to manage.
- **Shared files:** only clips on the ticked tracks are repointed. Another track using the same file keeps the stereo original.
- The exe is named `Sumo.exe` and lives in `dist/`.

## Left to the builder

- How Live computes `OriginalCrc`. Find out whether Live accepts `0` or a mismatch by opening a converted set. If it doesn't, find the algorithm before shipping. *Evidence so far (Task 2 review):* Live itself writes `OriginalFileSize 0` and `OriginalCrc 0` for freshly recorded clips in the reference set, so `0` is very likely accepted. Task 9 confirms it.
- XML handling must keep everything outside the edited elements intact: attribute order, tabs, and the XML declaration.
- Whether to also update `.asd` analysis files. Expected answer: no, Live rebuilds them.
