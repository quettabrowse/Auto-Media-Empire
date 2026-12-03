import os
import time
import subprocess
import urllib.parse
from difflib import SequenceMatcher
import requests
import feedparser
from bs4 import BeautifulSoup
from ai_engine import log_trace

RSS_FEEDS = [
    "https://feeds.feedburner.com/ndtvnews-top-stories",
    "https://www.theverge.com/rss/index.xml",
    "https://techcrunch.com/feed/",
    "https://www.sciencedaily.com/rss/top/science.xml",
    "https://www.espncricinfo.com/rss/content/story/feeds/0.xml"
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
    """ইন্টারনেট থেকে টপিকটির বাড়তি তথ্য ও পটভূমি (DuckDuckGo ফ্রি সার্চ)"""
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
                # LIVE Updates ধরনের ছোট খবর বাদ দেওয়া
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

def get_image_candidates(keyword, ai_image_prompt):
    candidates = []

    pixabay_key = os.getenv("PIXABAY_API_KEY")
    if pixabay_key:
        try:
            url = f"https://pixabay.com/api/?key={pixabay_key}&q={urllib.parse.quote(keyword)}&image_type=photo&orientation=horizontal&per_page=3"
            hits = requests.get(url, timeout=15).json().get("hits", [])
            for h in hits[:2]:
                candidates.append((h["largeImageURL"], f"ছবি: {h.get('user', 'Pixabay')} / Pixabay (CC0)"))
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

    clean_prompt = urllib.parse.quote(f"Editorial news photography, realistic, high resolution, {ai_image_prompt}, no text, no watermark")
    pollinations_url = f"https://image.pollinations.ai/prompt/{clean_prompt}?width=1200&height=675&nologo=true"
    candidates.append((pollinations_url, "ছবি: AI দিয়ে তৈরি (প্রতীকী)"))

    return candidates

def save_and_push_image_to_github(image_url):
    try:
        os.makedirs("images", exist_ok=True)
        filename = f"news_{int(time.time())}.jpg"
        filepath = os.path.join("images", filename)

        r = requests.get(image_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        if r.status_code != 200 or len(r.content) < 5000:
            log_trace("GitHub-Img", "Download", "❌ FAIL", f"HTTP {r.status_code}")
            return image_url

        with open(filepath, "wb") as f:
            f.write(r.content)

        subprocess.run(["git", "config", "--global", "user.name", "Auto-Media-Bot"], check=False)
        subprocess.run(["git", "config", "--global", "user.email", "bot@users.noreply.github.com"], check=False)
        subprocess.run(["git", "add", filepath], check=True)
        subprocess.run(["git", "commit", "-m", f"Add news image {filename}"], check=True)
        subprocess.run(["git", "push"], check=True)

        repo = os.getenv("GITHUB_REPOSITORY", "quettabrowse/Auto-Media-Empire")
        raw_url = f"https://raw.githubusercontent.com/{repo}/main/images/{filename}"
        log_trace("GitHub-Img", "Push", "✅ OK", filename)
        time.sleep(3)
        return raw_url
    except Exception as e:
        log_trace("GitHub-Img", "Push", "⚠️ Fallback URL", str(e)[:40])
        return image_url
                                 
