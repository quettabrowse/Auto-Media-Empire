import os
import json
import time
from datetime import datetime, timezone, timedelta
import requests
from ai_engine import run_chain, vision_check, extract_json, get_trace_summary, log_trace
from media_engine import (
    fetch_latest_news,
    fetch_custom_topic_data,
    get_stock_image_candidates,
    save_and_push_image_to_github,
    generate_cloudflare_image,
    get_pollinations_url
)

HISTORY_FILE = "posted_history.json"
SENSITIVE_WORDS = ["cancer", "medicine", "vaccine", "hospital", "death", "suicide", "doctor", "স্বাস্থ্য", "ওষুধ", "চিকিৎসা", "মৃত্যু"]

WRITER_CHAIN = [
    {"name": "gemini"},
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "kilo", "url": "https://ai-gateway.kilo.ai/api/v1", "model": "kilo-auto/free", "keyless": True},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"}
]

FACT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "Meta-Llama-3.3-70B-Instruct"},
    {"name": "cloudflare"},
    {"name": "cohere"}
]

SOLVER_JUDGE_CHAIN = [
    {"name": "gemini"},
    {"name": "cohere"},
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"}
]

BENGALI_CHECK_CHAIN = [
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "cohere"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-4-26b-a4b-it:free"},
    {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True}
]

def get_india_datetime():
    """GitHub সার্ভার থেকে অটোমেটিক ভারতের আসল তারিখ ও সময় (IST) বের করা"""
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    return now.strftime("%d %B %Y, %I:%M %p IST")

