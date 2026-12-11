import os
import json
import time
from datetime import datetime, timezone, timedelta
import requests
from ai_engine import run_chain, vision_check, extract_json, get_trace_summary, log_trace, gemini_live_search
from media_engine import (
    fetch_latest_news,
    fetch_custom_topic_data,
    get_stock_image_candidates,
    save_and_push_image_to_github,
    generate_cloudflare_image,
    get_pollinations_url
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
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"}
]

# ফাস্ট ট্রান্সলেটর ও ফ্যাক্ট-চেকার চেইন
TRANSLATOR_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"}
]

FACT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"}
]

SOLVER_JUDGE_CHAIN = [
    {"name": "gemini"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cohere"}
]

BENGALI_CHECK_CHAIN = [
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "cohere"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"}
]

def get_india_datetime():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).strftime("%d %B %Y, %I:%M %p IST")

def build_writer_sys(current_ist):
    return f"""তুমি কলকাতার একজন অভিজ্ঞ ও দায়িত্বশীল বাংলা টেকনোলজি, AI ও বিজ্ঞান সাংবাদিক।
বর্তমান তারিখ ও সময় (ভারতীয় সময়): {current_ist}

তোমার লেখার কড়া নিয়ম:
১. বর্তমান তারিখ ও নির্ভুলতা: আজ {current_ist}। কখনোই পুরোনো সালের ঘটনাকে "নতুন" বলবে না এবং কাল্পনিক কোনো শহরের নাম বানাবে না।
২. শিরোনাম ও নিরপেক্ষ ভাষা:
   - শিরোনাম হবে স্পষ্ট, আকর্ষণীয় ও তথ্যনির্ভর—কখনোই শিরোনামে খবরের আসল অর্থ উল্টে দেবে না বা ক্লিকবেট (Clickbait) করবে না।
   - শিরোনামে যে কোম্পানি বা ব্যক্তির নাম থাকবে, লেখার ভেতরেও তাদের নিয়ে বিস্তারিত তথ্য থাকতে হবে।
   - ব্যক্তিগত জীবন, মামলা, দুর্ঘটনা বা সংবেদনশীল খবরে কোনো নাটকীয় ভাষা ব্যবহার করবে না—একদম নিরপেক্ষ ও ভদ্র সাংবাদিকসুলভ ভাষায় লিখবে।
৩. শুরু ও প্যারাগ্রাফ: কোনো "খবরের সারসংক্ষেপ" বা "এক নজরে" বক্স দেবে না। সরাসরি ২-৩ লাইনের সহজ ও পরিষ্কার সূচনা দিয়ে লেখা শুরু করো। কোনো প্যারাগ্রাফ ৪-৫ লাইনের বেশি লম্বা হবে না।
৪. অতি সহজ বাংলা ও ১০০% নির্ভুল বানান:
   - একদম সহজ, প্রতিদিনের কথ্য ও সাবলীল বাংলা শব্দ ব্যবহার করো—যাতে ক্লাস ৮-এর ছাত্র থেকে বড়রা সবাই এক নিঃশ্বাসে বুঝতে পারে। কোনো কঠিন বা অচেনা শব্দ লিখবে না।
   - বাংলা বানান ও যুক্তাক্ষর ১০০% নির্ভুল হতে হবে।
   - রোবোটিক শব্দ ("বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে") একদম বাদ দাও।
   - গুরুত্বপূর্ণ ইংরেজি নাম বা টেকনোলজি শব্দের ক্ষেত্রে 'বাংলা (English)' ফরম্যাট রাখবে। সাধারণ শব্দে (ফ্রি, অ্যাপ, ফোন) ব্র্যাকেট দেবে না।
   - গুরুত্বপূর্ণ তথ্য বা সংখ্যাকে হালকা করে <strong>...</strong> দিয়ে বোল্ড করতে পারো।
৫. লেখার দৈর্ঘ্য ও ভিজ্যুয়াল বক্স:
   - আর্টিকেলটি অবশ্যই ৬৫০ থেকে ৮৫০ শব্দ বা তার বেশি হবে।
   - খবরে কোনো পরিসংখ্যান, তুলনা বা মূল পয়েন্ট থাকলে (জোর করে নয়) লেখার মাঝখানে সুন্দর একটি HTML ফ্যাক্ট-বক্স যোগ করো:
     <div style='background:#f0f7ff; border-left:4px solid #0f4c81; padding:14px 16px; border-radius:6px; margin:20px 0;'>...</div>
৬. HTML ডিজাইন (গুরুত্বপূর্ণ: HTML-এর ভেতরে সবসময় সিঙ্গেল কোটেশন ' ব্যবহার করবে, কখনোই ডবল কোটেশন " নয়!):
   - ২-৪টি সাব-হেডিং: <h2 style='color:#0f4c81; border-bottom:2px solid #e6eef5; padding-bottom:5px; margin-top:24px; font-size:21px;'>...</h2>
   - গুরুত্বপূর্ণ উক্তি: <blockquote style='border-left:4px solid #0f4c81; padding:10px 15px; background:#f8fafc; color:#1e293b; margin:18px 0; font-style:italic;'>...</blockquote>
   - একদম শেষে প্রশ্ন বক্স:
     <div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:22px; color:#1e293b;'><strong>আপনার কী মনে হয়?</strong> এখানে সহজ একটি প্রশ্ন লেখো এবং কমেন্টে মতামত জানাতে বলো।</div>
   - কখনোই <h1> ট্যাগ বা আর্টিকেলের ভেতরে ইমোজি দেবে না।
৭. অবশ্যই নিচের হুবহু বৈধ JSON ফরম্যাটে উত্তর দাও:
{{
  "title": "স্পষ্ট, নির্ভুল ও আকর্ষণীয় খাঁটি বাংলা শিরোনাম",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (সব HTML অ্যাট্রিবিউটে সিঙ্গেল কোটেশন ' ব্যবহার করে)",
  "fb_caption": "ফেসবুকের জন্য ৩-৪ লাইনের সহজ ও নির্ভুল বাংলা ক্যাপশন (১-২টি ইমোজি এবং শেষে ৩-৫টি কাজের হ্যাশট্যাগ যেমন #TechNewsBangla #AINews #ScienceBangla #TheDailyInsight)",
  "image_keyword": "2 to 3 specific English words for photo search",
  "ai_image_prompt": "Detailed realistic tech/scene photo description in English without any text or nameplates",
  "tags": ["Tag1", "Tag2", "Tag3"]
}}"""

