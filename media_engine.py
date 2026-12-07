import os
import io
import time
import random
import base64
import subprocess
import urllib.parse
import requests
import feedparser
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from ai_engine import log_trace

RSS_FEEDS = [
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
    ("The Verge Tech", "https://www.theverge.com/rss/index.xml"),
    ("Wired AI", "https://www.wired.com/feed/tag/ai/latest/rss"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/top/technology.xml"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
    ("Space.com", "https://www.space.com/feeds/all")
]

def scrape_article_text(url):
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
            return "\n".join(paras[:18])[:5500]
    except Exception:
        pass
    return ""

def fetch_latest_news(history):
    posted_urls = {h.get("url") for h in history}
    feeds = list(RSS_FEEDS)
    random.shuffle(feeds)

    for source_name, feed_url in feeds:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:6]:
                link = entry.get("link", "")
                title = entry.get("title", "").strip()
                if not link or link in posted_urls:
                    continue
                summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)
                full_text = scrape_article_text(link)
                content = full_text if len(full_text) > len(summary) else summary
                if len(content) < 120:
                    continue
                log_trace("Source", source_name, "✅ Found", title[:45])
                return {
                    "title": title,
                    "link": link,
                    "source_name": source_name,
                    "content": content,
                    "extra_web": ""
                }
        except Exception:
            continue
    return None

def fetch_custom_topic_data(topic):
    log_trace("Mode", "Custom-Topic", "✅ Active", topic[:45])
    q = urllib.parse.quote(topic)
    gnews_url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    snippets = []
    best_link = ""
    best_source = "আন্তর্জাতিক সংবাদমাধ্যম"

    try:
        feed = feedparser.parse(gnews_url)
        for entry in feed.entries[:5]:
            t = entry.get("title", "")
            pub = entry.get("published", "")
            src = entry.get("source", {}).get("title", "") if isinstance(entry.get("source"), dict) else ""
            if not best_link and entry.get("link"):
                best_link = entry.get("link")
                if src:
                    best_source = src
            snippets.append(f"- [{pub}] {t} ({src})")
        if snippets:
            log_trace("Google-News-RSS", "Custom-Search", "✅ Found", f"{len(snippets)} headlines")
    except Exception as e:
        log_trace("Google-News-RSS", "Custom-Search", "⚠️ Skip", str(e)[:35])

    return {
        "title": topic,
        "link": best_link,
        "source_name": best_source,
        "content": f"Custom Topic requested by Editor: {topic}",
        "extra_web": "\n".join(snippets)
    }

def get_stock_image_candidates(keyword):
    candidates = []
    q = urllib.parse.quote(keyword)

    # ১. Pixabay (হাই-কোয়ালিটি ফ্রি ছবি)
    px_key = os.getenv("PIXABAY_API_KEY")
    if px_key:
        try:
            r = requests.get(f"https://pixabay.com/api/?key={px_key}&q={q}&image_type=photo&orientation=horizontal&per_page=4", timeout=15)
            if r.status_code == 200:
                for hit in r.json().get("hits", []):
                    if hit.get("largeImageURL"):
                        user = hit.get("user") or "Pixabay"
                        candidates.append((hit["largeImageURL"], f"Photo: {user} / Pixabay"))
        except Exception:
            pass

    # ২. Openverse ব্যাকআপ
    try:
        r = requests.get(f"https://api.openverse.org/v1/images/?q={q}&page_size=4", timeout=15)
        if r.status_code == 200:
            for item in r.json().get("results", []):
                if item.get("url"):
                    creator = item.get("creator") or "Openverse"
                    candidates.append((item["url"], f"Photo: {creator} / Openverse"))
    except Exception:
        pass
    return candidates[:5]

def create_pro_thumbnail(img_bytes):
    try:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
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

        overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for y in range(int(target_h * 0.65), target_h):
            alpha = int(170 * ((y - target_h * 0.65) / (target_h * 0.35)))
            draw.line([(0, y), (target_w, y)], fill=(10, 18, 30, alpha))

        badge_text = "THE DAILY INSIGHT"
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
        except Exception:
            font = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), badge_text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad_x, pad_y = 20, 12
        box = [32, 28, 32 + tw + pad_x * 2, 28 + th + pad_y * 2]
        draw.rounded_rectangle(box, radius=8, fill=(15, 76, 129, 230))
        draw.text((32 + pad_x, 28 + pad_y - 2), badge_text, font=font, fill=(255, 255, 255, 255))
        draw.rectangle([0, target_h - 8, target_w, target_h], fill=(15, 76, 129, 255))

        final_img = Image.alpha_composite(img, overlay).convert("RGB")
        buf = io.BytesIO()
        final_img.save(buf, format="JPEG", quality=88, optimize=True)
        log_trace("Thumbnail-Maker", "Pillow-16:9", "✅ Styled")
        return buf.getvalue()
    except Exception as e:
        log_trace("Thumbnail-Maker", "Pillow", "⚠️ Raw-Fallback", str(e)[:35])
        return img_bytes

def push_bytes_to_github(img_bytes, prefix="thumb"):
    repo = os.getenv("GITHUB_REPOSITORY", "quettabrowse/Auto-Media-Empire")
    try:
        styled_bytes = create_pro_thumbnail(img_bytes)
        os.makedirs("images", exist_ok=True)
        fname = f"images/{prefix}_{int(time.time())}.jpg"
        with open(fname, "wb") as f:
            f.write(styled_bytes)

        subprocess.run(["git", "config", "--global", "user.name", "Auto-Media-Bot"], check=False)
        subprocess.run(["git", "config", "--global", "user.email", "bot@users.noreply.github.com"], check=False)
        subprocess.run(["git", "add", fname], check=True)
        subprocess.run(["git", "commit", "-m", f"Add thumbnail {fname} [skip ci]"], check=True)
        subprocess.run(["git", "push"], check=True)

        raw_url = f"https://raw.githubusercontent.com/{repo}/main/{fname}"
        log_trace("GitHub-Img", "Push", "✅ OK", fname.split("/")[-1])
        return raw_url
    except Exception as e:
        log_trace("GitHub-Img", "Push", "❌ FAIL", str(e)[:40])
        return None

def save_and_push_image_to_github(img_url):
    try:
        r = requests.get(img_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code == 200 and len(r.content) > 5000:
            pushed = push_bytes_to_github(r.content, prefix="news")
            if pushed:
                return pushed
        else:
            log_trace("GitHub-Img", "Download", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace("GitHub-Img", "Download", "❌ ERR", str(e)[:35])
    return img_url

def generate_cloudflare_image(prompt):
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        log_trace("AI-Image", "Cloudflare", "⚠️ Skip", "No Keys")
        return None
    try:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, json={"prompt": prompt}, timeout=45)
        if r.status_code == 200:
            b64_img = r.json()["result"]["image"]
            log_trace("AI-Image", "Cloudflare/flux-1-schnell", "✅ OK")
            return push_bytes_to_github(base64.b64decode(b64_img), prefix="cf_ai")
        log_trace("AI-Image", "Cloudflare", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace("AI-Image", "Cloudflare", "❌ FAIL", str(e)[:35])
    return None

def get_pollinations_url(prompt):
    q = urllib.parse.quote(prompt[:220])
    log_trace("Image-Fallback", "Pollinations", "⚡ Used")
    return f"https://image.pollinations.ai/prompt/{q}?width=1280&height=720&nologo=true"
            
