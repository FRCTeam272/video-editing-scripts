# Video Scripts

A set of small tools for turning a recorded talk (camera video + slide deck)
into a finished video.

| Script | What it does |
|---|---|
| `slides_to_png.py` | Turns a PowerPoint, PDF or Google Slides deck into one picture per slide |
| `slide_video_composer.py` | Puts the slides and the presenter's camera together into one video |
| `audio_combiner.py` | Takes the sound from two cameras and keeps whichever is louder at each moment |
| `frame_boost.py` | Makes a video smoother by raising its frame rate (for example 30 → 60 fps) |
| `video_minifier.sh` | Makes edit-friendly copies of videos for the OpenShot video editor |

You don't need to know how to program to use these. You will type a few
commands into a **terminal** (a window where you type commands instead of
clicking). This guide walks you through each step.

> **Credit required:** these scripts are free to use, but you **must give
> credit to JakeGads and FRCTeam272** when you use them. This includes
> any video you publish that was made with them. Putting this line in
> your video description or end credits is enough:
>
> *Made with video-scripts by JakeGads and FRCTeam272*
>
> See [Credits and license](#credits-and-license) for details.

---

## Contents

1. [One-time setup](#1-one-time-setup)
2. [Opening a terminal in the right place](#2-opening-a-terminal-in-the-right-place)
3. [A typical workflow](#3-a-typical-workflow)
4. [Script guides](#4-script-guides)
   - [slides_to_png.py](#slides_to_pngpy--slides-into-pictures)
   - [slide_video_composer.py](#slide_video_composerpy--slides--camera-into-one-video)
   - [audio_combiner.py](#audio_combinerpy--best-sound-from-two-cameras)
   - [frame_boost.py](#frame_boostpy--smoother-video)
   - [video_minifier.sh](#video_minifiersh--edit-friendly-copies-for-openshot)
5. [Troubleshooting](#5-troubleshooting)
6. [Credits and license](#credits-and-license)

---

## 1. One-time setup

You only need to do this once per computer.

### Step 1: Install Python

Python is the program that runs the `.py` scripts. You need **version 3.10
or newer**.

- **Windows:** Download it from <https://www.python.org/downloads/>. When
  the installer opens, **tick the box "Add python.exe to PATH"** before
  you click *Install Now*.
- **Mac:** Download it from <https://www.python.org/downloads/> and run
  the installer.
- **Linux:** Python is usually already installed.

To check that it worked, open a terminal (see [section 2](#2-opening-a-terminal-in-the-right-place))
and type:

```
python --version
```

You should see something like `Python 3.12.4`. On Mac and Linux, if
`python` isn't found, use `python3` instead, here and everywhere else in
this guide.

### Step 2: Install FFmpeg

FFmpeg is a free program that does the actual video and audio work. Every
script except `slides_to_png.py` needs it.

- **Windows:** Open a terminal and type:
  ```
  winget install ffmpeg
  ```
  Close the terminal and open a new one afterwards.
- **Mac:** Install Homebrew from <https://brew.sh> (follow the
  instructions on that page), then type:
  ```
  brew install ffmpeg
  ```
- **Linux (Ubuntu/Debian/Pop!_OS):**
  ```
  sudo apt install ffmpeg
  ```

To check that it worked, type `ffmpeg -version`. You should see several
lines of text starting with `ffmpeg version ...`.

### Step 3: Install LibreOffice (only for PowerPoint files on Mac/Linux)

`slides_to_png.py` needs LibreOffice to read PowerPoint files, **unless**
you are on Windows with Microsoft PowerPoint installed. You don't need it
for PDFs or Google Slides.

Download it free from <https://www.libreoffice.org/download/>.

### Step 4: Install the Python add-ons

Open a terminal **in this project's folder** (the folder that contains
this README) and type:

```
python -m venv env
```

This creates a private space called `env` for the add-ons, so they don't
interfere with anything else on your computer. Then turn it on:

- **Windows:** `env\Scripts\activate`
- **Mac/Linux:** `source env/bin/activate`

You'll see `(env)` appear at the start of the line. Now install the
add-ons:

```
pip install -r requirements.txt
```

**Windows + PowerPoint users** can also install this for the best slide
quality:

```
pip install pywin32
```

> **Remember:** each time you open a new terminal to use these scripts,
> run the "turn it on" command above (`env\Scripts\activate` or
> `source env/bin/activate`) first. If you don't see `(env)`, it isn't on.

---

## 2. Opening a terminal in the right place

The commands below assume your terminal is "in" the folder that holds your
files. The easiest way to get there:

- **Windows:** Open the folder in File Explorer, click the address bar at
  the top, type `cmd` and press Enter.
- **Mac:** Right-click the folder in Finder and choose
  *Services → New Terminal at Folder*.
- **Linux:** Right-click inside the folder and choose *Open in Terminal*.

### Tips for typing commands

- **File names with spaces need quotes.** Type `"My Talk.mp4"`, not
  `My Talk.mp4`.
- **You don't have to type long paths.** Type the start of the command,
  then drag a file from your file browser into the terminal window and
  its full path appears.
- **Script location:** in the examples below, `scripts/slides_to_png.py`
  means "the script inside the `scripts` folder of this project". If your
  terminal is somewhere else, drag the script file into the terminal
  instead of typing its name.
- **Every script has built-in help.** Add `--help` to see all its options,
  for example: `python scripts/frame_boost.py --help`
- **To stop a script** while it's running, press `Ctrl + C`.

---

## 3. A typical workflow

Here's how the scripts fit together for a recorded presentation:

1. **Turn the slide deck into pictures** with `slides_to_png.py`.
2. *(Optional)* If you filmed with two cameras, **combine their sound**
   with `audio_combiner.py`.
3. **Write down when each slide changes** in a small timings file
   (explained below).
4. **Build the final video** with `slide_video_composer.py`.
5. *(Optional)* **Make it smoother** with `frame_boost.py`, or **prepare
   files for editing** in OpenShot with `video_minifier.sh`.

---

## 4. Script guides

### `slides_to_png.py` — slides into pictures

Saves every slide as a picture (1920×1080 PNG). Works with PowerPoint
files (`.pptx`, `.ppt`, `.odp` and similar), PDFs, and Google Slides links.

**Basic use:**

```
python scripts/slides_to_png.py "My Talk.pptx"
```

This creates a folder called **`Slides - My Talk`** containing
`Slide 01.png`, `Slide 02.png`, and so on.

**Other ways to use it:**

| You want to... | Type |
|---|---|
| Convert a PDF (one picture per page) | `python scripts/slides_to_png.py handout.pdf` |
| Convert a Google Slides deck | `python scripts/slides_to_png.py "https://docs.google.com/presentation/d/.../edit"` |
| Convert every PowerPoint/PDF in the current folder | `python scripts/slides_to_png.py --scan` |
| Convert every PowerPoint/PDF in another folder | `python scripts/slides_to_png.py --scan "C:/Talks"` |
| Save the pictures somewhere else | add `--out "D:/Exports"` |
| Use black bars instead of white for non-widescreen slides | add `--bg black` |

**Google Slides:** the deck must be shared as *"Anyone with the link can
view"*. If you can't do that, download it as a PowerPoint file
(*File → Download → Microsoft PowerPoint*) and convert that instead.

**Windows:** if PowerPoint is installed, the script uses it for the most
accurate result. Otherwise it uses LibreOffice. To force LibreOffice, add
`--libreoffice`.

---

### `slide_video_composer.py` — slides + camera into one video

Builds a video with the slide in the bottom-left and the presenter's
camera as a small picture in the top-right corner. The sound comes from
the camera video.

```
+------------------------------------------------+
|                                   +----------+ |
|                                   |  CAMERA  | |
|                                   +----------+ |
+-------------------------------------+          |
|                                     |          |
|              SLIDE                  |          |
|                                     |          |
+-------------------------------------+----------+
```

You need three things:

1. **The camera video**, for example `talk.mp4`.
2. **The slides folder** made by `slides_to_png.py`. The pictures must be
   named `Slide 01.png`, `Slide 02.png`, and so on.
3. **A timings file** that says when to change slides (see below).

#### Making the timings file

Watch your camera video and note the moment each slide should **change to
the next one**. Then open a plain text editor (Notepad on Windows,
TextEdit on Mac, set to *Format → Make Plain Text*) and type the times
like this:

```json
["0:45", "2:10", "3:30.5", "5:02"]
```

Save it as `timings.json`.

What this means:

| Slide | Shown from | Until |
|---|---|---|
| Slide 1 | 0:00 | 0:45 |
| Slide 2 | 0:45 | 2:10 |
| Slide 3 | 2:10 | 3:30.5 |
| Slide 4 | 3:30.5 | 5:02 |
| Slide 5 | 5:02 | end of video |

So **4 times = 5 slides**. Slide 1 always starts at the beginning.

Rules for the timings file:

- Put square brackets `[ ]` around the whole list.
- Put each time in double quotes `" "` and separate them with commas.
- Times can be `minutes:seconds` (`"2:10"`),
  `hours:minutes:seconds` (`"1:02:10"`), or plain seconds (`130`).
  Add decimals for precision: `"2:10.5"`.
- Times must go **in order**, earliest first.
- **No comma after the last time.**

#### Running it

```
python scripts/slide_video_composer.py talk.mp4 "Slides - My Talk" timings.json -o final.mp4
```

The order matters: **camera video, then slides folder, then timings file**.
`-o final.mp4` is the name of the video to create. If you leave it out,
the video is called `output.mp4`.

Rendering can take a while, so leave it running until you see `Done`.

**Check your timings before rendering:** add `--dry-run` to see which
slide shows when, without making the video. It's much faster.

**Optional adjustments:**

| Option | What it changes | Default |
|---|---|---|
| `--camera-scale 0.25` | Size of the camera picture (0.25 = 25%) | `0.20` |
| `--slide-scale 0.80` | Size of the slide (0.80 = 80%) | `0.84` |
| `--margin 20` | Gap in pixels between the pictures and the edge | `0` |
| `--background white` | Colour of empty space | `black` |
| `--crf 18` | Quality: lower = better quality but bigger file | `20` |
| `--preset fast` | Speed: `fast` finishes sooner, `slow` gives smaller files | `medium` |

---

### `audio_combiner.py` — best sound from two cameras

If you recorded with two cameras (for example one wide shot and one close
to the speaker), this makes one soundtrack that, moment by moment, uses
whichever camera is louder. It also lines the two recordings up in time
automatically, so they don't need to have started at the same moment.

```
python scripts/audio_combiner.py camera1.mp4 camera2.mp4 -o combined.wav
```

The output is a sound file only (no picture). You can make it `.wav`,
`.mp3`, `.m4a` or `.flac` by changing the ending of the name after `-o`.

The script lines up the **second** video to match the **first**, so the
combined sound matches the timing of the **first** video.

**If the sound jumps back and forth too often**, ask it to stay on one
camera for at least half a second before switching:

```
python scripts/audio_combiner.py camera1.mp4 camera2.mp4 -o combined.wav --hold 0.5
```

**Other options:**

| Option | What it does |
|---|---|
| `--report` | At the end, shows how many seconds came from each camera |
| `--sync-only` | Just shows how far apart the two recordings are, without making a file |
| `--offset-b 1.25` | Sets the timing gap yourself (in seconds) instead of detecting it. Use this if automatic syncing gets it wrong |
| `--no-sync` | Don't line them up at all (use if both started at exactly the same moment) |
| `--max-offset 30` | Only look for a timing gap up to 30 seconds. Faster, and avoids mistakes |

While it syncs, it prints lines like `8/10 phrases agree within 5 ms`.
A high number is good. If it prints a **warning about low agreement**,
check that both videos are of the same event, or set the gap yourself with
`--offset-b`.

#### Putting the combined sound into your final video

`slide_video_composer.py` uses the camera's own sound. To swap in the
combined sound instead, make sure you used the **first** video from
`audio_combiner.py` as the camera video, then run:

```
ffmpeg -i final.mp4 -i combined.wav -map 0:v -map 1:a -c:v copy -c:a aac -shortest final_with_audio.mp4
```

---

### `frame_boost.py` — smoother video

Raises a video's frame rate (how many pictures per second), which makes
motion look smoother. By default it doubles the frame rate (for example
30 → 60).

```
python scripts/frame_boost.py input.mp4
```

This creates `input_60fps.mp4` (the number matches the new frame rate)
next to the original.

The script checks your video and picks the right method automatically, so
you usually don't need to choose. If you're curious:

| Mode | Best for |
|---|---|
| `bob` | Older camcorder, TV or DVD footage ("interlaced" video, which looks like thin horizontal lines on moving objects) |
| `interpolate` | Modern video. Creates new in-between pictures. Smooth, but fast motion can look slightly warped |
| `blend` | A quick fallback. Blends neighbouring pictures, so motion can look a little ghostly |

**Options:**

| Option | What it does |
|---|---|
| `-o out.mp4` | Choose the output file name |
| `--fps 60` | Choose the exact frame rate you want |
| `--mode bob` | Choose the method yourself (see table above) |
| `--preset slow` | Better quality, but takes longer |
| `--crf 18` | Quality: lower = better quality but bigger file (default 18) |

> This can be **slow**, especially `interpolate` on long videos. A
> progress percentage is shown while it works.

---

### `video_minifier.sh` — edit-friendly copies for OpenShot

Camera and phone videos often stutter or play badly in video editors.
This script makes two sets of copies of **every video in a folder**:

- **`full/`**: full-quality copies that editors handle smoothly.
- **`proxy/`**: small, low-resolution copies with the **same file names**,
  for fast, smooth editing on slower computers.

> **Windows users:** this is a `.sh` script, which Windows can't run
> directly. Install **Git for Windows** (<https://git-scm.com>) and run it
> from the *Git Bash* program it adds, or use WSL. Mac and Linux run it
> as-is.

**Basic use:** open a terminal in the folder with your videos and type:

```
bash /path/to/video-scripts/scripts/video_minifier.sh
```

(Drag `video_minifier.sh` into the terminal to fill in its path.)

Or point it at a folder:

```
bash scripts/video_minifier.sh "/home/me/Videos/Talk"
```

The copies go into a new folder called **`openshot_ready`** inside your
video folder.

**Options** (put them before the folder name):

| Option | What it does | Default |
|---|---|---|
| `-o DIR` | Save the copies somewhere else | `<your folder>/openshot_ready` |
| `-s 600` | Split long videos into pieces of this many seconds (600 = 10 minutes) | don't split |
| `-p 480` | Height of the small proxy copies in pixels | `720` |
| `-q 18` | Quality of full copies: lower = better but bigger | `18` |
| `-r 30` | Force a specific frame rate | same as the original |
| `-n` | Don't make proxy copies | makes them |

Example: split into 10-minute pieces and skip proxies:

```
bash scripts/video_minifier.sh -s 600 -n "/home/me/Videos/Talk"
```

If it gets interrupted, just run the same command again. Finished files
are skipped.

#### How to edit with the proxy files

1. In OpenShot, import the videos from the **`proxy`** folder and do all
   your editing.
2. When you're ready to export, **close OpenShot** and rename the folders
   so the full-quality files take the proxies' place:
   - rename `proxy` → `proxy_lowres`
   - rename `full` → `proxy`
3. Reopen your project and export. OpenShot now uses the full-quality
   files, because they have the same names in the same place.

---

## 5. Troubleshooting

**`python` is not recognized / command not found**
Python isn't installed, or (Windows) the "Add to PATH" box wasn't ticked.
Reinstall Python and tick that box. On Mac/Linux, try `python3` instead.

**`ffmpeg not found` / `ffmpeg was not found on your PATH`**
FFmpeg isn't installed, or you installed it with the terminal still open.
Follow [Step 2](#step-2-install-ffmpeg), then close and reopen the terminal.

**`No module named 'pymupdf'` (or `numpy`, `PIL`, `requests`)**
The add-ons aren't installed, or the `env` isn't turned on. Run the
"turn it on" command from [Step 4](#step-4-install-the-python-add-ons)
and check that you see `(env)`.

**`No such file or directory` / `File not found`**
The terminal can't find your file. Check the spelling, put quotes around
names with spaces, or drag the file into the terminal to get its exact path.

**`No files named like 'Slide 01.png' found`**
The slides folder you gave to `slide_video_composer.py` doesn't contain
pictures named `Slide 01.png`, `Slide 02.png`, and so on. Make sure you
gave the folder made by `slides_to_png.py`, not the folder above it.

**`Timing needs slide 7, but 'Slide 7.png' was not found`**
Your timings file has more times than you have slides. Remember:
*number of times + 1 = number of slides shown*.

**`Config file is not valid JSON`**
The timings file has a typing mistake. Common causes: a missing quote, a
comma after the last time, or curly "smart quotes" (`“ ”`) instead of
straight quotes (`" "`). Make sure you saved it as plain text.

**`Timestamps must be in increasing order`**
Two times in your timings file are out of order, or the same time appears
twice.

**`Could not download the Google Slides deck`**
Share the deck as *"Anyone with the link can view"*, or download it as
PowerPoint and convert that file instead.

**`LibreOffice not found`**
Install LibreOffice ([Step 3](#step-3-install-libreoffice-only-for-powerpoint-files-on-maclinux)),
or export your slides to PDF from PowerPoint/Keynote and convert the PDF.

---

## Credits and license

Created by **JakeGads** and **FRCTeam272** (FRC Team 272).

You're free to use, copy, change and share these scripts, **as long as
you give credit to JakeGads and FRCTeam272**. That applies when you:

- **publish or share a video or audio file made with these scripts.** Put
  the credit in the description, the end credits, or anywhere viewers can
  easily find it.
- **share these scripts or a changed version of them.** Keep the
  `LICENSE` file and include the credit.

Suggested wording:

> Made with video-scripts by JakeGads and FRCTeam272

The full terms are in the [LICENSE](LICENSE) file.
