import os
import time
import random
import base64
import subprocess
import urllib.parse
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher
import requests
import feedparser
from bs4 import BeautifulSoup
from ai_engine import run_chain, extract_json, log_trace

# AI Updates + Technology + Science + Company Updates
RSS_FEEDS = [
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
    ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml"),
    ("Wired", "https://www.wired.com/feed/rss"),
    ("Gadgets 360", "https://feeds.feedburner.com/gadgets360-latest")
]

EVENT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"}
]

def is_same_event_ai(new_title, history):
    """স্মার্ট AI চেকার: একই ঘটনা হলে বাদ দেবে, কিন্তু একই ব্যক্তি/কোম্পানির নতুন ঘটনা হলে অনুমতি দেবে"""
    recent_titles = []
    for item in history[-12:]:
        if isinstance(item, dict) and item.get("title"):
            recent_titles.append(item["title"])
    if not recent_titles:
        return False

    sys_p = (
        "You are a smart news editor preventing duplicate stories. "
        "Compare the New Headline against the Recent Posted Headlines.\n"
        "- Reply SAME if the New Headline is about the EXACT SAME specific event, hearing, announcement, or controversy (even if worded differently).\n"
        "- Reply DIFFERENT if it is a genuinely different/new event, EVEN IF it involves the same person or company (e.g., 'Elon Musk Tesla meeting' vs 'Elon Musk SpaceX launch' = DIFFERENT).\n"
        'Reply ONLY in JSON: {"verdict": "SAME" or "DIFFERENT", "reason": "short reason"}'
    )
    user_p = f"New Headline: {new_title}\n\nRecent Posted Headlines:\n- " + "\n- ".join(recent_titles)
    raw, _ = run_chain("Event-Check", EVENT_CHECK_CHAIN, sys_p, user_p, temperature=0.1)
    res = extract_json(raw)
    if res and res.get("verdict", "").upper() == "SAME":
        log_trace("Duplicate-AI", "Skipped Same Event", "⏭️ Skip", res.get("reason", "")[:45])
        return True
    return False

def is_duplicate(url, title, history):
    norm_title = title.lower().strip()
    for item in history:
        if isinstance(item, str):
            if url and url == item:
                return True
        elif isinstance(item, dict):
            if url and url == item.get("url"):
                return True
            old_title = item.get("title", "").lower().strip()
            if old_title and SequenceMatcher(None, norm_title, old_title).ratio() > 0.65:
                return True
    return False

def search_internet_context(query, max_results=5):
    """ইন্টারনেট থেকে টপিকের বাড়তি তথ্য ও প্রমাণ খোঁজা (DuckDuckGo ফ্রি সার্চ)"""
    try:
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            snippets = [s.get_text(" ", strip=True) for s in soup.select(".result__snippet")[:max_results]]
            if snippets:
                log_trace("Web-Search", "DuckDuckGo", "✅ OK", f"{len(snippets)} results")
                return "\n- ".join(snippets)
    except Exception as e:
        log_trace("Web-Search", "DuckDuckGo", "⚠️ Skip", str(e)[:35])
    return ""

def fetch_custom_topic_data(topic):
    """Custom Mode: তোমার দেওয়া টপিক নিয়ে ২ ধাপে ইন্টারনেট থেকে গভীর ও তাজা তথ্য সংগ্রহ"""
    ist_year = datetime.now(timezone(timedelta(hours=5, minutes=30))).year
    log_trace("Mode", "Custom-Topic", "✅ Active", topic[:40])
    web_latest = search_internet_context(f"{topic} latest news update {ist_year}", max_results=5)
    web_details = search_internet_context(f"{topic} details features explained", max_results=4)
    combined = f"Latest Updates:\n{web_latest}\n\nDetailed Info:\n{web_details}".strip()
    return {
        "title": topic,
        "link": "",
        "content": combined if len(combined) > 100 else f"Topic requested by editor: {topic}",
        "extra_web": combined,
        "source_name": "ইন্টারনেট ও আন্তর্জাতিক সংবাদমাধ্যম"
    }

