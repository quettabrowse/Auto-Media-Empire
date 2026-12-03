import os
import time
import base64
import subprocess
import urllib.parse
from difflib import SequenceMatcher
import requests
import feedparser
from bs4 import BeautifulSoup
from ai_engine import log_trace

# শুধু Technology, AI, Science, Company Updates ও Popular Tech News
RSS_FEEDS = [
    "https://www.theverge.com/rss/index.xml",
    "https://techcrunch.com/feed/",
    "https://www.sciencedaily.com/rss/top/science.xml",
    "https://www.wired.com/feed/rss",
    "https://feeds.feedburner.com/gadgets360-latest"
]

def is_duplicate(url, title, history):
    norm_title = title.lower().strip()
    for item in history:
        if isinstance(item, str):
            if url == item:
                return True
        elif isinstance(item, dict):
            if url == item.get("url"):
                return True
            old_title = item.get("title", "").lower().strip()
            if old_title and SequenceMatcher(None, norm_title, old_title).ratio() > 0.65:
                return True
    return False

def search_internet_context(query):
    """টপিকটির বাড়তি তথ্য ও প্রমাণ খোঁজা (DuckDuckGo ফ্রি সার্চ)"""
    try:
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            snippets = [s.get_text(" ", strip=True) for s in soup.select(".result__snippet")[:4]]
            if snippets:
                log_trace("Web-Search", "DuckDuckGo", "✅ OK", f"{len(snippets)} results")
                return "\n- ".join(snippets)
    except Exception as e:
        log_trace("Web-Search", "DuckDuckGo", "⚠️ Skip", str(e)[:35])
    return ""

def fetch_latest_news(history):
    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:8]:
                link = entry.get("link", "")
                title = entry.get("title", "")
                if "live update" in title.lower() or "live blog" in title.lower():
                    continue
                if link and not is_duplicate(link, title, history):
                    full_text = fetch_full_article(link, entry.get("summary", ""))
                    if len(full_text) > 400:
                        log_trace("Source", feed_url.split("/")[2], "✅ Found", title[:35])
                        extra_web = search_internet_context(title)
                        return {"title": title, "link": link, "content": full_text, "extra_web": extra_web}
        except Exception as e:
            log_trace("Source", feed_url.split("/")[2], "❌ ERR", str(e)[:35])
    return None

def fetch_full_article(url, fallback_summary=""):
    try:
        r = requests.get(f"https://r.jina.ai/{url}", headers={"Accept": "text/plain"}, timeout=20)
        if r.status_code == 200 and len(r.text) > 450:
            return r.text[:6500]
    except Exception:
        pass
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text()) > 40]
            text = "\n".join(paras)
            if len(text) > 350:
                return text[:6500]
    except Exception:
        pass
    return fallback_summary

def get_stock_image_candidates(keyword):
    """ধাপ ১: Pixabay ও Wikimedia থেকে সর্বোচ্চ ২টি আসল ছবি খোঁজা"""
    candidates = []

    pixabay_key = os.getenv("PIXABAY_API_KEY")
    if pixabay_key:
        try:
            url = f"https://pixabay.com/api/?key={pixabay_key}&q={urllib.parse.quote(keyword)}&image_type=photo&orientation=horizontal&per_page=3"
            hits = requests.get(url, timeout=15).json().get("hits", [])
            if hits:
                candidates.append((hits[0]["largeImageURL"], f"ছবি: {hits[0].get('user', 'Pixabay')} / Pixabay (CC0)"))
        except Exception as e:
            log_trace("Image", "Pixabay", "❌ ERR", str(e)[:35])

    try:
        wm_url = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrsearch={urllib.parse.quote(keyword)}&gsrnamespace=6&gsrlimit=4"
            "&prop=imageinfo&iiprop=url|extmetadata&format=json"
        )
        pages = requests.get(wm_url, headers={"User-Agent": "AutoMediaEmpireBot/2.0"}, timeout=15).json().get("query", {}).get("pages", {})
        allowed = ["cc0", "cc by", "cc-by", "public domain"]
        for _, p in pages.items():
            info = p.get("imageinfo", [{}])[0]
            img_url = info.get("url", "")
            lic = info.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "").lower()
            if img_url.lower().endswith((".jpg", ".jpeg", ".png")) and any(a in lic for a in allowed):
                candidates.append((img_url, f"ছবি: Wikimedia Commons ({lic.upper()})"))
                break
    except Exception as e:
        log_trace("Image", "Wikimedia", "❌ ERR", str(e)[:35])

    return candidates[:2]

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
    """ধাপ ২: ২টি স্টক ছবি ফেল করলে Cloudflare AI দিয়ে ওয়াটারমার্ক-ছাড়া ছবি বানানো"""
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        return None

    clean_prompt = f"Editorial tech and science news photography, ultra realistic, clean lighting, {ai_prompt}, no text, no watermark"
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
    clean_prompt = urllib.parse.quote(f"Editorial news photography, realistic, high resolution, {ai_prompt}, no text, no watermark")
    return f"https://image.pollinations.ai/prompt/{clean_prompt}?width=1200&height=675&nologo=true"
                    
