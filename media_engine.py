import os
import io
import re
import time
import math
import random
import base64
import html
import urllib.parse
import feedparser
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright
from ai_engine import log_trace

RSS_FEEDS = [
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge Tech", "https://www.theverge.com/rss/index.xml"),
    ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/top/technology.xml"),
    ("The Hindu Sci-Tech", "https://www.thehindu.com/sci-tech/feeder/default.rss"),
    ("Wired", "https://www.wired.com/feed/rss"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
]

BLOCKED_KEYWORDS = [
    "green humour", "cartoon", "comic", "crossword", "sudoku", "podcast",
    "walmart", "best buy", "target", "black friday", "cyber monday",
    "holiday bundle", "deal", "deals", "coupon", "discount", "$ off", "% off",
    "buy now", "gift guide", "prime day", "save $", "price drop"
]

def is_blocked_topic(title, link=""):
    text = f"{title} {link}".lower()
    for kw in BLOCKED_KEYWORDS:
        if kw in text:
            return True
    return False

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
            paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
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
            for entry in feed.entries[:8]:
                link = entry.get("link", "")
                title = entry.get("title", "").strip()
                if not link or link in posted_urls or not title:
                    continue
                if is_blocked_topic(title, link):
                    log_trace("Filter", source_name, "⏭️ Skipped", title[:40])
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
                    "content": content,
                    "extra_web": extra_web,
                }
        except Exception:
            continue
    return None

def fetch_pixabay_candidates(keyword, count=6):
    api_key = os.getenv("PIXABAY_API_KEY")
    if not api_key:
        return []
    try:
        q = urllib.parse.quote(keyword)
        url = f"https://pixabay.com/api/?key={api_key}&q={q}&image_type=photo&orientation=horizontal&safesearch=true&per_page={count}"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            hits = r.json().get("hits", [])
            candidates = []
            for h in hits[:count]:
                img_url = h.get("largeImageURL") or h.get("webformatURL")
                user = h.get("user", "Pixabay")
                if img_url:
                    ir = requests.get(img_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                    if ir.status_code == 200 and len(ir.content) > 5000:
                        candidates.append({"bytes": ir.content, "credit": f"Image: {user} / Pixabay"})
            return candidates
    except Exception as e:
        log_trace("Pixabay", "Search", "❌ FAIL", str(e)[:35])
    return []

def build_image_grid(candidates):
    if not candidates:
        return None
    cell_w, cell_h = 400, 260
    cols = 2
    rows = math.ceil(len(candidates) / cols)
    grid = Image.new("RGB", (cols * cell_w, rows * cell_h), (25, 25, 25))
    draw = ImageDraw.Draw(grid)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    except Exception:
        font = ImageFont.load_default()

    for i, cand in enumerate(candidates):
        try:
            img = Image.open(io.BytesIO(cand["bytes"])).convert("RGB")
            img.thumbnail((cell_w - 10, cell_h - 10), Image.Resampling.LANCZOS)
            r, c = divmod(i, cols)
            x = c * cell_w + (cell_w - img.width) // 2
            y = r * cell_h + (cell_h - img.height) // 2
            grid.paste(img, (x, y))
            bx, by = c * cell_w + 10, r * cell_h + 10
            draw.rectangle([bx, by, bx + 50, by + 46], fill=(220, 38, 38))
            draw.text((bx + 14, by + 4), str(i + 1), fill=(255, 255, 255), font=font)
        except Exception:
            continue

    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=82)
    return buf.getvalue()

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
            json={"prompt": f"{prompt}, ultra realistic editorial photography, high detail, 16:9, no text, no watermark"},
            timeout=45,
        )
        if r.status_code == 200:
            img_b64 = r.json().get("result", {}).get("image")
            if img_b64:
                log_trace("AI-Image", "Cloudflare/flux-1-schnell", "✅ OK")
                return base64.b64decode(img_b64)
    except Exception as e:
        log_trace("AI-Image", "Cloudflare", "❌ FAIL", str(e)[:40])
    return None

def style_blog_image_16_9(raw_bytes):
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    target_w, target_h = 1280, 720
    img_ratio = img.width / img.height
    target_ratio = target_w / target_h
    if img_ratio > target_ratio:
        new_w = int(img.height * target_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, img.height))
    else:
        new_h = int(img.width / target_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, img.width, top + new_h))
    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle([30, 26, 290, 68], radius=8, fill=(15, 23, 42, 210))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    except Exception:
        font = ImageFont.load_default()
    draw.text((46, 35), "THE DAILY INSIGHT", fill=(255, 255, 255, 255), font=font)

    final_img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    buf = io.BytesIO()
    final_img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()