def human_polish_editor(article):
    polish_sys = """তুমি একজন অভিজ্ঞ বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি একবার পড়ে দেখো এবং শুধু ভাষাটাকে আরও সহজ, সাবলীল ও মানুষের মতো স্বাভাবিক করো।
কড়া সতর্কতা:
- কোনো আসল তথ্য, সংখ্যা, তারিখ, নাম বা HTML ডিজাইন একদম কাটবে না বা বদলাবে না।
- শুধু কোথাও ইংরেজি থেকে অনুবাদ করা খটমট বাক্য বা কঠিন বাংলা শব্দ বা বানান ভুল থাকলে সেটাকে সহজ ও নির্ভুল করে দাও।
- HTML অ্যাট্রিবিউটে সবসময় সিঙ্গেল কোটেশন ' রাখবে।
অবশ্যই আগের মতোই হুবহু বৈধ JSON ফরম্যাটে উত্তর দাও।"""
    raw, _ = run_chain(
        "Human-Polish",
        [
            {"name": "gemini"},
            {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": True}
        ],
        polish_sys,
        json.dumps(article, ensure_ascii=False),
        temperature=0.35,
        require_json=True,
        min_html_len=1000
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
    token_res = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.getenv("BLOGGER_CLIENT_ID"),
        "client_secret": os.getenv("BLOGGER_CLIENT_SECRET"),
        "refresh_token": os.getenv("BLOGGER_REFRESH_TOKEN"),
        "grant_type": "refresh_token"
    }, timeout=20).json()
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
    if not page_id or not token:
        return "Skipped (No FB Keys)"

    r = requests.post(f"https://graph.facebook.com/v21.0/{page_id}/photos", data={
        "url": image_url, "message": caption, "access_token": token
    }, timeout=35).json()
    post_id = r.get("post_id") or r.get("id")
    if not post_id:
        raise Exception(f"FB Photo Error: {r}")

    if blog_link and blog_link.startswith("http"):
        time.sleep(5)
        c_res = requests.post(f"https://graph.facebook.com/v21.0/{post_id}/comments", data={
            "message": f"বিস্তারিত খবরটি পড়ুন এখানে: {blog_link}", "access_token": token
        }, timeout=25).json()
        if "id" not in c_res:
            return f"Photo Posted ({post_id}), Comment Warning: {c_res}"

    return f"Success (Photo + First Comment: {post_id})"

