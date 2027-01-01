# gStone Sound Equaliser

I'm an old man, my hearing is shot. Too many years wearing headphones at work and home haven't helped: deaf in the left ear, some sound ranges not working. The price of listening to good rock music has to be paid.

Why a sound equaliser? You don't hear music, you feel it, and most PC/laptop sound is fairly flat, aimed at voice and playing compressed sound files. A sound equaliser lets you boost the various sound ranges to get things sounding just like you want.

So I looked into sound enhancement and sound equalisers. Oh for the days of WinAmp (those who know, know :-)). For what I wanted, most were overly complicated and too heavy on the CPU/GPU for my liking, which was noticeable during gaming. Yes, the old man still games.

Video games: oh the glory of cranking up the bass and giving those explosions depth. Don't complain when the neighbours are banging on the walls though. Tweaking the EQ can really improve the gaming experience.

So between my failing hearing and wanting a more balanced, dynamic sound, I designed this equaliser using the KISS method (Keep It Simple Stupid). It's a simple design, nothing flash. It just has to work.

**Usage:** The presets and Balance come ready to go. Change them to your liking, click **Save**, and you're done. You can change, save, and reset until you're happy.

If you think it can be improved, have a look in **Settings** and email me with your thoughts. Can't promise, but if it sticks to the KISS principle, I might add it.

More gStone apps: https://gstone-apps.github.io/

![gStone Sound Equaliser — Dark Theme](docs/screenshots/gstone-sound-equaliser-dark.png)
![gStone Sound Equaliser — Light Theme](docs/screenshots/gstone-sound-equaliser-light.png)

## Features

- **10-band equaliser & Left/Right Balance** (with a centre tick mark so it's easy to re-centre).
- **9 ready-to-use presets:** Warm Bass, Rock, Pop, Classical, Flat, Voice, Bass Boost, Treble Boost, and Late Night.
- **Smooth, click-free switching:** Changing presets gently fades in the new sound rather than snapping, with no clicks or pops.
- **Set-and-forget Save & Reset:** Tweak any preset or the Balance slider and hit **Save** to keep your settings. Hit **Reset** (with a confirmation check) to restore the defaults at any time.
- **One-click `EQ: ON` / `EQ: OFF`** to compare the sound instantly.
- **System tray & Auto Start:** Runs quietly in the background and can start automatically when you log in.
- **Light / Dark theme** and a built-in **Help / Guide** in Settings.

## Requirements

gStone Sound Equaliser runs on **PipeWire** and uses your distro's own **Calf** and **LSP** audio plugins (kept outside the AppImage so it stays small and works cleanly across distros).

Install them with your package manager before first run:

- **Debian / Ubuntu / Linux Mint / LMDE:**
  `sudo apt install pulseaudio-utils calf-plugins lsp-plugins-lv2`
- **Fedora:**
  `sudo dnf install pulseaudio-utils calf lsp-plugins-lv2`
- **Arch / EndeavourOS / Manjaro:**
  `sudo pacman -S libpulse calf lsp-plugins-lv2`

## Download & Run (AppImage)

1. Download `gStone-Sound-Equaliser-1.10-x86_64.AppImage` from the **Releases** page.
2. Make it executable (`chmod +x gStone-Sound-Equaliser-1.10-x86_64.AppImage`, or tick *Allow executing file as program* in your file manager).
3. Double-click to run.

Tested on Ubuntu 22.04+, Ubuntu 26.04, Linux Mint 21+, LMDE 7, Debian 12+, Fedora, and Arch.

## Support & Feedback

- **Email:** gstoneapps@protonmail.com

If you care to support my work, it would be greatly appreciated.

- **Buy me a coffee:** [ko-fi.com/fletchgstoneapps](https://ko-fi.com/fletchgstoneapps)

## Licence

GNU General Public License v3.0 (GPLv3). © Wayne Fletcher (gStone)

---

**How these apps are built:** I design and test every app myself, with Cursor and Grok Bot helping write and review the code. Every release is checked by two separate systems, tested on clean machines before it goes up, and the full source code is open on GitHub for anyone to inspect.
