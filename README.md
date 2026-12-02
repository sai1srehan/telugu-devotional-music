# Daily Telugu Devotional Music Maker

Runs on GitHub every day, so your PC doesn't need to be on. Everything it uses is free.
Every morning at about 04:30 IST it uploads:

- a **1-hour devotional instrumental video** for the day's god, and
- a **1-minute vertical Short** that links to it.

| Day | God (rotates weekly when there are several) |
|---|---|
| Monday | Shiva |
| Tuesday | Hanuman / Subrahmanya |
| Wednesday | Ganesha / Krishna |
| Thursday | Shirdi Sai Baba |
| Friday | Lakshmi / Durga / Saraswati |
| Saturday | Venkateswara / Rama / Vishnu |
| Sunday | Surya / Ayyappa / Krishna |

Festival dates you add to `festivals.json` override the weekday god.

How each video is made:
1. **Images:** finds images of the god on Wikimedia Commons (public domain, such as Raja Ravi
   Varma's paintings, plus CC0 and CC BY) and Pixabay. Gemini checks every image and keeps only good,
   respectful ones.
2. **Music:** an original instrumental (flute, veena, violin, santoor or a temple ensemble) in a
   Carnatic raga suited to the god.
   - First choice is **Lyria RealTime**, Google's free experimental music AI.
   - If Lyria isn't available, the **built-in synth** makes it: tanpura drone, flute or veena melody
     and temple bells.
   - Either way there are no copyrighted songs, so no copyright claims.
3. **Video:** slow zoom and drift over each image, with the mantra in gold on screen. About 20
   minutes of unique music is repeated with smooth crossfades to fill the hour.
4. **Text:** Gemini writes the title, description and tags in Telugu and English. The code adds the
   AI-music disclosure and image credits.
5. **Upload:**
   - Marked as AI/synthetic content and not made for kids
   - Added to a playlist for that god
   - The Short is uploaded with a link to the full video

**Read [MONETIZATION.md](MONETIZATION.md)**: it explains what YouTube requires before it pays you,
and what you need to do yourself.

## Setup (once)

### 1. Create the YouTube channel
On YouTube: profile picture → **Settings → Add or manage your channels → Create a channel**. Add a
name, logo, banner and an About section.

### 2. Keys (free)

| GitHub secret | Get it |
|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey (don't turn on billing) |
| `PIXABAY_API_KEY` | https://pixabay.com/api/docs/ (more images; optional but recommended) |
| `YOUTUBE_TOKEN_JSON` | step 3 |

### 3. YouTube upload login
You can reuse the Google Cloud project from the travel channel. The upload login for **this** channel
has to be new, because it also needs permission to manage playlists.

1. Copy `client_secret.json` from the travel project into this folder.
2. Run `pip install -r requirements.txt`, then `python youtube_upload.py --login`. In the browser,
   choose the **devotional channel**.
3. Paste the whole content of the new `token.json` into the GitHub secret `YOUTUBE_TOKEN_JSON`.

`client_secret.json` and `token.json` are in `.gitignore`. Never commit them.

### 4. GitHub
1. **Settings → Secrets and variables → Actions**: add the secrets above.
2. **Settings → Actions → General → Workflow permissions → Read and write**.
3. **Actions → Daily devotional video → Run workflow** to test. For a quick first test, set
   **minutes** to `5` and untick **Upload**. The video is saved under the run's **Artifacts**.

## Run on your PC
```
pip install -r requirements.txt
copy .env.example .env        (then put your keys in .env)
python main.py --test --no-upload                      # 3-minute test in about 2 minutes
python main.py --deity shiva --theme veena --no-upload # pick the god and instrument
python main.py --music synth --no-upload               # skip Lyria
```
The output goes to `output/<date>_<god>/`: `video.mp4`, `short/video.mp4`, `thumbnail.jpg`,
`upload.txt`.

## Settings (`settings.json`)
| Key | Meaning |
|---|---|
| `channel_name` | Shown in the "Subscribe" line of descriptions |
| `video_minutes` | Length of the long video (60) |
| `music_source` | `auto` (Lyria, then synth), `lyria`, or `synth` (fastest, never touches Lyria) |
| `images_per_video` | How many different images to use (20). Each is shown **once** for an equal share of the video - nothing loops |
| `max_minutes_per_image` | If fewer good images are found than video_minutes / this, nothing is uploaded that day |
| `chant` | AI mantra chant: `in_long`, `in_short`, `long_every_minutes`, `long_repeats`, `takes` (different recordings mixed so it isn't one clip on repeat), `voice` |
| `upload.publish_time_ist` | Daily release time, 24-hour clock India time (`"04:30"`) |
| `upload.privacy` | `public`, or `private` to check each video yourself before publishing |
| `avoid_repeat_days` | Don't repeat the same god + instrument within this many days |

Gods, mantras, ragas and image search words are in `deities.json`. Instruments are in `themes.json`.

### No repeated content (YouTube "repetitious content" rule)
- The music is recorded for the **full** video length - it is never looped.
- Every image appears once; the picture sequence never loops.
- The chant mixes several different recordings with varying pauses, timing and loudness.
- Across days: no god + instrument repeat within `avoid_repeat_days`, and images used in the last 45 days are avoided.

## GitHub minutes
Private repos get about 2,000 free Actions minutes a month. One daily run takes about:
- the Lyria recording time (= `video_minutes`, 60; the pictures are rendered at the same time), plus
- about 15–25 minutes for images, the soundtrack and uploading.

That's roughly 80–90 minutes a day, or about 2,500 a month - **more than the 2,000 free minutes of a
private repo**. Make the repo **public** (unlimited free minutes; your secrets stay secret), or GitHub
pauses runs once the month's minutes are used up (it doesn't charge unless you add a payment method).
