import os
import io
import re
import time
import math
import random
import base64
import html
import subprocess
import urllib.parse
import feedparser
import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright
from ai_engine import log_trace

WIKI_HEADERS = {"User-Agent": "AutoMediaEmpireBot/2.0 (https://thedailyinsightbangla.blogspot.com)"}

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

CATEGORY_THEMES = {
    "AI নিউজ": {"badge_bg": "#0284c7", "accent": "#38bdf8", "bg_top": "#0f172a", "bg_bot": "#020617"},
    "মহাকাশ ও বিজ্ঞান": {"badge_bg": "#7c3aed", "accent": "#a78bfa", "bg_top": "#1e1b4b", "bg_bot": "#09071a"},
    "ভারতের বিশ্বজয়": {"badge_bg": "#dc2626", "accent": "#f87171", "bg_top": "#2a0a0a", "bg_bot": "#0f0404"},
    "টেকনোলজি": {"badge_bg": "#0d9488", "accent": "#2dd4bf", "bg_top": "#042f2e", "bg_bot": "#021313"},
}


def is_blocked_topic(title, link=""):
    text = f"{title} {link}".lower()
    for kw in BLOCKED_KEYWORDS:
        if kw in text:
            return True
    return False


def is_similar_title(new_title, recent_titles):
    new_words = set(re.findall(r"[a-z0-9]{4,}", new_title.lower()))
    if len(new_words) < 3:
        return False
    for old_t in recent_titles[-20:]:
        old_words = set(re.findall(r"[a-z0-9]{4,}", (old_t or "").lower()))
        if not old_words:
            continue
        overlap = len(new_words & old_words) / max(1, min(len(new_words), len(old_words)))
        if overlap >= 0.65:
            return True
    return False


def clean_html(raw_html):
    soup = BeautifulSoup(raw_html or "", "html.parser")
    for s in soup(["script", "style", "nav", "footer", "aside"]):
        s.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()


def fetch_article_text(url):
    text = ""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            paras = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
            text = "\n".join(paras[:25])[:6000]
    except Exception:
        pass

    if len(text) < 400:
        try:
            jr = requests.get(f"https://r.jina.ai/{url}", headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            if jr.status_code == 200:
                j_txt = jr.text.strip()
                low = j_txt[:600].lower()
                if "subscribe to read" not in low and "sign in to continue" not in low and len(j_txt) > 300:
                    log_trace("Jina-Reader", "r.jina.ai", "✅ OK", f"{len(j_txt[:6000])} chars")
                    return j_txt[:6000]
        except Exception:
            pass
    return text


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


def fetch_candidate_news(history, max_candidates=8):
    posted_urls = {h.get("url") for h in history if h.get("url")}
    recent_titles = [h.get("title", "") for h in history if h.get("title")]
    feeds = list(RSS_FEEDS)
    random.shuffle(feeds)
    candidates = []

    for source_name, rss_url in feeds:
        if len(candidates) >= max_candidates:
            break
        try:
            feed = feedparser.parse(rss_url)
            for entry in feed.entries[:4]:
                link = entry.get("link", "").strip()
                title = entry.get("title", "").strip()
                if not link or not title or link in posted_urls:
                    continue
                if is_blocked_topic(title, link) or is_similar_title(title, recent_titles):
                    continue
                summary = clean_html(entry.get("summary", ""))
                candidates.append({
                    "title": title,
                    "link": link,
                    "source_name": source_name,
                    "summary": summary[:1000],
                })
                recent_titles.append(title)
                if len(candidates) >= max_candidates:
                    break
        except Exception:
            continue
    return candidates


def fetch_nasa_candidates(keyword, count=4):
    try:
        q = urllib.parse.quote(keyword)
        url = f"https://images-api.nasa.gov/search?q={q}&media_type=image"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            items = r.json().get("collection", {}).get("items", [])
            candidates = []
            for it in items[: count + 2]:
                links = it.get("links", [])
                img_url = next((l.get("href") for l in links if l.get("render") == "image"), None)
                if img_url:
                    ir = requests.get(img_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                    if ir.status_code == 200 and len(ir.content) > 8000:
                        candidates.append({"bytes": ir.content, "credit": "Image: NASA (Public Domain)"})
                        if len(candidates) >= count:
                            break
            if candidates:
                log_trace("NASA-Images", "Public-API", "✅ OK", f"{len(candidates)} photos")
            return candidates
    except Exception as e:
        log_trace("NASA-Images", "Search", "❌ FAIL", str(e)[:35])
    return []


def fetch_wikimedia_candidates(keyword, count=4):
    try:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {keyword}",
            "gsrnamespace": 6,
            "gsrlimit": count + 4,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": 1200,
            "format": "json",
        }
        r = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=WIKI_HEADERS, timeout=15)
        if r.status_code == 200:
            pages = r.json().get("query", {}).get("pages", {})
            candidates = []
            for p in pages.values():
                ii = p.get("imageinfo", [{}])[0]
                img_url = ii.get("thumburl") or ii.get("url")
                if not img_url or any(img_url.lower().endswith(ext) for ext in (".svg", ".pdf", ".tif", ".tiff")):
                    continue
                meta = ii.get("extmetadata", {})
                artist_raw = meta.get("Artist", {}).get("value", "Wikimedia Contributor")
                artist = clean_html(artist_raw)[:40] or "Wikimedia"
                lic = meta.get("LicenseShortName", {}).get("value", "CC")
                try:
                    ir = requests.get(img_url, headers=WIKI_HEADERS, timeout=15)
                    if ir.status_code == 200 and len(ir.content) > 10000:
                        candidates.append({"bytes": ir.content, "credit": f"Image: {artist} / Wikimedia ({lic})"})
                        if len(candidates) >= count:
                            break
                except Exception:
                    continue
            if candidates:
                log_trace("Wikimedia-Images", "Commons-API", "✅ OK", f"{len(candidates)} real photos")
            return candidates
    except Exception as e:
        log_trace("Wikimedia-Images", "Commons-API", "❌ FAIL", str(e)[:35])
    return []


