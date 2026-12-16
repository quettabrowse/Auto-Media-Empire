import os
import re
import json
import time
from datetime import datetime, timezone, timedelta
import requests
from ai_engine import (
    run_chain,
    extract_json,
    get_trace_summary,
    log_trace,
    gemini_live_search,
    vision_pick_from_grid,
    vision_check_bytes,
)
from media_engine import (
    fetch_latest_news,
    fetch_google_news_rss,
    fetch_pixabay_candidates,
    build_image_grid,
    generate_cloudflare_image,
    style_blog_image_16_9,
    create_social_news_card,
    upload_to_imgbb,
)

HISTORY_FILE = "posted_history.json"
SENSITIVE_WORDS = []

# শক্তিশালী ও সচল রাইটার চেইন (কখনোই বন্ধ হবে না)
WRITER_CHAIN = [
    {"name": "gemini"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": True},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-4-26b-a4b-it:free"},
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "cloudflare"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"},
]

# ফাস্ট ট্রান্সলেটর ও ফ্যাক্ট-চেকার চেইন
TRANSLATOR_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"},
]

FACT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"},
]

SOLVER_JUDGE_CHAIN = [
    {"name": "gemini"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cohere"},
]

BENGALI_CHECK_CHAIN = [
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "cohere"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
]


def get_india_datetime():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).strftime("%d %B %Y, %I:%M %p IST")


