import os
import io
import re
import time
import random
import base64
import subprocess
import urllib.parse
import feedparser
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from ai_engine import log_trace

# 0 দেওয়া আছে যাতে পুরোনো কোনো ছবি ডিলিট না হয়
MAX_SAVED_IMAGES = 0
IMAGE_DIR = "images"

RSS_FEEDS = [
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge Tech", "https://www.theverge.com/rss/index.xml"),
    ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/top/technology.xml"),
    ("The Hindu Sci-Tech", "https://www.thehindu.com/sci-tech/feeder/default.rss"),
    ("Wired", "https://www.wired.com/feed/rss")
]

def clean_html(raw_html):
    soup = BeautifulSoup(raw_html or "", "html.parser")
    for s in soup(["script", "style", "nav", "footer", "aside"]):
        s.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()

def fetch_article_text(url):
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paras = [p.get_text(" ").strip() for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
            return "\n".join(paras[:25])[:6000]
    except Exception:
        pass
    return ""

def fetch_google_news_rss(query):
    try:
        q = urllib.parse.quote(query)
        feed = feedparser.parse(f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en")
        snippets = []
        for e in feed.entries[:5]:
            snippets.append(f"- {e.get('title', '')} ({e.get('published', '')})")
        return "\n".join(snippets)
    except Exception:
        return ""

def fetch_latest_news(history):
    posted_urls = {h.get("url") for h in history if h.get("url")}
    feeds = list(RSS_FEEDS)
    random.shuffle(feeds)
    for source_name, rss_url in feeds:
        try:
            feed = feedparser.parse(rss_url)
            for entry in feed.entries[:6]:
                link = entry.get("link", "")
                title = entry.get("title", "").strip()
                if not link or link in posted_urls or not title:
                    continue
                full_text = fetch_article_text(link)
                summary = clean_html(entry.get("summary", ""))
                content = full_text if len(full_text) > 300 else summary
                extra_web = fetch_google_news_rss(title[:70])
                log_trace("Source", source_name, "✅ Found", title[:45])
                return {
                    "title": title,
                    "link": link,
                    "source_name": source_name,
                    "content": content[:6000],
                    "extra_web": extra_web
                }
        except Exception as e:
            log_trace("RSS", source_name, "❌ ERR", str(e)[:35])
    return None

def fetch_custom_topic_data(topic):
    extra_web = fetch_google_news_rss(topic)
    log_trace("Custom-Topic", "Manual", "✅ Set", topic[:45])
    return {
        "title": topic,
        "link": "",
        "source_name": "আন্তর্জাতিক সংবাদমাধ্যম",
        "content": extra_web,
        "extra_web": extra_web
    }

def get_stock_image_candidates(keyword):
    candidates = []
    pix_key = os.getenv("PIXABAY_API_KEY")
    if pix_key:
        try:
            r = requests.get(
                "https://pixabay.com/api/",
                params={"key": pix_key, "q": keyword, "image_type": "photo", "orientation": "horizontal", "per_page": 5, "safesearch": "true"},
                timeout=15
            ).json()
            for hit in r.get("hits", [])[:4]:
                candidates.append((hit["largeImageURL"], f"Image: {hit.get('user', 'Pixabay')} / Pixabay"))
        except Exception:
            pass

    try:
        r = requests.get(
            "https://api.openverse.org/v1/images/",
            params={"q": keyword, "page_size": 4, "aspect_ratio": "wide"},
            headers={"User-Agent": "AutoMediaEmpire/1.0"},
            timeout=15
        ).json()
        for item in r.get("results", [])[:3]:
            if item.get("url"):
                creator = item.get("creator") or "Openverse"
                candidates.append((item["url"], f"Image: {creator} / Openverse"))
    except Exception:
        pass
    return candidates

def style_thumbnail_16_9(raw_bytes):
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    target_w, target_h = 1280, 720
    src_ratio = img.width / img.height
    tgt_ratio = target_w / target_h
    if src_ratio > tgt_ratio:
        new_w = int(img.height * tgt_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, img.height))
    else:
        new_h = int(img.width / tgt_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, img.width, top + new_h))
    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle([(28, 26), (310, 72)], radius=8, fill=(15, 76, 129, 230))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    except Exception:
        font = ImageFont.load_default()
    draw.text((46, 36), "THE DAILY INSIGHT", fill=(255, 255, 255, 255), font=font)

    final_img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    buf = io.BytesIO()
    final_img.save(buf, format="JPEG", quality=88, optimize=True)
    log_trace("Thumbnail-Maker", "Pillow-16:9", "✅ Styled")
    return buf.getvalue()

