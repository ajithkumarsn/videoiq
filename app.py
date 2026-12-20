import os, re, json, urllib.request, urllib.error, logging
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl
import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

app = FastAPI(title="VideoIQ API", version="0.1.0")
ROOT = os.path.dirname(__file__)
class AnalyseRequest(BaseModel):
    url: str

def video_id(url):
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        vid = ""
        if host in ("youtu.be", "www.youtu.be"):
            vid = parsed.path.strip("/").split("/")[0]
        elif host.endswith("youtube.com"):
            if parsed.path == "/watch":
                vid = parse_qs(parsed.query).get("v", [""])[0]
            elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
                vid = parsed.path.strip("/").split("/")[1]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid
    except Exception:
        pass
    raise HTTPException(400, "Invalid YouTube URL. Paste a full youtube.com/watch?v=… or youtu.be/… link.")

def metadata_oembed(vid):
    endpoint = "https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=" + vid + "&format=json"
    req = urllib.request.Request(endpoint, headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as response:
        data = json.loads(response.read().decode("utf-8"))
    return {
        "id": vid, "title": data.get("title", "Untitled"),
        "channel": data.get("author_name", "Unknown channel"),
        "uploader": data.get("author_name", "Unknown channel"),
        "thumbnail": data.get("thumbnail_url", f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
        "duration": 0, "view_count": None, "upload_date": ""
    }

def transcript_for(vid):
    """Fetch any available caption language; translate to English when YouTube allows it."""
    try:
        api = YouTubeTranscriptApi()
        transcript_list = api.list(vid)
        candidates = list(transcript_list)
        if not candidates:
            return {"text": "", "language": "", "translated": False}

        # Prefer an English transcript when available; otherwise use a transcript
        # that YouTube says can be translated, then any available transcript.
        chosen = next((t for t in candidates if str(t.language_code).lower().startswith("en")), None)
        if chosen is None:
            chosen = next((t for t in candidates if getattr(t, "is_translatable", False)), None)
        if chosen is None:
            chosen = candidates[0]

        source_language = getattr(chosen, "language", None) or getattr(chosen, "language_code", "unknown")
        translated = False
        selected = chosen
        if not str(getattr(chosen, "language_code", "")).lower().startswith("en") and getattr(chosen, "is_translatable", False):
            try:
                selected = chosen.translate("en")
                translated = True
            except Exception:
                selected = chosen

        snippets = selected.fetch()
        text_value = " ".join(str(item.text).replace("\\n", " ") for item in snippets)
        return {"text": text_value, "language": source_language, "translated": translated}
    except Exception as exc:
        logging.warning("Transcript retrieval failed for %s: %s", vid, str(exc)[:250])
        return {"text": "", "language": "", "translated": False}

def score_text(text, info):
    words = re.findall(r"\b[\w']+\b", text.lower())
    n = len(words); sentences = max(1, len(re.findall(r'[.!?]+', text)))
    unique = len(set(words))/max(1,n)
    title = info.get('title','')
    title_words = re.findall(r'\w+', title)
    duration = info.get('duration') or 0
    if n:
        hook = min(95, max(35, 48 + min(22, len(words[:45])*.45) + (8 if '?' in text[:350] else 0)))
        story = min(92, max(38, 42 + min(25, sentences/12) + min(18, unique*25)))
        pacing = min(92, max(35, 78 - abs((n/max(duration/60,1))-145)*.22))
        audience = min(90, max(35, 45 + min(25, unique*30) + (8 if re.search(r'\b(you|your|comment|subscribe|tell me)\b',text[:2500],re.I) else 0)))
    else: hook,story,pacing,audience = 45,45,50,40
    seo = min(90,max(35, 45 + (15 if 4<=len(title_words)<=12 else 0) + (10 if any(c.isdigit() for c in title) else 0) + (8 if '?' in title else 0)))
    scores = {
      "Hook": {"score":int(hook),"note":"Estimated from opening transcript cues and opening structure." if n else "Transcript unavailable; score is a conservative metadata-only estimate."},
      "Storytelling": {"score":int(story),"note":"Estimated from transcript length, vocabulary variety and sentence structure." if n else "Cannot reliably assess narrative without captions."},
      "Pacing": {"score":int(pacing),"note":"Approximation using transcript word density and runtime." if n else "Runtime alone cannot reveal editing pace."},
      "Title & SEO": {"score":int(seo),"note":"Surface-level title clarity and length check; not a keyword-volume score."},
      "Audience engagement": {"score":int(audience),"note":"Looks for direct audience language and conversational cues." if n else "Engagement cannot be inferred without comments or channel analytics."}
    }
    strengths=[]; improvements=[]
    if n:
      if n>250: strengths.append("A transcript is available, enabling a content-level review.")
      if unique>.42: strengths.append("The language has reasonable vocabulary variety.")
      if re.search(r'\b(you|your)\b',text[:2500],re.I): strengths.append("The opening addresses the viewer directly.")
      if len(text.split())>500: strengths.append("There is enough spoken content to evaluate the narrative.")
      if not strengths: strengths.append("The video has a usable transcript for deeper review.")
      if len(text.split())<150: improvements.append("The transcript is short; verify whether the opening establishes a clear promise.")
      if not re.search(r'\b(you|your)\b',text[:2000],re.I): improvements.append("Consider making the opening more viewer-focused.")
      improvements.append("Check the first 5–15 seconds for a clear curiosity gap or concrete benefit.")
      improvements.append("Use chapter-like transitions so viewers understand the progression.")
    else:
      strengths.append("Video metadata and thumbnail are available for a basic review.")
      improvements.append("Enable captions or provide a transcript for meaningful hook and storytelling analysis.")
      improvements.append("Review the opening manually; metadata cannot reveal the actual hook.")
    improvements += ["Compare the title promise with what the video delivers.","Use audience retention data from YouTube Studio to validate pacing; it is not public."]
    hook_note = ("Opening transcript: "+text[:450]+"…") if n else "No transcript was accessible, so the actual opening could not be inspected."
    return scores, strengths, improvements, hook_note


def ai_review(transcript, info, fallback):
    key=os.getenv("GEMINI_API_KEY")
    if not key:
        return fallback, "Heuristic mode (no Gemini API key configured)"
    prompt = f"""Analyse this public YouTube video using only the evidence supplied. Do not invent visual details or private analytics.
Return ONLY valid JSON with keys: scores (Hook, Storytelling, Pacing, Title & SEO, Audience engagement; each has integer score 0-100 and short note), strengths (3-5 strings), improvements (3-5 strings), details (hook, story, seo, audience).
Title: {info.get('title','')}
Channel: {info.get('channel') or info.get('uploader') or ''}
Duration seconds: {info.get('duration')}
Views: {info.get('view_count')}
Transcript (may be truncated):
{transcript[:14000] if transcript else '[Transcript unavailable]'}
Rules: if transcript unavailable, explicitly mark content judgements as low-confidence. Never claim access to CTR, retention, watch time, impressions, likes or comments unless supplied. Scores are editorial assessments, not predictions."""
    body=json.dumps({"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json","temperature":0.25}}).encode()
    request=urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key="+key,data=body,headers={"Content-Type":"application/json"},method="POST")
    try:
      with urllib.request.urlopen(request,timeout=45) as resp: data=json.loads(resp.read().decode())
      raw=data["candidates"][0]["content"]["parts"][0]["text"]
      parsed=json.loads(raw)
      return parsed, "AI-assisted review (Gemini 2.5 Flash)"
    except Exception:
      return fallback, "Heuristic mode (AI request unavailable; fallback used)"

@app.post("/api/analyse")
def analyse(req: AnalyseRequest):
    vid=video_id(req.url)
    opts={'quiet':True,'no_warnings':True,'skip_download':True,'extract_flat':False,
          'socket_timeout':20,'retries':1,'extractor_retries':1,
          'http_headers':{'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36'}}
    extraction_error = None
    try:
      with yt_dlp.YoutubeDL(opts) as ydl:
          info=ydl.extract_info(f'https://www.youtube.com/watch?v={vid}',download=False)
    except Exception as e:
      extraction_error = str(e)[:350]
      logging.exception("yt-dlp metadata extraction failed for video %s", vid)
      try:
        info = metadata_oembed(vid)
        logging.warning("Using YouTube oEmbed fallback for video %s", vid)
      except Exception as fallback_error:
        logging.exception("YouTube oEmbed fallback failed for video %s", vid)
        raise HTTPException(502, "YouTube could not provide public metadata for this link. The video may be unavailable, restricted, or requests from this hosting region may be blocked. Details: " + extraction_error[:180])
    transcript_data=transcript_for(vid)
    transcript=transcript_data.get('text','')
    scores,strengths,improvements,hook_note=score_text(transcript,info)
    fallback={'scores':scores,'strengths':strengths,'improvements':improvements,'details':{'hook':hook_note,'story':('Transcript length: '+str(len(transcript.split()))+' words. Source caption language: '+str(transcript_data.get('language') or 'unknown')+'. Visual storytelling and editing are not directly observed.') if transcript else 'Transcript unavailable. Narrative structure cannot be assessed reliably from metadata alone.','seo':f'Title: “{info.get("title","Untitled")}”. This is a basic title review, not a search-volume or ranking prediction.','audience':'Public view count is shown above. Private retention, CTR and watch time are not accessible for other creators.'}}
    review, analysis_mode=ai_review(transcript,info,fallback)
    scores=review.get('scores',scores); strengths=review.get('strengths',strengths); improvements=review.get('improvements',improvements)
    duration=info.get('duration') or 0
    mins,secs=divmod(duration,60)
    upload=info.get('upload_date') or ''
    upload=f'{upload[:4]}-{upload[4:6]}-{upload[6:]}' if len(upload)==8 else ''
    title=info.get('title','Untitled')
    return {'video':{'title':title,'channel':info.get('channel') or info.get('uploader') or 'Unknown channel','thumbnail':info.get('thumbnail') or f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg','views':info.get('view_count'),'duration':f'{mins}:{secs:02d}','upload_date':upload},
      'transcript_available':bool(transcript),'transcript':transcript[:18000], 'transcript_language':transcript_data.get('language',''), 'transcript_translated_to_english':transcript_data.get('translated',False),
      'scores':scores,'strengths':strengths,'improvements':improvements,'analysis_mode':analysis_mode, 'metadata_source': 'YouTube oEmbed fallback' if extraction_error else 'yt-dlp',
      'details':review.get('details',fallback['details'])}

@app.get("/")
def home(): return FileResponse(os.path.join(ROOT,'index.html'))
blocked. Details: " + extraction_error[:180])
    transcript=transcript_for(vid)
    scores,strengths,improvements,hook_note=score_text(transcript,info)
    fallback={'scores':scores,'strengths':strengths,'improvements':improvements,'details':{'hook':hook_note,'story':('Transcript length: '+str(len(transcript.split()))+' words. Source caption language: '+str(transcript_data.get('language') or 'unknown')+'. Visual storytelling and editing are not directly observed.') if transcript else 'Transcript unavailable. Narrative structure cannot be assessed reliably from metadata alone.','seo':f'Title: “{info.get("title","Untitled")}”. This is a basic title review, not a search-volume or ranking prediction.','audience':'Public view count is shown above. Private retention, CTR and watch time are not accessible for other creators.'}}
    review, analysis_mode=ai_review(transcript,info,fallback)
    scores=review.get('scores',scores); strengths=review.get('strengths',strengths); improvements=review.get('improvements',improvements)
    duration=info.get('duration') or 0
    mins,secs=divmod(duration,60)
    upload=info.get('upload_date') or ''
    upload=f'{upload[:4]}-{upload[4:6]}-{upload[6:]}' if len(upload)==8 else ''
    title=info.get('title','Untitled')
    return {'video':{'title':title,'channel':info.get('channel') or info.get('uploader') or 'Unknown channel','thumbnail':info.get('thumbnail') or f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg','views':info.get('view_count'),'duration':f'{mins}:{secs:02d}','upload_date':upload},
      'transcript_available':bool(transcript),'transcript':transcript[:18000], 'transcript_language':transcript_data.get('language',''), 'transcript_translated_to_english':transcript_data.get('translated',False),
      'scores':scores,'strengths':strengths,'improvements':improvements,'analysis_mode':analysis_mode, 'metadata_source': 'YouTube oEmbed fallback' if extraction_error else 'yt-dlp',
      'details':review.get('details',fallback['details'])}

@app.get("/")
def home(): return FileResponse(os.path.join(ROOT,'index.html'))
