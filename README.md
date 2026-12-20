# VideoIQ MVP

A mobile-friendly YouTube video analyser prototype with a FastAPI backend.

## Run locally
1. Install Python 3.10+.
2. In this folder run: `pip install -r requirements.txt`
3. Run: `uvicorn app:app --host 0.0.0.0 --port 8000`
4. Open `http://127.0.0.1:8000` in a browser.
5. Optional AI mode: set the environment variable `GEMINI_API_KEY` before starting the server. Without it, the app uses transparent heuristic scoring. Obtain a key from Google AI Studio and check current pricing/quotas.

## What it does
- Accepts standard YouTube, youtu.be, Shorts, embed and live URLs.
- Retrieves public video metadata using yt-dlp.
- Attempts to retrieve English captions using youtube-transcript-api.
- Uses Gemini 2.5 Flash for an AI-assisted report when `GEMINI_API_KEY` is configured; otherwise produces a transparent heuristic report for hook, storytelling, pacing, title/SEO and engagement cues.

## Important limitations
- This is an MVP, not a fully hosted public service.
- Transcript retrieval can fail because of unavailable captions, age/region restrictions, or YouTube changes.
- Scores are heuristic estimates, not actual YouTube performance metrics or predictions.
- It does not access private CTR, retention, watch time, impressions or subscriber analytics.
- Thumbnail visual analysis is not included yet. AI review requires your own Gemini API key; without it the app falls back to heuristic scoring.
- Public metadata extraction may break when YouTube changes its site/API. Respect YouTube terms and rate limits.