def build_writer_sys(current_ist):
    return f"""তুমি কলকাতার একজন জনপ্রিয়, বন্ধুভাবাপন্ন ও অভিজ্ঞ টেকনোলজি, AI ও বিজ্ঞান সাংবাদিক।
বর্তমান তারিখ ও সময় (ভারতীয় সময়): {current_ist}

তোমার লেখার স্টাইল ও কড়া নিয়ম:
১. বর্তমান তারিখ মেনে চলা: আজ {current_ist}। কখনোই ২০২৪ বা পুরোনো কোনো সালের ঘটনাকে "গত মাসে", "সম্প্রতি" বা "আগামী জুলাইয়ে" বলে লিখবে না! পুরোনো প্রসঙ্গ এলে স্পষ্টভাবে পুরোনো ইতিহাস হিসেবে উল্লেখ করো।
২. ভদ্র, স্মার্ট ও কৌতূহল জাগানো শিরোনাম (Title): কাউকে অপমান, কটাক্ষ বা আক্রমণ না করে ভদ্র, বুদ্ধিদীপ্ত ও চমক জাগানো বাংলা শিরোনাম দাও—যাতে পাঠক আগ্রহ নিয়ে পড়তে শুরু করে। তবে সম্পাদক নির্দিষ্ট শিরোনাম দিলে সেটাই ব্যবহার করো।
৩. কোনো "খবরের সারসংক্ষেপ" বক্স দেবে না! সরাসরি ২-৩ লাইনের দারুণ, সহজ ও রোমাঞ্চকর শুরু দিয়ে লেখা শুরু করো।
৪. ১০০% মানুষের মতো স্বাভাবিক ও প্রাণবন্ত বাংলা (Humanistic Tone):
   - পুরো লেখাটা এমনভাবে লেখো যেন একজন বাস্তব মানুষ বন্ধুর মতো গল্প শোনাচ্ছে—কোথাও যেন রোবটের অনুবাদ বা যান্ত্রিক AI-এর ছোঁয়া ("বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে", "অবশ্য কারণও রয়েছে") না থাকে।
   - ব্র্যাকেটের (Brackets) ব্যালেন্সড নিয়ম: ফ্রি, পেইড, অ্যাপ, ফোন, টাকা, ভিডিও-র মতো অতি সহজ শব্দের পাশে অযথা ব্র্যাকেটে ইংরেজি লিখবে না। তবে কোনো কঠিন বা টেকনিক্যাল শব্দ এলে (যেমন প্যারামিটার, এক্সাফ্লপ, মাইক্রো-গ্রিড) পাঠককে সহজ করে বোঝানোর জন্য ব্র্যাকেটে ৩-৫ শব্দে তার সহজ ব্যাখ্যা অবশ্যই দেবে—তবে তা যেন অতিরিক্ত না হয়।
   - GPU, Data Center, AI, Model, Chip-এর মতো পরিচিত টেক শব্দগুলো স্বাভাবিকভাবে ব্যবহার করো।
   - শেষের প্রশ্ন বক্সটার ঠিক আগে ১-২ লাইন স্বাভাবিক মানুষের মতো নিজস্ব পর্যবেক্ষণ বা মতামত যোগ করো যাতে লেখাটা জ্যান্ত লাগে।
৫. লেখার দৈর্ঘ্য ও প্যারাগ্রাফ:
   - আর্টিকেলটি কমপক্ষে ৬০০ থেকে ৮০০ শব্দ, বা তারও বেশি হবে। প্রতিটি অনুচ্ছেদে আসল তথ্য (তারিখ, সংখ্যা, কোম্পানির নাম ও মূল উক্তি) রাখো।
   - প্যারাগ্রাফগুলো স্বাভাবিক রাখো, তবে কোনো প্যারাগ্রাফ বা বড় বাক্য ৪-৫ লাইনের বেশি লম্বা হয়ে গেলে সেটি ভেঙে নতুন <p> ট্যাগে লেখো যাতে মোবাইলে পড়তে আরাম লাগে।
৬. পরিমিত ও সুন্দর HTML ডিজাইন:
   - ২-৪টি পরিষ্কার সাব-হেডিং দাও এভাবে: <h2 style="color:#0f4c81; border-bottom:2px solid #e6eef5; padding-bottom:5px; margin-top:24px; font-size:21px;">...</h2>
   - গুরুত্বপূর্ণ কোনো উক্তি (Quote) থাকলে এভাবে দাও: <blockquote style="border-left:4px solid #0f4c81; padding:10px 15px; background:#f8fafc; color:#1e293b; margin:18px 0; font-style:italic;">...</blockquote>
   - আর্টিকেলের একদম শেষে পাঠকদের মতামত জানতে চেয়ে ১টি আকর্ষণীয় প্রশ্ন একটি সাধারণ ও পরিচ্ছন্ন বক্সে দাও ঠিক এভাবে:
     <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:22px; color:#1e293b;"><strong>আপনার কী মনে হয়?</strong> এখানে তোমার আকর্ষণীয় প্রশ্নটি লেখো এবং কমেন্টে মতামত জানাতে বলো।</div>
   - কখনোই <h1> ট্যাগ বা আর্টিকেলের ভেতরে ইমোজি দেবে না।
৭. ছবির প্রম্পট (`ai_image_prompt`): মানুষের ক্লোজ-আপ মুখ বা নেমপ্লেট ছাড়া পরিষ্কার টেকনোলজি, ডিভাইস, চিপ বা আধুনিক অফিসের দৃশ্য বর্ণনা করো, যাতে ছবিতে কোনো ভুল বানানের লেখা না আসে।
৮. অবশ্যই নিচের হুবহু JSON ফরম্যাটে উত্তর দাও:
{{
  "title": "ভদ্র, স্মার্ট ও কৌতূহল জাগানো খাঁটি বাংলা শিরোনাম",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (কোনো সারসংক্ষেপ বক্স ছাড়া, এবং একদম শেষে ওই পরিচ্ছন্ন প্রশ্ন বক্সসহ)",
  "fb_caption": "ফেসবুকের জন্য ৩-৪ লাইনের কৌতূহল জাগানো বাংলা ক্যাপশন (১-২টি প্রাসঙ্গিক ইমোজি দিতে পারো)",
  "image_keyword": "2 to 3 specific English words for Openverse/Pixabay/Wikimedia photo search",
  "ai_image_prompt": "Detailed realistic tech/scene photo description in English without any text or nameplates",
  "tags": ["Tag1", "Tag2", "Tag3"]
}}"""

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
    """ব্যাক-ট্রান্সলেটর + ইংরেজি ফ্যাক্ট-চেকার + বাংলা ও টাইটেল চেকার"""
    trans_sys = "Translate the Bengali news article accurately into plain English, keeping all numbers, dates, names, and claims intact."
    translated_en, _ = run_chain("Translator", [
        {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True},
        {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"},
        {"name": "meganova", "url": "https://api.meganova.ai/v1", "key_env": "MEGANOVA_API_KEY", "model": "mistralai/Mistral-Small-3.2-24B-Instruct-2506"}
    ], trans_sys, article["html_content"][:12000], temperature=0.1)

    fact_sys = (
        f"Today's exact date in India is {current_ist}. "
        "Compare the Translated Article body against the Original Source Facts. "
        "IGNORE title/headline differences (creative headlines are expected) and minor foreign name spelling differences from back-translation. "
        "FAIL only if there is a major fabricated event, wrong number, contradicted core fact, or outdated year presented as current. "
        'Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    )
    fact_raw, _ = run_chain("Fact-Checker", FACT_CHECK_CHAIN, fact_sys, f"Source Facts:\n{source_facts[:8000]}\n\nTranslated Article:\n{(translated_en or article['html_content'])[:8000]}", temperature=0.1)
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    bn_sys = """তুমি একজন কঠোর বাঙালি চিফ এডিটর। নিচের বাংলা শিরোনাম ও আর্টিকেলটি যাচাই করো:
১. শিরোনাম (Title) কি ভদ্র, আকর্ষণীয়, কৌতূহলী এবং নির্ভুল?
২. লেখাটা কি একদম সহজ, মানুষের মতো স্বাভাবিক, বিস্তারিত ও তথ্যসমৃদ্ধ?
অবশ্যই নিচের JSON-এ উত্তর দাও:
{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে বাংলায় নির্দিষ্ট কোন শব্দ, শিরোনাম বা অংশ ঠিক করতে হবে তা লেখো"}"""
    bn_raw, _ = run_chain("Bengali+Title-Checker", BENGALI_CHECK_CHAIN, bn_sys, f"শিরোনাম: {article['title']}\n\nলেখা:\n{article['html_content'][:12000]}", temperature=0.1)
    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}

    fact_issues = []
    style_issues = []
    if fact_json.get("status", "").upper() != "PASS":
        fact_issues.append(f"ফ্যাক্ট ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        style_issues.append(f"বাংলা/টাইটেল মান: {bn_json.get('reason')}")
    return fact_issues, style_issues

def judge_fact_dispute(source_facts, article, fact_issues, current_ist, is_custom=False):
    """স্মার্ট Solver / Judge AI: চেকার নিজে ভুল বা পুরোনো তথ্যের ওপর ভিত্তি করে আপত্তি তুললে OVERRIDE করবে"""
    judge_sys = (
        f"Today's exact date in India is {current_ist}. You are the Chief Editor & Final Arbiter.\n"
        "A Fact-Checker has flagged a Bengali article. Sometimes automated fact-checkers falsely reject valid articles "
        "(especially on very recent 2026 tech/AI releases or custom topics) because one of the research snippets lacked data or was outdated.\n"
        "- Reply OVERRIDE if the Fact-Checker's objection seems overly strict, pedantic, or caused by missing/outdated checker evidence, and the article is actually reasonable and safe to publish LIVE without changes.\n"
        "- Reply FIX if the article contains a genuinely harmful, major factual blunder that truly needs rewriting.\n"
        'Reply ONLY in JSON: {"decision": "OVERRIDE" or "FIX", "reason": "short reason"}'
    )
    user_p = (
        f"Mode: {'Custom Topic' if is_custom else 'Auto RSS'}\n"
        f"Fact-Checker Objection: {'; '.join(fact_issues)}\n\n"
        f"Article Title: {article['title']}\n"
        f"Article Excerpt: {article['html_content'][:4000]}\n\n"
        f"Source Facts:\n{source_facts[:4000]}"
    )
    raw, _ = run_chain("Solver-Judge", SOLVER_JUDGE_CHAIN, judge_sys, user_p, temperature=0.1)
    res = extract_json(raw)
    if res and res.get("decision", "").upper() == "OVERRIDE":
        log_trace("Solver-Judge", "Checker Overridden", "✅ LIVE", res.get("reason", "")[:45])
        return True
    log_trace("Solver-Judge", "Needs Fix", "🔄 Rewrite", (res or {}).get("reason", "")[:45])
    return False

def find_best_image(article, fallback_title):
    """স্মার্ট ২-রাউন্ড আসল ছবি খোঁজা -> Cloudflare AI -> Pollinations (AI ছবিতে কোনো ক্যাপশন থাকবে না)"""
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

    log_trace("Image-Fallback", "Pollinations", "⚡ Last Backup", "Live upload allowed")
    poly_url = get_pollinations_url(cf_prompt)
    return save_and_push_image_to_github(poly_url), ""

def main():
    current_ist = get_india_datetime()
    log_trace("System-Time", "India (IST)", "🕒 OK", current_ist)

    history = load_history()
    custom_topic = os.getenv("CUSTOM_TOPIC", "").strip()
    custom_title = os.getenv("CUSTOM_TITLE", "").strip()
    custom_instructions = os.getenv("CUSTOM_INSTRUCTIONS", "").strip()

    if custom_topic:
        news = fetch_custom_topic_data(custom_topic)
    else:
        news = fetch_latest_news(history)
        if not news:
            send_telegram("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি।")
            return

    # ধাপ ১: ডুয়াল রিসার্চার + ইন্টারনেট সার্চ (ভারতের বর্তমান তারিখসহ)
    res_sys = (
        f"Today's exact date and time in India is {current_ist}. "
        "You are an investigative tech, AI & news researcher. Extract ONLY verified facts, exact dates, numbers, company/person names, "
        "background context, and exact quotes in clear English bullet points. Clearly distinguish older historical dates from current events."
    )
    res_user = f"Headline/Topic: {news['title']}\n\nMain Content:\n{news['content']}\n\nExtra Internet Context:\n{news.get('extra_web', '')}"

    notes_a, _ = run_chain("Research-A", [
        {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
        {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "Meta-Llama-3.3-70B-Instruct"},
        {"name": "cloudflare"}
    ], res_sys, res_user, temperature=0.2)

    notes_b, _ = run_chain("Research-B", [
        {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True},
        {"name": "cohere"}
    ], res_sys, res_user, temperature=0.2)

    source_facts = f"Research A:\n{notes_a or ''}\n\nResearch B:\n{notes_b or ''}\n\nExtra Web Context:\n{news.get('extra_web', '')}"
    if len(source_facts.strip()) < 150:
        source_facts = news["content"][:4500]

    # ধাপ ২: মূল বাংলা সাংবাদিক (প্রথম খসড়া)
    writer_sys = build_writer_sys(current_ist)
    editor_notes = ""
    if custom_title:
        editor_notes += f"\nসম্পাদকের দেওয়া নির্দিষ্ট শিরোনাম (অবশ্যই এটাই ব্যবহার করো): {custom_title}"
    if custom_instructions:
        editor_notes += f"\nসম্পাদকের বিশেষ নির্দেশনা: {custom_instructions}"

    writer_prompt = f"Verified Facts:\n{source_facts}\n{editor_notes}"
    writer_raw, writer_prov = run_chain("Writer-Draft1", WRITER_CHAIN, writer_sys, writer_prompt, temperature=0.75)
    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram(f"❌ <b>Writer Failed!</b>\nJSON পাওয়া যায়নি।\n\n<pre>{get_trace_summary()}</pre>")
        return

    # ধাপ ৩: চেকার + স্মার্ট Solver/Judge AI + অটো-রি-রাইট লুপ
    fact_issues, style_issues = run_checkers(source_facts, article, current_ist)

    if fact_issues:
        # প্রথমে Solver/Judge যাচাই করবে চেকার নিজেই ভুল করছে কি না
        if judge_fact_dispute(source_facts, article, fact_issues, current_ist, is_custom=bool(custom_topic)):
            fact_issues = []  # চেকারের ভুল আপত্তি বাতিল, লেখা বদলানো হবে না

    all_issues = fact_issues + style_issues
    if all_issues:
        log_trace("Auto-Rewrite", "Triggered", "🔄 Fixing", "; ".join(all_issues)[:60])
        rewrite_prompt = (
            f"বর্তমান তারিখ (IST): {current_ist}\n"
            f"তুমি আগে এই বাংলা আর্টিকেলটি লিখেছিলে:\n{json.dumps(article, ensure_ascii=False)}\n\n"
            f"আমাদের চিফ এডিটর ও ফ্যাক্ট-চেকার নিচের ভুলগুলো ধরেছেন:\n- " + "\n- ".join(all_issues) + "\n\n"
            f"মূল তথ্য:\n{source_facts[:4000]}\n{editor_notes}\n\n"
            "এখন তোমার আগের লেখাটির ভালো অংশ রেখে শুধু উপরের ভুলগুলো ঠিক করে আরও সহজ, মানুষের মতো প্রাণবন্ত, তথ্যসমৃদ্ধ ও বিস্তারিত (৬০০-৮০০ শব্দ বা তারও বেশি) করে একই JSON ফরম্যাটে আবার দাও।"
        )
        fixed_raw, writer_prov = run_chain("Writer-Rewrite", WRITER_CHAIN, writer_sys, rewrite_prompt, temperature=0.65)
        fixed_article = extract_json(fixed_raw)
        if fixed_article and "title" in fixed_article and "html_content" in fixed_article:
            article = fixed_article
            fact_issues, style_issues = run_checkers(source_facts, article, current_ist)
            if fact_issues:
                if judge_fact_dispute(source_facts, article, fact_issues, current_ist, is_custom=bool(custom_topic)):
                    fact_issues = []

    draft_reasons = list(fact_issues)
    if any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/স্বাস্থ্য বিষয়ক খবর")

    # ধাপ ৪: স্মার্ট ২-রাউন্ড আসল ছবি + Cloudflare AI ব্যাকআপ
    permanent_img_url, chosen_credit = find_best_image(article, news["title"])

    credit_html = (
        f'<p style="font-size:11px; color:#888888; margin-top:4px; text-align:right;">{chosen_credit}</p>'
        if chosen_credit else ""
    )

    source_name = news.get("source_name", "আন্তর্জাতিক সংবাদমাধ্যম")
    source_link = news.get("link", "")
    if source_link and source_link.startswith("http"):
        source_html = f'<a href="{source_link}" target="_blank" rel="nofollow noopener noreferrer" style="color:#0f4c81; text-decoration:underline;">{source_name}</a>'
    else:
        source_html = source_name

    final_html = (
        f'<div style="text-align:center; margin-bottom:22px;">'
        f'<img src="{permanent_img_url}" alt="{article["title"]}" style="max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);" />'
        f'{credit_html}'
        f'</div>\n'
        f'<div style="font-size:16px; line-height:1.75; color:#1f2937;">\n'
        f'{article["html_content"]}\n'
        f'<p style="margin-top:24px; padding-top:12px; border-top:1px solid #e5e7eb; font-size:14px; color:#4b5563;"><strong>তথ্যসূত্র:</strong> {source_html}</p>\n'
        f'</div>'
    )

    is_draft = len(draft_reasons) > 0

    # ধাপ ৫: Blogger + Facebook (Photo + First Comment Link) + Telegram
    try:
        blog_url = publish_to_blogger(article["title"], final_html, article.get("tags", ["Tech"]), is_draft=is_draft)
        if news.get("link"):
            history.append({"url": news["link"], "title": news["title"], "source": source_name})
            save_history(history)
    except Exception as e:
        send_telegram(f"❌ <b>Blogger Publish Failed!</b>\nError: {e}\n\n<pre>{get_trace_summary()}</pre>")
        return

    fb_status = "Skipped (Post is Draft)"
    if not is_draft:
        try:
            fb_status = publish_to_facebook(permanent_img_url, article.get("fb_caption", article["title"]), blog_url)
        except Exception as e:
            fb_status = f"Failed ({e})"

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