def cleanup_old_images():
    if MAX_SAVED_IMAGES <= 0 or not os.path.exists(IMAGE_DIR):
        return
    files = [
        os.path.join(IMAGE_DIR, f)
        for f in os.listdir(IMAGE_DIR)
        if f.lower().endswith((".jpg", ".jpeg", ".png"))
    ]
    if len(files) <= MAX_SAVED_IMAGES:
        return
    files.sort(key=lambda x: os.path.getmtime(x))
    to_remove = files[:-MAX_SAVED_IMAGES]
    for path in to_remove:
        try:
            os.remove(path)
        except Exception:
            pass
    log_trace("Image-Cleanup", f"Kept latest {MAX_SAVED_IMAGES}", "🧹 Cleaned", f"Removed {len(to_remove)}")

def save_image_bytes_to_repo(img_bytes, prefix="img"):
    os.makedirs(IMAGE_DIR, exist_ok=True)
    styled_bytes = style_thumbnail_16_9(img_bytes)
    filename = f"{prefix}_{int(time.time())}.jpg"
    filepath = os.path.join(IMAGE_DIR, filename)
    with open(filepath, "wb") as f:
        f.write(styled_bytes)
    cleanup_old_images()

    # ছবিটি সাথে সাথে GitHub-এ Push করা যাতে Blogger ও Facebook সাথে সাথেই পায়
    try:
        subprocess.run(["git", "config", "user.name", "Auto-Media-Bot"], check=False)
        subprocess.run(["git", "config", "user.email", "bot@users.noreply.github.com"], check=False)
        subprocess.run(["git", "add", IMAGE_DIR], check=True)
        subprocess.run(["git", "commit", "-m", f"Add image {filename}"], check=False)
        subprocess.run(["git", "push"], check=True)
        time.sleep(4)
    except Exception as e:
        log_trace("GitHub-Push", "Image", "❌ FAIL", str(e)[:40])

    repo = os.getenv("GITHUB_REPOSITORY", "")
    branch = os.getenv("GITHUB_REF_NAME", "main")
    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{IMAGE_DIR}/{filename}"
    log_trace("GitHub-Img", "Pushed", "✅ OK", filename)
    return raw_url

def save_and_push_image_to_github(image_url):
    r = requests.get(image_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
    if r.status_code == 200 and len(r.content) > 5000:
        return save_image_bytes_to_repo(r.content, prefix="stock")
    return image_url

def generate_cloudflare_image(prompt):
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        return None
    try:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        r = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json={"prompt": f"{prompt}, ultra realistic editorial photography, high detail, 16:9, no text"},
            timeout=45
        )
        if r.status_code == 200:
            data = r.json()
            img_b64 = data.get("result", {}).get("image")
            if img_b64:
                log_trace("AI-Image", "Cloudflare/flux-1-schnell", "✅ OK")
                return save_image_bytes_to_repo(base64.b64decode(img_b64), prefix="cf_ai")
    except Exception as e:
        log_trace("AI-Image", "Cloudflare", "❌ FAIL", str(e)[:40])
    return None

def get_pollinations_url(prompt):
    q = urllib.parse.quote(f"{prompt}, realistic tech photography, no text")
    return f"https://image.pollinations.ai/prompt/{q}?width=1280&height=720&nologo=true"