def clean_bengali_title(title):
    if not title:
        return ""
    title = re.sub(
        r"\s*[-–—|]\s*[^-–—|]*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired|ScienceDaily|MIT|Reuters|AP)[^-–—|]*$",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(
        r"\s*\([^)]*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired)[^)]*\)\s*$",
        "",
        title,
        flags=re.I,
    )
    return title.strip()


def build_writer_sys(current_ist):
    return f"""তুমি একজন অভিজ্ঞ ও দায়িত্বশীল বাংলা টেকনোলজি, AI ও বিজ্ঞান সাংবাদিক।
বর্তমান তারিখ ও সময় (ভারতীয় সময়): {current_ist}

তোমার লেখার কড়া নিয়ম:
১. বর্তমান তারিখ ও নির্ভুলতা (Anchor Rule): আজ {current_ist}। শুধুমাত্র দেওয়া Verified Facts থেকেই ১০০% সত্য তথ্য নিয়ে লিখবে। কখনোই পুরোনো সালের ঘটনাকে "নতুন" বলবে না এবং সোর্সে না থাকলে নিজে থেকে কলকাতা বা কোনো কাল্পনিক শহর/ঘটনা বানাবে না।
২. শিরোনাম ও নিরপেক্ষ ভাষা:
   - শিরোনাম হবে কৌতূহল জাগানো, আকর্ষণীয় ও বাস্তবসম্মত—কখনোই শিরোনামে খবরের আসল অর্থ উল্টে দেবে না বা অন্য পত্রিকা/লেখকের নাম জুড়ে দেবে না।
   - শিরোনামে যে কোম্পানি বা ব্যক্তির নাম থাকবে, লেখার ভেতরেও তাদের নিয়ে বিস্তারিত তথ্য থাকতে হবে।
   - ব্যক্তিগত জীবন, মামলা, দুর্ঘটনা বা সংবেদনশীল খবরে কোনো নাটকীয় ভাষা ব্যবহার করবে না—একদম নিরপেক্ষ ও ভদ্র সাংবাদিকসুলভ ভাষায় লিখবে।
৩. বৈচিত্র্যময় ও মানুষের মতো স্টাইল:
   - প্রতিটি আর্টিকেল যেন একই বাঁধাধরা ছকে না হয়—খবরের ধরন বুঝে নিজেই সেরা কাঠামো (প্যারাগ্রাফ, সাব-হেডিং, বুলেট পয়েন্ট বা গভীর বিশ্লেষণ) সাজাও।
   - কোনো "খবরের সারসংক্ষেপ" বা "এক নজরে" দিয়ে লেখা শুরু করবে না। সরাসরি ২-৩ লাইনের সহজ ও আকর্ষণীয় সূচনা দিয়ে শুরু করো। কোনো প্যারাগ্রাফ ৪-৫ লাইনের বেশি লম্বা হবে না।
৪. অতি সহজ বাংলা ও ১০০% নির্ভুল বানান:
   - একদম সহজ, প্রতিদিনের কথ্য ও সাবলীল বাংলা শব্দ ব্যবহার করো—যাতে ক্লাস ৮-এর ছাত্র থেকে বড়রা সবাই এক নিঃশ্বাসে বুঝতে পারে।
   - বাংলা বানান ও যুক্তাক্ষর ১০০% নির্ভুল হতে হবে।
   - রোবোটিক শব্দ ("বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে") একদম বাদ দাও।
   - গুরুত্বপূর্ণ ইংরেজি নাম বা টেকনোলজি শব্দের ক্ষেত্রে 'বাংলা (English)' ফরম্যাট রাখবে। সাধারণ শব্দে (ফ্রি, অ্যাপ, ফোন) ব্র্যাকেট দেবে না।
   - কোনো কোটেশন (Quote) যেন ইংরেজিতে না থাকে—সব কোটেশন প্রাঞ্জল বাংলায় অনুবাদ করবে।
   - গুরুত্বপূর্ণ তথ্য বা সংখ্যাকে হালকা করে <strong>...</strong> দিয়ে বোল্ড করতে পারো।
৫. লেখার দৈর্ঘ্য ও ভিজ্যুয়াল বক্স:
   - আর্টিকেলটি অবশ্যই বড় ও বিস্তারিত (৬৫০ থেকে ৮৫০ শব্দ বা তার বেশি) হবে।
   - খবরে কোনো পরিসংখ্যান, তুলনা বা মূল পয়েন্ট থাকলে (জোর করে নয়) লেখার মাঝখানে সুন্দর একটি HTML ফ্যাক্ট-বক্স যোগ করো:
     <div style='background:#f0f7ff; border-left:4px solid #0f4c81; padding:14px 16px; border-radius:6px; margin:20px 0;'>...</div>
৬. HTML ডিজাইন (গুরুত্বপূর্ণ: HTML-এর ভেতরে সবসময় সিঙ্গেল কোটেশন ' ব্যবহার করবে, কখনোই ডবল কোটেশন " নয়!):
   - ২-৪টি সাব-হেডিং: <h2 style='color:#0f4c81; border-bottom:2px solid #e6eef5; padding-bottom:5px; margin-top:24px; font-size:21px;'>...</h2>
   - গুরুত্বপূর্ণ উক্তি (অবশ্যই বাংলায়): <blockquote style='border-left:4px solid #0f4c81; padding:10px 15px; background:#f8fafc; color:#1e293b; margin:18px 0; font-style:italic;'>...</blockquote>
   - একদম শেষে প্রশ্ন বক্স:
     <div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:22px; color:#1e293b;'><strong>আপনার কী মনে হয়?</strong> এখানে সহজ একটি প্রশ্ন লেখো এবং কমেন্টে মতামত জানাতে বলো।</div>
   - কখনোই <h1> ট্যাগ বা আর্টিকেলের ভেতরে ইমোজি দেবে না।
৭. অবশ্যই নিচের হুবহু বৈধ JSON ফরম্যাটে উত্তর দাও:
{{
  "title": "স্পষ্ট, কৌতূহল জাগানো ও নির্ভুল খাঁটি বাংলা শিরোনাম",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (সব HTML অ্যাট্রিবিউটে সিঙ্গেল কোটেশন ' ব্যবহার করে)",
  "fb_caption": "ফেসবুক ও ইনস্টাগ্রামের জন্য ৩-৪ লাইনের সহজ ও নির্ভুল বাংলা ক্যাপশন (১-২টি ইমোজি এবং শেষে ৩-৫টি কাজের হ্যাশট্যাগ যেমন #TechNewsBangla #AINews #ScienceBangla #TheDailyInsight)",
  "image_keyword": "2 to 3 visual English words for stock photo search (avoid brand or model names)",
  "ai_image_prompt": "Detailed realistic tech/scene photo description in English without any text or nameplates",
  "tags": ["Tag1", "Tag2", "Tag3"]
}}"""


def human_polish_editor(article):
    polish_sys = """তুমি একজন অভিজ্ঞ বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি একবার পড়ে দেখো এবং শুধু ভাষাটাকে আরও সহজ, সাবলীল ও মানুষের মতো স্বাভাবিক করো।
কড়া সতর্কতা:
- কোনো আসল তথ্য, সংখ্যা, তারিখ, নাম বা HTML ডিজাইন একদম কাটবে না বা বদলাবে না।
- কোনো কোটেশন ইংরেজিতে থাকলে তা অবশ্যই বাংলায় অনুবাদ করে দাও।
- শুধু কোথাও ইংরেজি থেকে অনুবাদ করা খটমট বাক্য বা কঠিন বাংলা শব্দ বা বানান ভুল থাকলে সেটাকে সহজ ও নির্ভুল করে দাও।
- HTML অ্যাট্রিবিউটে সবসময় সিঙ্গেল কোটেশন ' রাখবে।
অবশ্যই আগের মতোই হুবহু বৈধ JSON ফরম্যাটে উত্তর দাও।"""
    raw, _ = run_chain(
        "Human-Polish",
        [
            {"name": "gemini"},
            {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": True},
        ],
        polish_sys,
        json.dumps(article, ensure_ascii=False),
        temperature=0.35,
        require_json=True,
        min_html_len=1000,
    )
    polished = extract_json(raw)
    if polished and "title" in polished and "html_content" in polished:
        return polished
    return article


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[-250:], f, indent=2, ensure_ascii=False)


def build_related_posts_html(history):
    items = [h for h in reversed(history) if h.get("blog_url") and h.get("bn_title")][:2]
    if not items:
        return ""
    lis = "".join(
        f'<li style="margin-bottom:6px;"><a href="{h["blog_url"]}" style="color:#0f4c81; text-decoration:none; font-weight:600;">{h["bn_title"]}</a></li>'
        for h in items
    )
    return (
        f'<div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:20px;">'
        f'<strong style="color:#0f4c81; font-size:15px;">আরও পড়ুন:</strong>'
        f'<ul style="margin:8px 0 0 18px; padding:0;">{lis}</ul>'
        f'</div>\n'
    )


def publish_to_blogger(title, html_content, tags, is_draft=False):
    token_res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.getenv("BLOGGER_CLIENT_ID"),
            "client_secret": os.getenv("BLOGGER_CLIENT_SECRET"),
            "refresh_token": os.getenv("BLOGGER_REFRESH_TOKEN"),
            "grant_type": "refresh_token",
        },
        timeout=20,
    ).json()
    access_token = token_res.get("access_token")
    if not access_token:
        raise Exception(f"Token Refresh Failed: {token_res}")

    blog_id = os.getenv("BLOGGER_BLOG_ID")
    url = f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/?isDraft={'true' if is_draft else 'false'}"
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    payload = {"kind": "blogger#post", "title": title, "content": html_content, "labels": tags[:4]}
    r = requests.post(url, headers=headers, json=payload, timeout=30)
    if r.status_code in (200, 201):
        return r.json().get("url", "Draft Saved (Blogger Dashboard)")
    raise Exception(f"Blogger HTTP {r.status_code}: {r.text[:120]}")