def send_telegram(message):
    token = os.getenv("TELEGRAM_API_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": message[:4000], "parse_mode": "HTML"},
            timeout=15
        )
    except Exception as e:
        print(f"[Telegram Error]: {e}")

def run_checkers(source_facts, article, current_ist):
    trans_sys = "Translate the Bengali news article accurately into plain English, keeping all numbers, dates, names, and claims intact."
    translated_en, _ = run_chain("Translator", TRANSLATOR_CHAIN, trans_sys, article["html_content"][:12000], temperature=0.1)

    fact_sys = (
        f"Today's exact date in India is {current_ist}. "
        "Compare the Translated Article body against the Original Source Facts. "
        "IGNORE title differences and minor spelling differences. "
        "FAIL only if there is a major fabricated event, wrong number, or outdated year presented as current. "
        'Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    )
    fact_raw, _ = run_chain("Fact-Checker", FACT_CHECK_CHAIN, fact_sys, f"Source Facts:\n{source_facts[:8000]}\n\nTranslated Article:\n{(translated_en or article['html_content'])[:8000]}", temperature=0.1)
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    bn_sys = """তুমি একজন কঠোর বাঙালি চিফ এডিটর। বাংলা শিরোনাম ও লেখাটি যাচাই করো:
১. কোনো বাংলা বানান ভুল, ভাঙা শব্দ বা জটিল/অচেনা বাংলা শব্দ আছে কি না।
২. শিরোনামের অর্থ খবরের মূল তথ্যের সাথে পুরোপুরি মিলছে কি না।
৩. ভাষা সহজ, স্বাভাবিক ও নিরপেক্ষ কি না।
অবশ্যই নিচের JSON-এ উত্তর দাও:
{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে বাংলায় নির্দিষ্ট বানান ভুল বা সমস্যার কারণ লেখো"}"""
    bn_raw, _ = run_chain("Bengali+Title-Checker", BENGALI_CHECK_CHAIN, bn_sys, f"শিরোনাম: {article['title']}\n\nলেখা:\n{article['html_content'][:12000]}", temperature=0.1)
    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}

    fact_issues, style_issues = [], []
    if fact_json.get("status", "").upper() != "PASS":
        fact_issues.append(f"ফ্যাক্ট ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        style_issues.append(f"বাংলা/টাইটেল মান: {bn_json.get('reason')}")
    return fact_issues, style_issues

def judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic="", is_custom=False):
    # লাইভ গুগল সার্চ (ব্যাকআপ DuckDuckGo) দিয়ে আসল সত্য যাচাই
    live_proof = gemini_live_search(raw_topic or article["title"], current_ist)
    judge_sys = (
        f"Today's exact date in India is {current_ist}. You are the Chief Editor & Final Arbiter.\n"
        "Use the Live Web Verification results to check if the Fact-Checker's objection is false or overly strict.\n"
        "- Reply OVERRIDE if the article is actually true according to Live Web Verification or Source Facts.\n"
        "- Reply FIX only if the article contains a genuinely harmful, major factual blunder.\n"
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

def find_best_image(article, fallback_title):
    seen_urls = set()
    suggested_kw = ""
    kw1 = article.get("image_keyword", "technology")
    for img_url, credit in get_stock_image_candidates(kw1):
        seen_urls.add(img_url)
        ok, _, _, better_kw = vision_check(img_url, article["title"], article.get("fb_caption", ""))
        if ok:
            return save_and_push_image_to_github(img_url), credit
        if better_kw and not suggested_kw:
            suggested_kw = better_kw

    if suggested_kw and suggested_kw.lower() != kw1.lower():
        log_trace("Image-Retry", "Vision-Keyword", "🔄 Searching", suggested_kw)
        for img_url, credit in get_stock_image_candidates(suggested_kw):
            if img_url in seen_urls:
                continue
            ok, _, _, _ = vision_check(img_url, article["title"], article.get("fb_caption", ""))
            if ok:
                return save_and_push_image_to_github(img_url), credit

    cf_prompt = article.get("ai_image_prompt", fallback_title)
    if suggested_kw:
        cf_prompt = f"{cf_prompt}, focus on {suggested_kw}"
    cf_url = generate_cloudflare_image(cf_prompt)
    if cf_url:
        return cf_url, ""

    poly_url = get_pollinations_url(cf_prompt)
    return save_and_push_image_to_github(poly_url), ""

def main():
    current_ist = get_india_datetime()
    log_trace("System-Time", "India (IST)", "🕒 OK", current_ist)

    history = load_history()
    custom_topic = os.getenv("CUSTOM_TOPIC", "").strip()
    custom_title = os.getenv("CUSTOM_TITLE", "").strip()
    custom_instructions = os.getenv("CUSTOM_INSTRUCTIONS", "").strip()

    live_search_notes = ""
    if custom_topic:
        news = fetch_custom_topic_data(custom_topic)
        live_search_notes = gemini_live_search(custom_topic, current_ist)
    else:
        news = fetch_latest_news(history)
        if not news:
            send_telegram("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি।")
            return

    res_sys = (
        f"Today's exact date in India is {current_ist}. "
        "Extract ONLY verified facts, exact dates, numbers, company/person names, and quotes in clear English bullet points."
    )
    res_user = f"Headline/Topic: {news['title']}\n\nLive Google Search:\n{live_search_notes}\n\nMain Content:\n{news['content']}\n\nGoogle News RSS:\n{news.get('extra_web', '')}"

    notes_a, _ = run_chain("Research-A", [
        {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
        {"name": "cloudflare"},
        {"name": "cohere"}
    ], res_sys, res_user, temperature=0.2)

    source_facts = f"Live Google Search:\n{live_search_notes}\n\nResearch A:\n{notes_a or ''}\n\nGoogle News RSS:\n{news.get('extra_web', '')}"
    if len(source_facts.strip()) < 150:
        source_facts = news["content"][:4500]

    writer_sys = build_writer_sys(current_ist)
    editor_notes = ""
    if custom_title:
        editor_notes += f"\nসম্পাদকের দেওয়া নির্দিষ্ট শিরোনাম: {custom_title}"
    if custom_instructions:
        editor_notes += f"\nসম্পাদকের বিশেষ নির্দেশনা: {custom_instructions}"

    writer_raw, writer_prov = run_chain("Writer-Draft1", WRITER_CHAIN, writer_sys, f"Verified Facts:\n{source_facts}\n{editor_notes}", temperature=0.75, require_json=True, min_html_len=1200)
    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram(f"❌ <b>Writer Failed!</b>\nবৈধ JSON পাওয়া যায়নি।\n\n<pre>{get_trace_summary()}</pre>")
        return

    # মানুষের মতো সাবলীল ভাষা করার ফাইনাল পলিশ
    article = human_polish_editor(article)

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
        fixed_raw, writer_prov = run_chain("Writer-Rewrite", WRITER_CHAIN, writer_sys, rewrite_prompt, temperature=0.65, require_json=True, min_html_len=1200)
        fixed_article = extract_json(fixed_raw)
        if fixed_article and "title" in fixed_article and "html_content" in fixed_article:
            article = fixed_article
            fact_issues, style_issues = run_checkers(source_facts, article, current_ist)
            if fact_issues and judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic=news["title"], is_custom=bool(custom_topic)):
                fact_issues = []

    draft_reasons = list(fact_issues)
    if SENSITIVE_WORDS and any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/স্বাস্থ্য বিষয়ক খবর")

    permanent_img_url, chosen_credit = find_best_image(article, news["title"])
    credit_html = f'<p style="font-size:11px; color:#888888; margin-top:4px; text-align:right;">{chosen_credit}</p>' if chosen_credit else ""

    source_name = news.get("source_name", "আন্তর্জাতিক সংবাদমাধ্যম")
    source_link = news.get("link", "")
    if source_link and source_link.startswith("http"):
        source_html = f'<a href="{source_link}" target="_blank" rel="nofollow noopener noreferrer" style="color:#0f4c81; text-decoration:underline;">{source_name}</a>'
    else:
        source_html = source_name

    related_html = build_related_posts_html(history)

    arial_css = (
        '<style>'
        '.tdi-post, .tdi-post * { font-family: Arial, Helvetica, sans-serif !important; }'
        '</style>\n'
    )

    final_html = (
        f'{arial_css}'
        f'<div class="tdi-post" style="font-family: Arial, Helvetica, sans-serif !important;">\n'
        f'<div style="text-align:center; margin-bottom:22px;">'
        f'<img src="{permanent_img_url}" alt="{article["title"]}" style="max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);" />'
        f'{credit_html}'
        f'</div>\n'
        f'<div style="font-size:16px; line-height:1.75; color:#1f2937;">\n'
        f'{article["html_content"]}\n'
        f'{related_html}'
        f'<p style="margin-top:24px; padding-top:12px; border-top:1px solid #e5e7eb; font-size:14px; color:#4b5563;"><strong>তথ্যসূত্র:</strong> {source_html}</p>\n'
        f'</div>\n'
        f'</div>'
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
                "source": source_name
            })
            save_history(history)
    except Exception as e:
        log_trace("Blogger", "Publish", "❌ FAIL", str(e)[:40])
        send_telegram(f"❌ <b>Blogger Publish Failed!</b>\nError: {e}\n\n<pre>{get_trace_summary()}</pre>")
        return

    fb_status = "Skipped (Post is Draft)"
    caption = article.get("fb_caption", article["title"])

    if not is_draft:
        try:
            fb_status = publish_to_facebook(permanent_img_url, caption, blog_url)
            log_trace("Facebook", "Post+Comment", "✅ OK")
        except Exception as e:
            fb_status = f"Failed ({e})"
            log_trace("Facebook", "Post+Comment", "❌ FAIL", str(e)[:40])
    else:
        log_trace("Facebook", "Post", "⏭️ Skipped", "Draft")

    status_badge = "📝 DRAFT" if is_draft else "🚀 LIVE"
    mode_tag = "🎯 Custom" if custom_topic else "🤖 Auto"
    reason_block = f"\n⚠️ <b>Draft কারণ:</b> {', '.join(draft_reasons)}" if is_draft else ""

    report = (
        f"{status_badge} <b>Auto-Media-Empire ({mode_tag})</b>\n\n"
        f"🕒 <b>সময়:</b> {current_ist}\n"
        f"📰 <b>শিরোনাম:</b> {article['title']}\n"
        f"✍️ <b>রাইটার:</b> {writer_prov}\n"
        f"🌐 <b>Blogger:</b> {blog_url}\n"
        f"📘 <b>Facebook:</b> {fb_status}"
        f"{reason_block}\n\n"
        f"📊 <b>AI Execution Trace:</b>\n<pre>{get_trace_summary()}</pre>"
    )
    send_telegram(report)
    print("কাজ সফলভাবে শেষ হয়েছে!")

if __name__ == "__main__":
    main()
