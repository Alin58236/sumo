**Sumo** turns the stereo clips on the tracks you pick into true mono files, and writes a new Live set that uses them. Warp, gain, fades and every other clip setting stay exactly as they were.

<p>
  <a href="https://github.com/Alin58236/sumo/releases/download/v{{VERSION}}/Sumo-{{VERSION}}-Windows-Setup.exe"><img src="https://raw.githubusercontent.com/Alin58236/sumo/main/docs/assets/download-windows.svg" alt="Download for Windows" width="300" height="64"></a>
</p>

### Which file do I need?

| Your computer | Download | What it does |
|---|---|---|
| **Windows** | [`Sumo-{{VERSION}}-Windows-Setup.exe`](https://github.com/Alin58236/sumo/releases/download/v{{VERSION}}/Sumo-{{VERSION}}-Windows-Setup.exe) | Installs Sumo for your user (no admin needed), with a Desktop shortcut and a Start menu entry |
| **Windows (portable)** | [`Sumo-{{VERSION}}-Windows-Portable.exe`](https://github.com/Alin58236/sumo/releases/download/v{{VERSION}}/Sumo-{{VERSION}}-Windows-Portable.exe) | The whole app in one file: no install, just run it. Starts a little slower |

Requires **Windows 10 or 11** and sets made in **Ableton Live 12**. Nothing else to install.

### How to use it

1. Save your set and **close Ableton Live**. Sumo won't convert while Live is open, so Live can't overwrite its work.
2. Open **Sumo**, click **Browse** next to *Set* and pick your `.als` file.
3. Tick the tracks you want in mono. Each track shows how many stereo clips it has.
4. Click **Convert**. Sumo writes the mono files to `Samples/Mono` inside your project, plus a new set, `<your set> (mono).als`, next to the original.
5. Open the `(mono)` set in Live.

How Sumo decides what "mono" means for each file:

- **Left and right identical:** keeps the left channel. Lossless.
- **One side silent:** keeps the other side.
- **Real stereo:** sums both sides, (L+R)/2, and flags it with ⚠.

Your original set and audio files are never changed, and running Sumo again never overwrites earlier results.

### First launch

Sumo isn't code-signed yet, so Windows warns once:

- "Windows protected your PC" → **More info** → **Run anyway**

To uninstall, use **Apps & features** in Windows Settings.

> [!TIP]
> Listen to every clip Sumo marks with ⚠. Summing a real stereo source, such as a room mic pair or a wide synth, can thin it out or cancel parts of it.

> [!NOTE]
> Not yet tested in Live: **MP3 clips**. MP3 decoders differ in how they trim the start of the audio, so compare a converted MP3 clip's timing with the original before relying on it.

---
