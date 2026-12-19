# Recording kit

Two kinds of real-world audio make Sargam's claims testable outside the computer. Put every file you make
in `recordings/mine/` and tell Claude the file names. Nothing here is uploaded anywhere.

## Install once

**Audacity** (free): <https://www.audacityteam.org/download/>. It records from the laptop microphone and
exports the uncompressed WAV that Sargam reads. (Windows Sound Recorder saves .m4a, which Sargam cannot read.)

Audacity settings, once:

- Bottom-left **Project Rate (Hz)**: `44100`.
- Recording channels (Audio Setup → Recording Channels): `1 (Mono)`.
- Export: **File → Export Audio… → WAV (Microsoft), Signed 16-bit PCM**.

## A. Over the air (speaker → microphone), 3 files

The files in `recordings/to_play/` were made by `sargam play`.

1. Laptop volume about 70%, quiet room, nothing else playing.
2. In Audacity press **Record**, then double-click `ota_hi_bhupali.wav` so it plays through the speakers.
3. Stop recording about 1 second after it ends. Export as `recordings/mine/ota_hi_bhupali_air.wav`.
4. Same for `ota_hi_bhupali_slow.wav` → `ota_hi_bhupali_slow_air.wav` and `ota_seven_yaman.wav` →
   `ota_seven_yaman_air.wav`.

Optional, very useful: one more recording of `ota_hi_bhupali.wav` with the volume lower (about 30%) or with
the fan / a quiet conversation in the background → `ota_hi_bhupali_noisy_air.wav`.

## B. A human performance, 2 files

Sing (or hum, or play on any keyboard / harmonium / online piano) at any comfortable pitch. Exact pitch does
not matter; your first note becomes Sa. Hold each note about half a second; leave a clear one-second pause
where you see `(pause)`.

**File `sing_seven_bhupali.wav`** (a Raag Bhupali program that prints `7`):

```text
Sa Re Ga Pa Dha Sa'        (the aaroh: up the scale to the upper Sa)
(pause)
Sa Re Re Ga
(pause)
Pa Pa Sa
(pause)
Sa
```

Sa Re Ga Pa Dha are the first five notes of a major scale minus the fourth (on a piano from C: C D E G A,
and upper Sa is the next C). `Pa Pa Sa` goes *down* from Pa to Sa.

**File `sing_scale_bhupali.wav`**: just the aaroh and avroh, slowly, twice:
`Sa Re Ga Pa Dha Sa' (pause) Sa' Dha Pa Ga Re Sa`, then the same again.

That's all. Send the files when you have them; everything else keeps moving meanwhile.
