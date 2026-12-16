import os
import re
import json
import time
from datetime import datetime, timezone, timedelta
import requests
from ai_engine import (
    log_trace, get_trace_summary, extract_json, gemini_live_search,
    run_chain, vision_pick_from_grid, vision_check_bytes
)
from media_engine import (
    fetch_latest_news, fetch_pixabay_candidates, build_image_grid,
    generate_cloudflare_image, style_blog_image_16_9,
    create_social_news_card, upload_to_imgbb
)

HISTORY_FILE = "posted_history.json"

WRITER_CHAIN = [
    {"name": "gemini"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": True},
    {"name": "cohere"},
    {"name": "cloudflare"},
]

CHECKER_CHAIN = [
    {"name": "gemini"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": True},
    {"name": "cohere"},
]

def get_ist_now():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).strftime("%d %B %Y, %I:%M %p IST")

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[-100:], f, ensure_ascii=False, indent=2)

def clean_bengali_title(title):
    if not title:
        return ""
    title = re.sub(r"\s*[-–—|]\s*[^-–—|]*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired|ScienceDaily|MIT|Reuters|AP)[^-–—|]*$", "", title, flags=re.I)
    title = re.sub(r"\s*\([^)]*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired)[^)]*\)\s*$", "", title, flags=re.I)
    return title.strip()

def build_related_posts_html(history):
    recent = [h for h in reversed(history) if h.get("blog_url") and h.get("title")][:2]
    if not recent:
        return ""
    items = "".join(
        f'<li style="margin:6px 0;"><a href="{h["blog_url"]}" style="color:#0f4c81;text-decoration:none;font-weight:600;">{h["title"]}</a></li>'
        for h in recent
    )
    return f"""
<div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:16px 20px;margin:24px 0;">
  <strong style="color:#0f172a;font-size:16px;">আরও পড়ুন:</strong>
  <ul style="margin:10px 0 0 18px;padding:0;">{items}</ul>
</div>"""

def publish_to_blogger(title, html_content, tags):
    token_res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.getenv("BLOGGER_CLIENT_ID"),
            "client_secret": os.getenv("BLOGGER_CLIENT_SECRET"),
            "refresh_token": os.getenv("BLOGGER_REFRESH_TOKEN"),
            "grant_type": "refresh_token",
        },
        timeout=25,
    ).json()
    access_token = token_res.get("access_token")
    if not access_token:
        raise Exception(f"Blogger OAuth failed: {token_res}")

    blog_id = os.getenv("BLOGGER_BLOG_ID")
    url = f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/"
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    payload = {"kind": "blogger#post", "title": title, "content": html_content, "labels": tags[:5]}
    r = requests.post(url, headers=headers, json=payload, timeout=30)
    if r.status_code in (200, 201):
        return r.json().get("url")
    raise Exception(f"Blogger HTTP {r.status_code}: {r.text[:120]}")