def publish_to_facebook(image_url, caption, blog_link):
    page_id = os.getenv("FB_PAGE_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not page_id or not token or not image_url:
        return "Skipped (No FB Keys/Image)"

    # 1. Facebook Feed Photo Post
    r = requests.post(
        f"https://graph.facebook.com/v21.0/{page_id}/photos",
        data={"url": image_url, "message": caption, "access_token": token},
        timeout=35,
    ).json()
    post_id = r.get("post_id") or r.get("id")
    if not post_id:
        raise Exception(f"FB Photo Error: {r}")

    # 2. First Comment with Blog Link
    comment_note = "Comment OK"
    if blog_link and blog_link.startswith("http"):
        time.sleep(5)
        c_res = requests.post(
            f"https://graph.facebook.com/v21.0/{post_id}/comments",
            data={"message": f"বিস্তারিত খবরটি পড়ুন এখানে 👇\n{blog_link}", "access_token": token},
            timeout=25,
        ).json()
        if "id" not in c_res:
            comment_note = "Comment Warn"

    # 3. Facebook Auto-Story (Dedicated unpublished photo upload -> photo_stories)
    story_note = "Story OK"
    try:
        up = requests.post(
            f"https://graph.facebook.com/v21.0/{page_id}/photos",
            data={"url": image_url, "published": "false", "access_token": token},
            timeout=30,
        ).json()
        story_photo_id = up.get("id")
        if story_photo_id:
            sr = requests.post(
                f"https://graph.facebook.com/v21.0/{page_id}/photo_stories",
                data={"photo_id": story_photo_id, "access_token": token},
                timeout=25,
            ).json()
            if not sr.get("success") and not sr.get("post_id"):
                story_note = "Story Skip"
        else:
            story_note = "Story Upload Fail"
    except Exception:
        story_note = "Story Err"

    return f"Success ({post_id} | {comment_note} | {story_note})"


def publish_to_instagram(card_url, caption):
    ig_id = os.getenv("IG_USER_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not ig_id or not token or not card_url:
        return "Skipped (No IG Config)"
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


def send_telegram(message):
    token = os.getenv("TELEGRAM_API_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": message[:4000], "parse_mode": "HTML"},
            timeout=15,
        )
    except Exception as e:
        print(f"[Telegram Error]: {e}")


def run_checkers(source_facts, article, current_ist):
    trans_sys = "Translate the Bengali news article accurately into plain English, keeping all numbers, dates, names, and claims intact."
    translated_en, _ = run_chain("Translator", TRANSLATOR_CHAIN, trans_sys, article["html_content"][:12000], temperature=0.1)

    fact_sys = (
        f"Today's exact date in India is {current_ist}. "
        "Compare the Translated Article body against the Original Source Facts. "
        "IGNORE creative title phrasing and minor spelling differences. "
        "FAIL if the article is about a completely different invented topic, major fabricated event, wrong number, or outdated year presented as current. "
        'Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    )
    fact_raw, _ = run_chain(
        "Fact-Checker",
        FACT_CHECK_CHAIN,
        fact_sys,
        f"Source Facts:\n{source_facts[:8000]}\n\nTranslated Article:\n{(translated_en or article['html_content'])[:8000]}",
        temperature=0.1,
    )
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    bn_sys = """তুমি একজন কঠোর বাঙালি চিফ এডিটর। বাংলা শিরোনাম ও লেখাটি যাচাই করো:
১. কোনো বাংলা বানান ভুল, ভাঙা শব্দ বা জটিল/অচেনা বাংলা শব্দ আছে কি না।
২. শিরোনামের অর্থ খবরের মূল তথ্যের সাথে পুরোপুরি মিলছে কি না এবং শিরোনামে অন্য পত্রিকার নাম নেই তো।
৩. ভাষা সহজ, স্বাভাবিক ও নিরপেক্ষ কি না এবং কোনো কোটেশন ইংরেজিতে পড়ে নেই তো।
অবশ্যই নিচের JSON-এ উত্তর দাও:
{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে বাংলায় নির্দিষ্ট বানান ভুল বা সমস্যার কারণ লেখো"}"""
    bn_raw, _ = run_chain(
        "Bengali+Title-Checker",
        BENGALI_CHECK_CHAIN,
        bn_sys,
        f"শিরোনাম: {article['title']}\n\nলেখা:\n{article['html_content'][:12000]}",
        temperature=0.1,
    )
    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}

    fact_issues, style_issues = [], []
    if fact_json.get("status", "").upper() != "PASS":
        fact_issues.append(f"ফ্যাক্ট ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        style_issues.append(f"বাংলা/টাইটেল মান: {bn_json.get('reason')}")
    return fact_issues, style_issues


def judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic="", is_custom=False):
    live_proof = gemini_live_search(raw_topic or article["title"], current_ist)
    judge_sys = (
        f"Today's exact date in India is {current_ist}. You are the Chief Editor & Final Arbiter.\n"
        "Use the Live Web Verification results to check if the Fact-Checker's objection is false or overly strict.\n"
        "- Reply OVERRIDE if the article is actually true according to Live Web Verification or Source Facts.\n"
        "- Reply FIX only if the article contains a genuinely harmful, major factual blunder or completely wrong topic.\n"
        'Reply ONLY in JSON: {"decision": "OVERRIDE" or "FIX", "reason": "short reason"}'
    )
    user_p = (
        f"Mode: {'Custom' if is_custom else 'Auto'}\n"
        f"Objection: {'; '.join(fact_issues)}\n\n"
        f"Live Web Verification:\n{live_proof[:3000]}\n\n"
        f"Title: {article['title']}\nExcerpt: {article['html_content'][:3500]}\n\n"
        f"Source Facts:\n{source_facts[:3500]}"
    )
    raw, _ = run_chain("Solver-Judge", SOLVER_JUDGE_CHAIN, judge_sys, user_p, temperature=0.1)
    res = extract_json(raw)
    if res and res.get("decision", "").upper() == "OVERRIDE":
        log_trace("Solver-Judge", "Verified Live", "✅ OVERRIDE", res.get("reason", "")[:45])
        return True
    log_trace("Solver-Judge", "Needs Fix", "🔄 Rewrite", (res or {}).get("reason", "")[:45])
    return False


def find_best_images(article, fallback_title):
    kw1 = article.get("image_keyword", "technology")
    ai_prompt = article.get("ai_image_prompt", fallback_title)
    raw_bytes = None
    chosen_credit = ""

    # Step 1: Pixabay Grid Method + Vision AI Pick
    candidates = fetch_pixabay_candidates(kw1, count=6)
    if candidates:
        grid_bytes = build_image_grid(candidates)
        best_idx, _, suggested_prompt = vision_pick_from_grid(grid_bytes, article["title"], len(candidates))
        if 1 <= best_idx <= len(candidates):
            raw_bytes = candidates[best_idx - 1]["bytes"]
            chosen_credit = candidates[best_idx - 1]["credit"]
        elif suggested_prompt:
            ai_prompt = suggested_prompt

    # Step 2: Cloudflare AI Fallback + Vision Retry
    if not raw_bytes:
        for attempt in range(2):
            cf_bytes = generate_cloudflare_image(ai_prompt)
            if cf_bytes:
                passed, _, improved_prompt = vision_check_bytes(cf_bytes, article["title"])
                if passed or attempt == 1:
                    raw_bytes = cf_bytes
                    chosen_credit = "Image: AI Generated (The Daily Insight)"
                    break
                if improved_prompt:
                    ai_prompt = improved_prompt

    if not raw_bytes and candidates:
        raw_bytes = candidates[0]["bytes"]
        chosen_credit = candidates[0]["credit"]

    if not raw_bytes:
        return None, None, ""

    blog_img_bytes = style_blog_image_16_9(raw_bytes)
    social_card_bytes = create_social_news_card(raw_bytes, article["title"])

    blog_img_url = upload_to_imgbb(blog_img_bytes, name="blog")
    social_card_url = upload_to_imgbb(social_card_bytes, name="social") or blog_img_url
    return blog_img_url, social_card_url, chosen_credit


def main():
    current_ist = get_india_datetime()
    log_trace("System-Time", "India (IST)", "🕒 OK", current_ist)

    history = load_history()
    custom_topic = os.getenv("CUSTOM_TOPIC", "").strip()
    custom_title = os.getenv("CUSTOM_TITLE", "").strip()
    custom_instructions = os.getenv("CUSTOM_INSTRUCTIONS", "").strip()

    live_search_notes = ""
    if custom_topic:
        live_search_notes = gemini_live_search(custom_topic, current_ist)
        news = {
            "title": custom_topic,
            "link": "",
            "source_name": "The Daily Insight Research",
            "content": live_search_notes,
            "extra_web": fetch_google_news_rss(custom_topic),
        }
    else:
        news = fetch_latest_news(history)
        if not news:
            send_telegram("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি।")
            return

    res_sys = (
        f"Today's exact date in India is {current_ist}. "
        "Extract ONLY verified facts, exact dates, numbers, company/person names, and quotes in clear English bullet points."
    )
    res_user = (
        f"Headline/Topic: {news['title']}\n\n"
        f"Live Google Search:\n{live_search_notes}\n\n"
        f"Main Content:\n{news['content']}\n\n"
        f"Google News RSS:\n{news.get('extra_web', '')}"
    )

    notes_a, _ = run_chain(
        "Research-A",
        [
            {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
            {"name": "cloudflare"},
            {"name": "cohere"},
        ],
        res_sys,
        res_user,
        temperature=0.2,
    )

    source_facts = f"Original Headline: {news['title']}\n\nLive Google Search:\n{live_search_notes}\n\nResearch A:\n{notes_a or ''}\n\nGoogle News RSS:\n{news.get('extra_web', '')}"
    if len(source_facts.strip()) < 150:
        source_facts = f"Original Headline: {news['title']}\n\n{news['content'][:4500]}"

    writer_sys = build_writer_sys(current_ist)
    editor_notes = ""
    if custom_title:
        editor_notes += f"\nসম্পাদকের দেওয়া নির্দিষ্ট শিরোনাম: {custom_title}"
    if custom_instructions:
        editor_notes += f"\nসম্পাদকের বিশেষ নির্দেশনা: {custom_instructions}"

    writer_raw, writer_prov = run_chain(
        "Writer-Draft1",
        WRITER_CHAIN,
        writer_sys,
        f"Verified Facts:\n{source_facts}\n{editor_notes}",
        temperature=0.75,
        require_json=True,
        min_html_len=1200,
    )
    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram(f"❌ <b>Writer Failed!</b>\nবৈধ JSON পাওয়া যায়নি।\n\n<pre>{get_trace_summary()}</pre>")
        return

    article["title"] = clean_bengali_title(article["title"])

    # মানুষের মতো সাবলীল ভাষা করার ফাইনাল পলিশ
    article = human_polish_editor(article)
    article["title"] = clean_bengali_title(article["title"])

    fact_issues, style_issues = run_checkers(source_facts, article, current_ist)
    if fact_issues and judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic=news["title"], is_custom=bool(custom_topic)):
        fact_issues = []

    all_issues = fact_issues + style_issues
    if all_issues:
        log_trace("Auto-Rewrite", "Triggered", "🔄 Fixing", "; ".join(all_issues)[:60])
        rewrite_prompt = (
            f"বর্তমান তারিখ (IST): {current_ist}\n"
            f"আগের লেখা:\n{json.dumps(article, ensure_ascii=False)}\n\n"
            f"ভুলগুলো:\n- " + "\n- ".join(all_issues) + "\n\n"
            f"মূল তথ্য:\n{source_facts[:4000]}\n{editor_notes}\n\n"
            "ভুলগুলো ঠিক করে আরও সহজ, নির্ভুল বানান, মানুষের মতো স্বাভাবিক ও বিস্তারিত করে একই JSON ফরম্যাটে আবার দাও।"
        )
        fixed_raw, writer_prov = run_chain(
            "Writer-Rewrite",
            WRITER_CHAIN,
            writer_sys,
            rewrite_prompt,
            temperature=0.65,
            require_json=True,
            min_html_len=1200,
        )
        fixed_article = extract_json(fixed_raw)
        if fixed_article and "title" in fixed_article and "html_content" in fixed_article:
            article = fixed_article
            article["title"] = clean_bengali_title(article["title"])
            fact_issues, style_issues = run_checkers(source_facts, article, current_ist)
            if fact_issues and judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic=news["title"], is_custom=bool(custom_topic)):
                fact_issues = []

    draft_reasons = list(fact_issues)
    if SENSITIVE_WORDS and any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/স্বাস্থ্য বিষয়ক খবর")

    blog_img_url, social_card_url, chosen_credit = find_best_images(article, news["title"])

    source_name = news.get("source_name", "আন্তর্জাতিক সংবাদমাধ্যম")
    source_link = news.get("link", "")
    if source_link and source_link.startswith("http"):
        source_html = f'<a href="{source_link}" target="_blank" rel="nofollow noopener noreferrer" style="color:#0f4c81; text-decoration:underline;">{source_name}</a>'
    else:
        source_html = source_name

    credit_suffix = f" | {chosen_credit}" if chosen_credit else ""
    related_html = build_related_posts_html(history)

    arial_css = (
        "<style>"
        ".tdi-post, .tdi-post * { font-family: Arial, Helvetica, sans-serif !important; }"
        "</style>\n"
    )

    img_block = (
        f'<div style="text-align:center; margin-bottom:22px;">'
        f'<img src="{blog_img_url}" alt="{article["title"]}" '
        f'style="max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);" />'
        f"</div>\n"
    ) if blog_img_url else ""

    final_html = (
        f"{arial_css}"
        f'<div class="tdi-post" style="font-family: Arial, Helvetica, sans-serif !important;">\n'
        f"{img_block}"
        f'<div style="font-size:16px; line-height:1.75; color:#1f2937;">\n'
        f'{article["html_content"]}\n'
        f"{related_html}"
        f'<p style="margin-top:24px; padding-top:12px; border-top:1px solid #e5e7eb; font-size:14px; color:#4b5563;">'
        f"<strong>তথ্যসূত্র:</strong> {source_html}{credit_suffix}</p>\n"
        f"</div>\n"
        f"</div>"
    )

    is_draft = len(draft_reasons) > 0

    try:
        blog_url = publish_to_blogger(article["title"], final_html, article.get("tags", ["Tech"]), is_draft=is_draft)
        log_trace("Blogger", "Publish", "📝 DRAFT" if is_draft else "✅ LIVE")
        if news.get("link"):
            history.append({
                "url": news["link"],
                "title": news["title"],
                "bn_title": article["title"],
                "blog_url": blog_url if not is_draft else "",
                "source": source_name,
            })
            save_history(history)
    except Exception as e:
        log_trace("Blogger", "Publish", "❌ FAIL", str(e)[:40])
        send_telegram(f"❌ <b>Blogger Publish Failed!</b>\nError: {e}\n\n<pre>{get_trace_summary()}</pre>")
        return

    fb_status = "Skipped (Post is Draft)"
    ig_status = "Skipped (Post is Draft)"
    caption = article.get("fb_caption", article["title"])

    if not is_draft:
        try:
            fb_status = publish_to_facebook(social_card_url, caption, blog_url)
            log_trace("Facebook", "Post+Comment+Story", "✅ OK")
        except Exception as e:
            fb_status = f"Failed ({e})"
            log_trace("Facebook", "Post+Comment+Story", "❌ FAIL", str(e)[:40])

        try:
            ig_status = publish_to_instagram(social_card_url, caption)
            log_trace("Instagram", "Post", "✅ OK" if ig_status.startswith("Success") else "⚠️ WARN")
        except Exception as e:
            ig_status = f"Failed ({e})"
            log_trace("Instagram", "Post", "❌ FAIL", str(e)[:40])
    else:
        log_trace("Social", "Post", "⏭️ Skipped", "Draft")

    status_badge = "📝 DRAFT" if is_draft else "🚀 LIVE"
    mode_tag = "🎯 Custom" if custom_topic else "🤖 Auto"
    reason_block = f"\n⚠️ <b>Draft কারণ:</b> {', '.join(draft_reasons)}" if is_draft else ""

    report = (
        f"{status_badge} <b>Auto-Media-Empire ({mode_tag})</b>\n\n"
        f"🕒 <b>সময়:</b> {current_ist}\n"
        f"📰 <b>শিরোনাম:</b> {article['title']}\n"
        f"✍️ <b>রাইটার:</b> {writer_prov}\n"
        f"🌐 <b>Blogger:</b> {blog_url}\n"
        f"📘 <b>Facebook:</b> {fb_status}\n"
        f"📸 <b>Instagram:</b> {ig_status}"
        f"{reason_block}\n\n"
        f"📊 <b>AI Execution Trace:</b>\n<pre>{get_trace_summary()}</pre>"
    )
    send_telegram(report)
    print("কাজ সফলভাবে শেষ হয়েছে!")


if __name__ == "__main__":
    main()
