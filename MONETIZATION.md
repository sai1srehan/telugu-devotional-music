# Monetization guide

The code handles everything that can be automated. A few steps can only be done by you in YouTube
Studio. This page lists both.

## 1. What YouTube requires before it pays you

You can apply to the **YouTube Partner Program (YPP)** in YouTube Studio → **Earn** when you have:

| Path | Needed |
|---|---|
| Long videos | **1,000 subscribers** + **4,000 public watch hours** in the last 12 months |
| Shorts | **1,000 subscribers** + **10 million Shorts views** in the last 90 days |

Also needed: 2-Step Verification on your Google account, no Community Guidelines strikes, and an
AdSense account (you create it during the YPP application). India also has a lower tier at about 500
subscribers that unlocks memberships and Super Thanks but **not** ad money. Check YouTube Studio →
Earn for the current numbers.

Watch hours from Shorts don't count toward the 4,000 hours. That's why this channel posts **1-hour
videos**: people play devotional music for a long time, and every play adds a lot of watch time.

## 2. The real risk: "inauthentic content"

YouTube doesn't ban AI music, but it **refuses or removes monetization** for channels whose videos
are generic, mass-produced or near-identical (policy clarified again in July 2026). When you apply, a
real person reviews your channel's main theme, most-viewed videos, newest videos and About section.

### What the code already does
- **No copied music.** Every track is newly made, either by Google Lyria or by the built-in synth.
  There are no film songs or label songs, so there are no Content ID claims or copyright strikes.
- **Every video is different.** Each day uses a different god, instrument and raga. The same god and
  instrument combination isn't repeated within 21 days, and images from the last 45 days are avoided.
- **Real information in every description.** Gemini writes why devotees worship that god on that day,
  what the video is good for, and the raga. Each description is different.
- **Honest titles.** Titles never claim singing, lyrics, chanting or famous singers, because
  misleading titles break YouTube's rules. Descriptions never promise miracles or money.
- **AI disclosure.** Every upload is marked as "altered or synthetic content", and the description
  says how the music was made. Not doing this can get videos removed.
- **Not "made for kids".** Kids videos get much lower ad earnings.
- **Copyright-safe images.** Only public domain, CC0, CC BY and Pixabay images are used, and they're
  credited in the description. Gemini looks at each image and rejects unrelated or disrespectful ones.
- **Quality checks.** If music is silent or distorted, there are too few good images, or the video
  length is wrong, nothing is uploaded.
- **Playlists.** There's one playlist per god, which keeps people watching longer.
- **Shorts.** A Short each day links to the full video to bring in new viewers.

### What you should do (it matters for approval)
1. **Set up the channel properly** (once):
   - Name, logo and banner
   - An About section in Telugu and English: "Daily peaceful devotional instrumental music for every
     day of the week..."
2. **Listen to a few minutes of each video every week.** Delete any that sound bad. A few weak
   videos hurt the whole channel at review time.
3. **Add a human touch now and then:**
   - Reply to comments
   - Post festival greetings in the Community tab
   - Pin a comment with the god's story
   - Later, record a short spoken intro in your own voice for festival videos
4. **Fill in `festivals.json`** with the next festival dates from a Telugu calendar. Festival
   specials get the most views.
5. **Don't buy subscribers or views**, and don't use "sub4sub". YouTube detects it and rejects the
   application.
6. **If you're rejected**, YouTube tells you the reason. Fix it, wait 30 days, and apply again.

**Be realistic:** approval isn't guaranteed for AI-music channels, and growth usually takes
months. Indian devotional ads pay roughly ₹15–60 per 1,000 views. That's a rough guide and varies a
lot by season and audience.

## 3. One technical catch: the YouTube API audit

YouTube makes videos uploaded through the API **private** until your Google Cloud project passes a
free audit. Until then, open YouTube Studio each day and switch the new video to Public. You can
also set `"privacy": "private"` in `settings.json` and publish by hand, which doubles as a quality
check. Apply for the audit here (free): https://support.google.com/youtube/contact/yt_api_form

## 4. Keeping it free

| Part | Cost |
|---|---|
| Gemini API (titles, image check) | Free tier |
| Lyria RealTime music | Experimental model, free while Google offers it. If it stops working or asks for billing, the code switches to the built-in synth automatically, so it never costs money. To skip Lyria completely, set `"music_source": "synth"`. |
| Pixabay, Wikimedia | Free |
| YouTube upload API | Free (10,000 quota units a day covers about 5 uploads) |
| GitHub Actions | Free: about 2,000 minutes a month for private repos, unlimited for public repos. See the README for minutes per run. GitHub stops (doesn't charge) when the free minutes run out, unless you add a payment method. |

Never add a billing account to the Google Cloud project used for the Gemini key if you want to be
sure it stays free.