def fetch_latest_news(history):
    """Auto Mode: সোর্স রোটেট (Shuffle) + AI স্মার্ট ইভেন্ট ডুপ্লিকেট চেক"""
    feeds = list(RSS_FEEDS)
    random.shuffle(feeds)

    last_source = ""
    for item in reversed(history):
        if isinstance(item, dict) and item.get("source"):
            last_source = item["source"]
            break
    if last_source:
        feeds.sort(key=lambda x: 1 if x[0] == last_source else 0)

    for source_name, feed_url in feeds:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:6]:
                link = entry.get("link", "")
                title = entry.get("title", "")
                if "live update" in title.lower() or "live blog" in title.lower():
                    continue
                if link and not is_duplicate(link, title, history):
                    if is_same_event_ai(title, history):
                        continue
                    full_text = fetch_full_article(link, entry.get("summary", ""))
                    if len(full_text) > 400:
                        log_trace("Source", source_name, "✅ Found", title[:35])
                        extra_web = search_internet_context(title, max_results=4)
                        return {
                            "title": title,
                            "link": link,
                            "content": full_text,
                            "extra_web": extra_web,
                            "source_name": source_name
                        }
        except Exception as e:
            log_trace("Source", source_name, "❌ ERR", str(e)[:35])
    return None

def fetch_full_article(url, fallback_summary=""):
    try:
        r = requests.get(f"https://r.jina.ai/{url}", headers={"Accept": "text/plain"}, timeout=20)
        if r.status_code == 200 and len(r.text) > 450:
            return r.text[:7000]
    except Exception:
        pass
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text()) > 40]
            text = "\n".join(paras)
            if len(text) > 350:
                return text[:7000]
    except Exception:
        pass
    return fallback_summary

def get_stock_image_candidates(keyword):
    """ধাপ ১: Openverse -> Pixabay -> Wikimedia Commons"""
    candidates = []

    try:
        ov_url = f"https://api.openverse.org/v1/images/?q={urllib.parse.quote(keyword)}&license_type=commercial&page_size=3"
        r = requests.get(ov_url, headers={"User-Agent": "AutoMediaEmpireBot/2.5"}, timeout=15)
        if r.status_code == 200:
            for item in r.json().get("results", [])[:2]:
                img_url = item.get("url", "")
                creator = item.get("creator") or "Openverse"
                lic = item.get("license", "CC").upper()
                if img_url.lower().endswith((".jpg", ".jpeg", ".png")):
                    candidates.append((img_url, f"Photo: {creator} / Openverse ({lic})"))
                    break
    except Exception as e:
        log_trace("Image", "Openverse", "⚠️ Skip", str(e)[:35])

    pixabay_key = os.getenv("PIXABAY_API_KEY")
    if pixabay_key:
        try:
            url = f"https://pixabay.com/api/?key={pixabay_key}&q={urllib.parse.quote(keyword)}&image_type=photo&orientation=horizontal&per_page=3"
            hits = requests.get(url, timeout=15).json().get("hits", [])
            if hits:
                candidates.append((hits[0]["largeImageURL"], f"Photo: {hits[0].get('user', 'Pixabay')} / Pixabay"))
        except Exception as e:
            log_trace("Image", "Pixabay", "❌ ERR", str(e)[:35])

    try:
        wm_url = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrsearch={urllib.parse.quote(keyword)}&gsrnamespace=6&gsrlimit=4"
            "&prop=imageinfo&iiprop=url|extmetadata&format=json"
        )
        pages = requests.get(wm_url, headers={"User-Agent": "AutoMediaEmpireBot/2.5"}, timeout=15).json().get("query", {}).get("pages", {})
        allowed = ["cc0", "cc by", "cc-by", "public domain"]
        for _, p in pages.items():
            info = p.get("imageinfo", [{}])[0]
            img_url = info.get("url", "")
            lic = info.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "").lower()
            if img_url.lower().endswith((".jpg", ".jpeg", ".png")) and any(a in lic for a in allowed):
                candidates.append((img_url, f"Photo: Wikimedia Commons ({lic.upper()})"))
                break
    except Exception as e:
        log_trace("Image", "Wikimedia", "❌ ERR", str(e)[:35])

    return candidates[:3]