def create_social_news_card(raw_bytes, headline_bn):
    b64_img = base64.b64encode(raw_bytes).decode("utf-8")
    safe_title = html.escape(headline_bn)
    html_doc = f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@600;700&display=swap" rel="stylesheet">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    width: 1080px; height: 1350px;
    background: #0b1120;
    font-family: 'Hind Siliguri', 'Noto Sans Bengali', 'Lohit Bengali', sans-serif;
    overflow: hidden;
    display: flex; flex-direction: column;
  }}
  .top-img-wrap {{
    width: 1080px; height: 740px;
    position: relative; overflow: hidden;
    background: #0f172a;
    display: flex; align-items: center; justify-content: center;
  }}
  .top-img-bg {{
    position: absolute; inset: 0;
    background: url('data:image/jpeg;base64,{b64_img}') center/cover no-repeat;
    filter: blur(22px) brightness(0.45);
    transform: scale(1.1);
  }}
  .top-img {{
    position: relative; z-index: 2;
    max-width: 100%; max-height: 100%;
    object-fit: contain;
    box-shadow: 0 10px 40px rgba(0,0,0,0.6);
  }}
  .badge {{
    position: absolute; top: 36px; left: 40px; z-index: 5;
    background: #dc2626; color: #fff;
    padding: 10px 26px; border-radius: 8px;
    font-size: 26px; font-weight: 700; letter-spacing: 1px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.5);
  }}
  .bottom-card {{
    flex: 1;
    background: linear-gradient(180deg, #0f172a 0%, #020617 100%);
    padding: 50px 56px 46px 56px;
    display: flex; flex-direction: column; justify-content: space-between;
    border-top: 8px solid #38bdf8;
  }}
  .headline {{
    color: #f8fafc;
    font-size: 58px; font-weight: 700; line-height: 1.32;
    text-shadow: 0 2px 10px rgba(0,0,0,0.5);
  }}
  .footer-bar {{
    display: flex; justify-content: space-between; align-items: center;
    border-top: 2px solid #1e293b; padding-top: 26px;
    color: #94a3b8; font-size: 28px; font-weight: 600;
  }}
  .brand {{ color: #38bdf8; font-weight: 700; font-size: 32px; }}
</style>
</head>
<body>
  <div class="top-img-wrap">
    <div class="top-img-bg"></div>
    <img class="top-img" src="data:image/jpeg;base64,{b64_img}" />
    <div class="badge">THE DAILY INSIGHT</div>
  </div>
  <div class="bottom-card">
    <div class="headline">{safe_title}</div>
    <div class="footer-bar">
      <div class="brand">thedailyinsightbangla.blogspot.com</div>
      <div>বিস্তারিত কমেন্ট / বায়ো-তে ➔</div>
    </div>
  </div>
</body>
</html>"""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1080, "height": 1350})
            page.set_content(html_doc, wait_until="networkidle")
            card_bytes = page.screenshot(type="jpeg", quality=90)
            browser.close()
            log_trace("Social-Card", "Playwright-4:5", "✅ Created")
            return card_bytes
    except Exception as e:
        log_trace("Social-Card", "Playwright", "❌ FAIL", str(e)[:40])
        return style_blog_image_16_9(raw_bytes)

def upload_to_imgbb(img_bytes, name="img"):
    api_key = os.getenv("IMGBB_API_KEY")
    if not api_key:
        log_trace("ImgBB", "Upload", "❌ FAIL", "No IMGBB_API_KEY")
        return None
    try:
        b64 = base64.b64encode(img_bytes).decode("utf-8")
        r = requests.post(
            "https://api.imgbb.com/1/upload",
            data={"key": api_key, "image": b64, "name": f"{name}_{int(time.time())}"},
            timeout=35,
        )
        if r.status_code == 200:
            url = r.json()["data"]["url"]
            log_trace("ImgBB", "Upload", "✅ OK", name)
            return url
        log_trace("ImgBB", "Upload", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace("ImgBB", "Upload", "❌ ERR", str(e)[:40])
    return None