def fetch_openverse_candidates(keyword, count=4):
    try:
        params = {"q": keyword, "page_size": count + 3, "mature": "false"}
        r = requests.get("https://api.openverse.org/v1/images/", params=params, headers=WIKI_HEADERS, timeout=15)
        if r.status_code == 200:
            results = r.json().get("results", [])
            candidates = []
            for item in results:
                img_url = item.get("url") or item.get("thumbnail")
                if not img_url:
                    continue
                creator = (item.get("creator") or "Openverse")[:35]
                lic = (item.get("license") or "CC").upper()
                try:
                    ir = requests.get(img_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                    if ir.status_code == 200 and len(ir.content) > 10000:
                        candidates.append({"bytes": ir.content, "credit": f"Image: {creator} / Openverse ({lic})"})
                        if len(candidates) >= count:
                            break
                except Exception:
                    continue
            if candidates:
                log_trace("Openverse-Images", "Openverse-API", "✅ OK", f"{len(candidates)} real photos")
            return candidates
    except Exception as e:
        log_trace("Openverse-Images", "Openverse-API", "❌ FAIL", str(e)[:35])
    return []


def fetch_pixabay_candidates(keyword, count=5):
    api_key = os.getenv("PIXABAY_API_KEY")
    if not api_key:
        return []
    try:
        q = urllib.parse.quote(keyword)
        url = f"https://pixabay.com/api/?key={api_key}&q={q}&image_type=photo&orientation=horizontal&safesearch=true&per_page={count + 2}"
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
            if candidates:
                log_trace("Pixabay-Images", "Pixabay-API", "✅ OK", f"{len(candidates)} photos")
            return candidates
    except Exception as e:
        log_trace("Pixabay", "Search", "❌ FAIL", str(e)[:35])
    return []


def build_image_grid(candidates, start_idx=1):
    if not candidates:
        return None
    cell_w, cell_h = 440, 290
    cols = 2
    rows = math.ceil(len(candidates) / cols)
    grid = Image.new("RGB", (cols * cell_w, rows * cell_h), (25, 25, 25))
    draw = ImageDraw.Draw(grid)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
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
            num_str = str(start_idx + i)
            box_w = 56 if len(num_str) == 1 else 74
            draw.rectangle([bx, by, bx + box_w, by + 46], fill=(220, 38, 38))
            draw.text((bx + 12, by + 4), num_str, fill=(255, 255, 255), font=font)
        except Exception:
            continue

    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def generate_cloudflare_image(prompt):
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        return None
    try:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        realistic_prompt = (
            f"{prompt}, shot on 35mm DSLR camera, natural daylight, authentic photojournalism style, "
            "ultra realistic editorial photography, sharp focus, 16:9, no text, no watermark, no cartoon"
        )
        r = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json={"prompt": realistic_prompt},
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

    overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    except Exception:
        font = ImageFont.load_default()
    draw.rounded_rectangle([24, 24, 275, 66], radius=8, fill=(15, 23, 42, 210))
    draw.text((40, 32), "THE DAILY INSIGHT", fill=(255, 255, 255, 255), font=font)

    final_img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    buf = io.BytesIO()
    final_img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()


def _render_playwright_card(html_doc, width, height, label):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": width, "height": height})
            try:
                page.set_content(html_doc, wait_until="load", timeout=15000)
                page.wait_for_timeout(800)
            except Exception:
                pass
            card_bytes = page.screenshot(type="jpeg", quality=88)
            browser.close()
            log_trace(label, f"Playwright-{width}x{height}", "✅ Created")
            return card_bytes
    except Exception as e:
        log_trace(label, "Playwright", "❌ FAIL", str(e)[:40])
        return None


def create_social_news_card(raw_bytes, headline_bn, category="টেকনোলজি"):
    theme = CATEGORY_THEMES.get(category, CATEGORY_THEMES["টেকনোলজি"])
    safe_title = html.escape(headline_bn)
    safe_cat = html.escape(category)

    if raw_bytes:
        b64_img = base64.b64encode(raw_bytes).decode("utf-8")
        top_section = f"""
        <div class="top-img-wrap">
            <div class="top-img-bg" style="background: url('data:image/jpeg;base64,{b64_img}') center/cover no-repeat;"></div>
            <img class="top-img" src="data:image/jpeg;base64,{b64_img}" />
            <div class="badge">THE DAILY INSIGHT</div>
            <div class="cat-badge">{safe_cat}</div>
        </div>
        """
    else:
        top_section = f"""
        <div class="top-img-wrap" style="background: linear-gradient(135deg, {theme['badge_bg']}, {theme['bg_top']});">
            <div class="badge">THE DAILY INSIGHT</div>
            <div class="cat-badge">{safe_cat}</div>
        </div>
        """

    html_doc = f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@600;700&display=swap" rel="stylesheet">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ width: 1080px; height: 1350px; background: {theme['bg_bot']}; font-family: 'Hind Siliguri', 'Noto Sans Bengali', sans-serif; display: flex; flex-direction: column; overflow: hidden; }}
  .top-img-wrap {{ width: 1080px; height: 740px; position: relative; overflow: hidden; background: {theme['bg_top']}; display: flex; align-items: center; justify-content: center; }}
  .top-img-bg {{ position: absolute; inset: 0; filter: blur(22px) brightness(0.45); transform: scale(1.1); }}
  .top-img {{ position: relative; z-index: 2; max-width: 100%; max-height: 100%; object-fit: contain; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }}
  .badge {{ position: absolute; top: 36px; left: 40px; z-index: 5; background: #dc2626; color: #fff; padding: 10px 26px; border-radius: 10px; font-size: 28px; font-weight: 700; letter-spacing: 1px; }}
  .cat-badge {{ position: absolute; top: 36px; right: 40px; z-index: 5; background: {theme['badge_bg']}; color: #fff; padding: 10px 26px; border-radius: 10px; font-size: 28px; font-weight: 700; }}
  .bottom-card {{ flex: 1; background: linear-gradient(180deg, {theme['bg_top']} 0%, {theme['bg_bot']} 100%); padding: 48px 54px 40px; display: flex; flex-direction: column; justify-content: space-between; border-top: 6px solid {theme['accent']}; }}
  .headline {{ color: #f8fafc; font-size: 56px; font-weight: 700; line-height: 1.32; text-shadow: 0 2px 10px rgba(0,0,0,0.4); }}
  .footer-bar {{ display: flex; justify-content: space-between; align-items: center; border-top: 2px solid #1e293b; padding-top: 24px; color: #94a3b8; font-size: 28px; }}
  .brand {{ color: {theme['accent']}; font-weight: 700; font-size: 30px; }}
</style>
</head>
<body>
  {top_section}
  <div class="bottom-card">
    <div class="headline">{safe_title}</div>
    <div class="footer-bar">
      <div class="brand">thedailyinsightbangla.blogspot.com</div>
      <div>বিস্তারিত কমেন্টে / বায়ো-তে ➔</div>
    </div>
  </div>
</body>
</html>"""
    card = _render_playwright_card(html_doc, 1080, 1350, "Social-Card")
    return card or (style_blog_image_16_9(raw_bytes) if raw_bytes else None)


def create_story_news_card(raw_bytes, headline_bn, category="টেকনোলজি"):
    theme = CATEGORY_THEMES.get(category, CATEGORY_THEMES["টেকনোলজি"])
    safe_title = html.escape(headline_bn)
    safe_cat = html.escape(category)
    b64_img = base64.b64encode(raw_bytes).decode("utf-8") if raw_bytes else ""

    img_html = (
        f'<div class="img-box"><div class="img-bg" style="background:url(\'data:image/jpeg;base64,{b64_img}\') center/cover no-repeat;"></div>'
        f'<img class="main-img" src="data:image/jpeg;base64,{b64_img}" /></div>'
        if b64_img else ""
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@600;700&display=swap" rel="stylesheet">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ width: 1080px; height: 1350px; background: {theme['bg_bot']}; font-family: 'Hind Siliguri', 'Noto Sans Bengali', sans-serif; display: flex; flex-direction: column; overflow: hidden; }}
  .top-img-wrap {{ width: 1080px; height: 740px; position: relative; overflow: hidden; background: {theme['bg_top']}; display: flex; align-items: center; justify-content: center; }}
  .top-img-bg {{ position: absolute; inset: 0; filter: blur(22px) brightness(0.45); transform: scale(1.1); }}
  .top-img {{ position: relative; z-index: 2; max-width: 100%; max-height: 100%; object-fit: contain; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }}
  .badge {{ position: absolute; top: 36px; left: 40px; z-index: 5; background: #dc2626; color: #fff; padding: 10px 26px; border-radius: 10px; font-size: 28px; font-weight: 700; letter-spacing: 1px; }}
  .cat-badge {{ position: absolute; top: 36px; right: 40px; z-index: 5; background: {theme['badge_bg']}; color: #fff; padding: 10px 26px; border-radius: 10px; font-size: 28px; font-weight: 700; }}
  .bottom-card {{ flex: 1; background: linear-gradient(180deg, {theme['bg_top']} 0%, {theme['bg_bot']} 100%); padding: 48px 54px 40px; display: flex; flex-direction: column; justify-content: space-between; border-top: 6px solid {theme['accent']}; }}
  .headline {{ color: #f8fafc; font-size: 56px; font-weight: 700; line-height: 1.32; text-shadow: 0 2px 10px rgba(0,0,0,0.4); }}
  .footer-bar {{ display: flex; justify-content: space-between; align-items: center; border-top: 2px solid #1e293b; padding-top: 24px; color: #94a3b8; font-size: 28px; }}
  .brand {{ color: {theme['accent']}; font-weight: 700; font-size: 30px; }}
</style>
</head>
<body>
  {top_section}
  <div class="bottom-card">
    <div class="headline">{safe_title}</div>
    <div class="footer-bar">
      <div class="brand">thedailyinsightbangla.blogspot.com</div>
      <div>বিস্তারিত কমেন্টে / বায়ো-তে ➔</div>
    </div>
  </div>
</body>
</html>"""
    card = _render_playwright_card(html_doc, 1080, 1350, "Social-Card")
    return card or (style_blog_image_16_9(raw_bytes) if raw_bytes else None)


def create_story_news_card(raw_bytes, headline_bn, category="টেকনোলজি"):
    theme = CATEGORY_THEMES.get(category, CATEGORY_THEMES["টেকনোলজি"])
    safe_title = html.escape(headline_bn)
    safe_cat = html.escape(category)
    b64_img = base64.b64encode(raw_bytes).decode("utf-8") if raw_bytes else ""

    img_html = (
        f'<div class="img-box"><div class="img-bg" style="background:url(\'data:image/jpeg;base64,{b64_img}\') center/cover no-repeat;"></div>'
        f'<img class="main-img" src="data:image/jpeg;base64,{b64_img}" /></div>'
        if b64_img else ""
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@600;700&display=swap" rel="stylesheet">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ width: 1080px; height: 1920px; background: linear-gradient(180deg, {theme['bg_top']} 0%, {theme['bg_bot']} 100%); font-family: 'Hind Siliguri', 'Noto Sans Bengali', sans-serif; display: flex; flex-direction: column; justify-content: space-between; padding: 110px 60px 120px; overflow: hidden; }}
  .top-bar {{ display: flex; justify-content: space-between; align-items: center; }}
  .brand-pill {{ background: #dc2626; padding: 14px 30px; border-radius: 10px; font-size: 30px; font-weight: 700; letter-spacing: 1px; color: #fff; }}
  .cat-pill {{ background: {theme['badge_bg']}; padding: 14px 30px; border-radius: 10px; font-size: 30px; font-weight: 700; color: #fff; }}
  .img-box {{ width: 100%; height: 760px; border-radius: 24px; overflow: hidden; position: relative; display: flex; align-items: center; justify-content: center; border: 4px solid {theme['accent']}; }}
  .img-bg {{ position: absolute; inset: 0; filter: blur(24px) brightness(0.45); transform: scale(1.1); }}
  .main-img {{ position: relative; z-index: 2; max-width: 100%; max-height: 100%; object-fit: contain; }}
  .headline {{ font-size: 62px; font-weight: 700; line-height: 1.35; color: #f8fafc; text-align: center; }}
  .cta-box {{ background: {theme['badge_bg']}; padding: 26px 40px; border-radius: 16px; text-align: center; font-size: 34px; font-weight: 700; color: #fff; }}
  .site {{ text-align: center; color: {theme['accent']}; font-size: 30px; font-weight: 700; margin-top: 18px; }}
</style>
</head>
<body>
  <div class="top-bar">
    <div class="brand-pill">THE DAILY INSIGHT</div>
    <div class="cat-pill">{safe_cat}</div>
  </div>
  {img_html}
  <div class="headline">{safe_title}</div>
  <div>
    <div class="cta-box">বিস্তারিত পড়তে আমাদের পেজে ভিজিট করুন ➔</div>
    <div class="site">thedailyinsightbangla.blogspot.com</div>
  </div>
</body>
</html>"""
    return _render_playwright_card(html_doc, 1080, 1920, "Story-Card")


def fetch_nocopyright_music(mood_keyword="ambient technology"):
    """Openverse Audio API (100% Free, No Key, CC0/CC-BY No-Copyright Music)"""
    try:
        params = {
            "q": mood_keyword,
            "category": "music",
            "source": "jamendo",
            "license_type": "commercial",
            "page_size": 8,
            "mature": "false",
        }
        
        r = requests.get("https://api.openverse.org/v1/audio/", params=params, headers=WIKI_HEADERS, timeout=15)
        if r.status_code == 200:
            results = r.json().get("results", [])
            random.shuffle(results)
            for item in results:
                audio_url = item.get("url")
                if not audio_url or not any(ext in audio_url.lower() for ext in (".mp3", ".ogg", ".wav", "audio")):
                    continue
                title = (item.get("title") or "Royalty-Free Track")[:35]
                creator = (item.get("creator") or "CC Artist")[:25]
                lic = (item.get("license") or "CC").upper()
                try:
                    ar = requests.get(audio_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
                    if ar.status_code == 200 and len(ar.content) > 25000:
                        log_trace("Music-Source", "Openverse-Audio", "✅ Selected", f"'{title}' by {creator} ({lic})")
                        return ar.content, f"{title} ({lic})"
                except Exception:
                    continue
    except Exception as e:
        log_trace("Music-Source", "Openverse-Audio", "⚠️ Fallback", str(e)[:35])
    return None, "Soft Ambient Synth"


def create_story_video_mp4(story_card_bytes, audio_bytes=None, output_path="/tmp/story_video.mp4"):
    """FFmpeg দিয়ে ১৫ সেকেন্ডের Video Story বানায় (৪টি স্মুথ অ্যানিমেশন প্যাটার্ন + নো-কপিরাইট গান)"""
    if not story_card_bytes:
        return None
    img_path = "/tmp/story_card.jpg"
    aud_path = "/tmp/story_audio.mp3"
    try:
        with open(img_path, "wb") as f:
            f.write(story_card_bytes)

        # ৪টি ভিন্ন স্মুথ অ্যানিমেশন প্যাটার্ন (বেশি জুম নয় — মাত্র ৩% হালকা মোশন)
        patterns = [
            ("Gentle Zoom-In", "scale=1120:1991,zoompan=z='min(zoom+0.00012,1.035)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=375:s=1080x1920:fps=25"),
            ("Gentle Zoom-Out", "scale=1120:1991,zoompan=z='max(1.035-0.00012*on,1.0)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=375:s=1080x1920:fps=25"),
            ("Subtle Smooth Pan", "scale=1134:1920,zoompan=z='1.0':x='min(on*0.14,54)':y='0':d=375:s=1080x1920:fps=25"),
            ("Clean Fade-In", "scale=1080:1920,fade=t=in:st=0:d=1.2,fade=t=out:st=13.8:d=1.2"),
        ]
        pat_name, vf_filter = random.choice(patterns)

        if audio_bytes:
            with open(aud_path, "wb") as f:
                f.write(audio_bytes)
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-t", "15", "-i", img_path,
                "-ss", "25", "-i", aud_path,
                
                "-vf", vf_filter,
                "-af", "afade=t=in:st=0:d=1,afade=t=out:st=13.5:d=1.5,volume=0.8",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k",
                "-t", "15", "-shortest", output_path,
            ]
        else:
            # অডিও ডাউনলোড ব্যর্থ হলে হালকা কপিরাইট-ফ্রি অ্যাম্বিয়েন্ট টোন
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-t", "15", "-i", img_path,
                "-f", "lavfi", "-t", "15", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-vf", vf_filter,
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-t", "15", output_path,
            ]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 50000:
            log_trace("Story-Video", "FFmpeg-15s", "✅ Created", pat_name)
            return output_path
        log_trace("Story-Video", "FFmpeg-15s", "⚠️ Failed", "Fallback to Photo Story")
    except Exception as e:
        log_trace("Story-Video", "FFmpeg-15s", "❌ ERR", str(e)[:35])
    return None


def upload_to_catbox(img_bytes, name="img"):
    try:
        r = requests.post(
            "https://catbox.moe/user/api.php",
            data={"reqtype": "fileupload"},
            files={"fileToUpload": (f"{name}_{int(time.time())}.jpg", img_bytes, "image/jpeg")},
            timeout=35,
        )
        if r.status_code == 200 and r.text.strip().startswith("http"):
            url = r.text.strip()
            log_trace("Catbox-Backup", "Upload", "✅ OK", name)
            return url
        log_trace("Catbox-Backup", "Upload", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace("Catbox-Backup", "Upload", "❌ ERR", str(e)[:40])
    return None


def upload_image_permanent(img_bytes, name="img"):
    if not img_bytes:
        return None
    api_key = os.getenv("IMGBB_API_KEY")
    if api_key:
        try:
            r = requests.post(
                "https://api.imgbb.com/1/upload",
                data={"key": api_key, "name": f"{name}_{int(time.time())}"},
                files={"image": (f"{name}.jpg", img_bytes, "image/jpeg")},
                timeout=35,
            )
            if r.status_code == 200:
                url = r.json()["data"]["url"]
                log_trace("ImgBB", "Upload", "✅ OK", name)
                return url
            log_trace("ImgBB", "Upload", "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace("ImgBB", "Upload", "❌ ERR", str(e)[:40])

    return upload_to_catbox(img_bytes, name=name)
    