def post_to_facebook_and_story(card_url, caption, blog_url):
    page_id = os.getenv("FB_PAGE_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not page_id or not token or not card_url:
        return "Skipped (Missing FB config)"

    # 1. Facebook Feed Photo Post
    r = requests.post(
        f"https://graph.facebook.com/v21.0/{page_id}/photos",
        data={"url": card_url, "caption": caption, "access_token": token},
        timeout=30,
    ).json()
    post_id = r.get("post_id") or r.get("id")
    if not post_id:
        return f"FB Error: {str(r)[:80]}"

    # 2. First Comment with Blog Link
    if blog_url:
        time.sleep(2)
        requests.post(
            f"https://graph.facebook.com/v21.0/{post_id}/comments",
            data={"message": f"বিস্তারিত পড়ুন এখানে 👇\n{blog_url}", "access_token": token},
            timeout=25,
        )

    # 3. Facebook Auto-Story
    story_status = "Story OK"
    try:
        photo_id = r.get("id")
        if photo_id:
            sr = requests.post(
                f"https://graph.facebook.com/v21.0/{page_id}/photo_stories",
                data={"photo_id": photo_id, "access_token": token},
                timeout=25,
            ).json()
            if not sr.get("success") and not sr.get("post_id"):
                story_status = "Story Skip"
    except Exception:
        story_status = "Story Err"

    return f"Success ({post_id} | {story_status})"

def post_to_instagram(card_url, caption):
    ig_id = os.getenv("IG_USER_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not ig_id or not token or not card_url:
        return "Skipped (Missing IG config)"
    try:
        ig_caption = f"{caption}\n\n🔗 বিস্তারিত পড়তে বায়ো-তে থাকা লিংকে ক্লিক করুন (Link in Bio)!"
        c_res = requests.post(
            f"https://graph.facebook.com/v21.0/{ig_id}/media",
            data={"image_url": card_url, "caption": ig_caption, "access_token": token},
            timeout=30,
        ).json()
        creation_id = c_res.get("id")
        if not creation_id:
            return f"IG Container Err: {str(c_res)[:60]}"

        time.sleep(5)
        p_res = requests.post(
            f"https://graph.facebook.com/v21.0/{ig_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=30,
        ).json()
        if p_res.get("id"):
            return f"Success ({p_res['id']})"
        return f"IG Publish Err: {str(p_res)[:60]}"
    except Exception as e:
        return f"IG Err: {str(e)[:50]}"

def send_telegram(msg):
    token = os.getenv("TELEGRAM_API_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": msg[:4000], "disable_web_page_preview": False},
            timeout=20,
        )
    except Exception:
        pass

def select_and_build_images(article_data, title_bn):
    keyword = article_data.get("image_keyword", "technology innovation")
    ai_prompt = article_data.get("ai_image_prompt", f"editorial photo about {keyword}")

    raw_bytes = None
    img_credit = ""

    # Step 1: Pixabay Grid Method + Vision AI Pick
    candidates = fetch_pixabay_candidates(keyword, count=6)
    if candidates:
        grid_bytes = build_image_grid(candidates)
        best_idx, _, suggested_prompt = vision_pick_from_grid(grid_bytes, title_bn, len(candidates))
        if 1 <= best_idx <= len(candidates):
            raw_bytes = candidates[best_idx - 1]["bytes"]
            img_credit = candidates[best_idx - 1]["credit"]
        elif suggested_prompt:
            ai_prompt = suggested_prompt

    # Step 2: Cloudflare AI Fallback + Vision Retry
    if not raw_bytes:
        for attempt in range(2):
            cf_bytes = generate_cloudflare_image(ai_prompt)
            if cf_bytes:
                passed, _, improved_prompt = vision_check_bytes(cf_bytes, title_bn)
                if passed or attempt == 1:
                    raw_bytes = cf_bytes
                    img_credit = "Image: AI Generated (The Daily Insight)"
                    break
                if improved_prompt:
                    ai_prompt = improved_prompt

    if not raw_bytes and candidates:
        raw_bytes = candidates[0]["bytes"]
        img_credit = candidates[0]["credit"]

    if not raw_bytes:
        return None, None, ""

    blog_img_bytes = style_blog_image_16_9(raw_bytes)
    social_card_bytes = create_social_news_card(raw_bytes, title_bn)

    blog_img_url = upload_to_imgbb(blog_img_bytes, name="blog")
    social_card_url = upload_to_imgbb(social_card_bytes, name="social") or blog_img_url

    return blog_img_url, social_card_url, img_credit

def main():
    current_ist = get_ist_now()
    log_trace("System-Time", "India (IST)", "🕒 OK", current_ist)

    history = load_history()
    custom_topic = os.getenv("CUSTOM_TOPIC", "").strip()
    custom_title = os.getenv("CUSTOM_TITLE", "").strip()
    custom_inst = os.getenv("CUSTOM_INSTRUCTIONS", "").strip()

    if custom_topic:
        source_title = custom_topic
        source_link = ""
        source_name = "The Daily Insight Research"
        source_content = gemini_live_search(custom_topic, current_ist)
    else:
        news = fetch_latest_news(history)
        if not news:
            send_telegram("⚠️ আজকের জন্য কোনো নতুন বা উপযুক্ত খবর পাওয়া যায়নি।")
            return
        source_title = news["title"]
        source_link = news["link"]
        source_name = news["source_name"]
        source_content = f"Headline: {source_title}\n\nArticle:\n{news['content']}\n\nRelated:\n{news['extra_web']}"

    writer_sys = f"""তুমি 'The Daily Insight'-এর একজন অভিজ্ঞ বাংলা বিজ্ঞান ও প্রযুক্তি সাংবাদিক। আজকের তারিখ: {current_ist}।
কঠোর নিয়মাবলী:
১. সত্যতা (Anchor Rule): তোমাকে দেওয়া ইংরেজি সোর্স থেকেই ১০০% সত্য তথ্য নিয়ে লিখবে। সোর্সে না থাকলে নিজে থেকে কোনো বানানো ঘটনা, শহর বা সংখ্যা (যেমন কলকাতা) যোগ করবে না।
২. মানুষের মতো বড় ও গভীর লেখা: আর্টিকেলটি বড়, বিস্তারিত (কমপক্ষে ৬০০-৮০০ শব্দ) এবং একদম মানুষের লেখা প্রাণবন্ত বাংলা সাংবাদিকতার স্টাইলে হবে। নির্দিষ্ট কোনো একঘেয়ে ছকে আটকে থাকবে না—খবরের ধরন বুঝে নিজেই সেরা কাঠামো (প্যারাগ্রাফ, সাব-হেডিং, বুলেট পয়েন্ট, কোটেশন) সাজাবে।
৩. ফরম্যাট: টেকনিক্যাল ও বিজ্ঞানের শব্দের ক্ষেত্রে 'বাংলা (English)' ফরম্যাট ব্যবহার করবে (যেমন: কোয়ান্টাম মেকানিক্স (Quantum Mechanics))।
৪. ১০০% বাংলা অনুবাদ: কোনো কোটেশন (Quote) যেন ইংরেজিতে না থাকে—সব কোটেশন প্রাঞ্জল বাংলায় অনুবাদ করবে।
৫. শিরোনাম (Title): শিরোনামটি হবে কৌতূহল জাগানো, আকর্ষণীয় ও বাস্তবসম্মত। শিরোনামে কখনোই অন্য পত্রিকা বা লেখকের নাম দেবে না।
৬. HTML ডিজাইন: সাব-হেডিংয়ে `<h2 style="color:#0f4c81;margin-top:24px;">`, গুরুত্বপূর্ণ তথ্যের বক্সে হালকা নীল ব্যাকগ্রাউন্ড এবং কোটেশনে `<blockquote>` ব্যবহার করতে পারো।

শুধুমাত্র বৈধ JSON আউটপুট দাও:
{{
  "title": "আকর্ষণীয় বাংলা শিরোনাম",
  "html_content": "বিস্তারিত বাংলা আর্টিকেলের HTML (শিরোনাম ও ছবি ছাড়া)",
  "fb_caption": "ফেসবুক ও ইনস্টাগ্রামের জন্য ৩-৪ লাইনের আকর্ষণীয় বাংলা ক্যাপশন ও ৪-৫টি হ্যাশট্যাগ",
  "image_keyword": "2-3 visual English words for stock photo search (avoid brand/model names)",
  "ai_image_prompt": "Detailed realistic editorial photo description in English without any text",
  "tags": ["Tag1", "Tag2", "Tag3", "Tag4"]
}}"""

    writer_user = f"Source Title: {source_title}\n\nSource Details:\n{source_content[:5500]}"
    if custom_title:
        writer_user += f"\n\nPreferred Title: {custom_title}"
    if custom_inst:
        writer_user += f"\n\nSpecial Instructions: {custom_inst}"

    out, writer_prov = run_chain("Writer", WRITER_CHAIN, writer_sys, writer_user, temperature=0.55, require_json=True, min_html_len=900)
    if not out:
        send_telegram(f"❌ আর্টিকেল তৈরি ব্যর্থ হয়েছে।\n\n{get_trace_summary()}")
        return

    article = extract_json(out)
    title_bn = clean_bengali_title(article.get("title", ""))
    html_body = article.get("html_content", "")

    # Topic Match Guardrail (Prevent Hallucination)
    match_sys = 'Check if the Bengali headline and summary genuinely cover the same news topic as the English source headline. Allow creative/curious Bengali headlines, but REJECT if it is a completely different invented topic. Reply ONLY JSON: {"match": true/false, "reason": "short reason"}'
    match_user = f"English Source: {source_title}\nBengali Title: {title_bn}\nBengali Start: {html_body[:400]}"
    m_out, _ = run_chain("Source-Match", CHECKER_CHAIN, match_sys, match_user, temperature=0.1, require_json=True)
    if m_out:
        m_res = extract_json(m_out)
        if m_res and not m_res.get("match", True):
            log_trace("Guardrail", "Source-Match", "🛑 BLOCKED", m_res.get("reason", "Topic mismatch"))
            send_telegram(f"🛑 ভুল/বানানো খবর আটকানো হয়েছে!\nসোর্স: {source_title}\nবাংলা: {title_bn}\nকারণ: {m_res.get('reason')}")
            return

    # Images (Grid + Cloudflare + Vision Retry + ImgBB)
    blog_img_url, social_card_url, img_credit = select_and_build_images(article, title_bn)

    # Assemble Final Blogger HTML (Image Credit at BOTTOM so homepage snippet is clean!)
    img_html = f'<div style="text-align:center;margin-bottom:20px;"><img src="{blog_img_url}" alt="{title_bn}" style="width:100%;max-width:800px;border-radius:12px;box-shadow:0 4px 16px rgba(0,0,0,0.12);"/></div>' if blog_img_url else ""
    related_html = build_related_posts_html(history)
    source_html = f'<p style="font-size:13px;color:#64748b;margin-top:20px;">তথ্যসূত্র: <a href="{source_link}" target="_blank" rel="nofollow noopener" style="color:#0f4c81;">{source_name}</a>' + (f" | {img_credit}" if img_credit else "") + "</p>" if source_link else (f'<p style="font-size:13px;color:#64748b;margin-top:20px;">{img_credit}</p>' if img_credit else "")

    final_html = f"{img_html}\n{html_body}\n{related_html}\n{source_html}"

    # Publish Blogger
    try:
        blog_url = publish_to_blogger(title_bn, final_html, article.get("tags", ["TechNews"]))
        log_trace("Blogger", "Publish", "✅ LIVE")
    except Exception as e:
        log_trace("Blogger", "Publish", "❌ FAIL", str(e)[:60])
        send_telegram(f"❌ Blogger পাবলিশ ব্যর্থ:\n{e}\n\n{get_trace_summary()}")
        return

    # Save History
    history.append({"url": source_link, "title": title_bn, "blog_url": blog_url, "date": current_ist})
    save_history(history)

    # Publish Facebook (Feed + Comment + Story) & Instagram
    fb_caption = article.get("fb_caption", title_bn)
    fb_status = post_to_facebook_and_story(social_card_url, fb_caption, blog_url)
    ig_status = post_to_instagram(social_card_url, fb_caption)

    report = (
        f"🚀 LIVE Auto-Media-Empire\n\n"
        f"🕒 সময়: {current_ist}\n"
        f"📰 শিরোনাম: {title_bn}\n"
        f"✍️ রাইটার: {writer_prov}\n"
        f"🌐 Blogger: {blog_url}\n"
        f"📘 Facebook: {fb_status}\n"
        f"📸 Instagram: {ig_status}\n\n"
        f"📊 AI Execution Trace:\n{get_trace_summary()}"
    )
    send_telegram(report)

if __name__ == "__main__":
    main()
    