def _push_bytes_to_github(img_bytes, prefix="news"):
    os.makedirs("images", exist_ok=True)
    filename = f"{prefix}_{int(time.time())}.jpg"
    filepath = os.path.join("images", filename)
    with open(filepath, "wb") as f:
        f.write(img_bytes)

    subprocess.run(["git", "config", "--global", "user.name", "Auto-Media-Bot"], check=False)
    subprocess.run(["git", "config", "--global", "user.email", "bot@users.noreply.github.com"], check=False)
    subprocess.run(["git", "add", filepath], check=True)
    subprocess.run(["git", "commit", "-m", f"Add image {filename} [skip ci]"], check=True)
    subprocess.run(["git", "push"], check=True)

    repo = os.getenv("GITHUB_REPOSITORY", "quettabrowse/Auto-Media-Empire")
    raw_url = f"https://raw.githubusercontent.com/{repo}/main/images/{filename}"
    log_trace("GitHub-Img", "Push", "✅ OK", filename)
    time.sleep(3)
    return raw_url

def save_and_push_image_to_github(image_url):
    try:
        r = requests.get(image_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        if r.status_code != 200 or len(r.content) < 4000:
            log_trace("GitHub-Img", "Download", "❌ FAIL", f"HTTP {r.status_code}")
            return image_url
        return _push_bytes_to_github(r.content, prefix="news")
    except Exception as e:
        log_trace("GitHub-Img", "Push", "⚠️ Fallback URL", str(e)[:40])
        return image_url

def generate_cloudflare_image(ai_prompt):
    """ধাপ ২: Cloudflare AI (নেমপ্লেট ও লেখা সম্পূর্ণ নিষিদ্ধ করে পরিষ্কার ছবি বানানো)"""
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        return None

    clean_prompt = (
        f"Editorial technology and science photography, ultra realistic, clean studio lighting, {ai_prompt}, "
        "strictly no text, no nameplate, no letters, no words, no signboards, no labels, no watermark"
    )
    models = ["@cf/black-forest-labs/flux-1-schnell", "@cf/stabilityai/stable-diffusion-xl-base-1.0"]

    for m in models:
        try:
            url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{m}"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            r = requests.post(url, headers=headers, json={"prompt": clean_prompt}, timeout=55)
            if r.status_code == 200:
                ctype = r.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    b64 = r.json().get("result", {}).get("image")
                    if b64:
                        log_trace("AI-Image", f"Cloudflare/{m.split('/')[-1]}", "✅ OK")
                        return _push_bytes_to_github(base64.b64decode(b64), prefix="cf_ai")
                elif len(r.content) > 5000:
                    log_trace("AI-Image", f"Cloudflare/{m.split('/')[-1]}", "✅ OK")
                    return _push_bytes_to_github(r.content, prefix="cf_ai")
            log_trace("AI-Image", f"Cloudflare/{m.split('/')[-1]}", "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace("AI-Image", "Cloudflare", "❌ ERR", str(e)[:40])
    return None

def get_pollinations_url(ai_prompt):
    """ধাপ ৩: শেষ ব্যাকআপ Pollinations AI"""
    clean_prompt = urllib.parse.quote(
        f"Editorial tech photography, realistic, high resolution, {ai_prompt}, strictly no text, no nameplate, no watermark"
    )
    return f"https://image.pollinations.ai/prompt/{clean_prompt}?width=1200&height=675&nologo=true"

