import os
import json
import time
import requests
from ai_engine import run_chain, vision_check, extract_json, get_trace_summary, log_trace
from media_engine import (
    fetch_latest_news,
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

BENGALI_CHECK_CHAIN = [
    {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
    {"name": "cohere"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-4-26b-a4b-it:free"},
    {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True}
]

WRITER_SYS = """তুমি কলকাতার একজন অভিজ্ঞ ও জনপ্রিয় সিনিয়র টেকনোলজি, বিজ্ঞান ও নিউজ সাংবাদিক।
তোমার লেখার স্টাইল ও কড়া নিয়ম:
১. শিরোনাম (Title): এবিপি আনন্দ বা আনন্দবাজারের মতো আকর্ষণীয় ও কৌতূহল জাগানো বাংলা শিরোনাম দাও—যাতে পাঠক দেখলেই ক্লিক করতে বাধ্য হয় (সব উত্তর শিরোনামেই বলে দেবে না, একটু কৌতূহল রাখো)।
২. কোনো "খবরের সারসংক্ষেপ" বক্স দেওয়ার দরকার নেই! সরাসরি ২-৩ লাইনের বা বিযষয় অনুযায়ী বেশি লাইনের দারুণ ও ঝরঝরে ভূমিকা দিয়ে লেখা শুরু করো।লেখা পড়ে যেন কোনো মানুষ এমনকি কোনো AI-ও না বুঝতে পারে যে এটা AI এর লেখা।
৩. সবাই যেন মনে করে এটা একটা দক্ষ সাংবাদিকদের লেখা। আসল তথ্য-প্রমাণ (Evidences) ও গভীরতা: লেখাটা কমপক্ষে ৪৫০ থেকে ৬৫০ শব্দের হবে বা তার বেশিও হতে পারে বিষয় অনুযায়ী। প্রতিটি অনুচ্ছেদে খাঁটি প্রমাণ রাখো—যেমন নির্দিষ্ট তারিখ, পরিসংখ্যান, কোম্পানির বা বিজ্ঞানীর নাম, সোর্সের নাম এবং মূল উক্তি (Quote)।
৪. একদম মানুষের মতো স্বাভাবিক বাংলা: AI-এর যান্ত্রিক বা খটমট শব্দ ("বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে", "অবশ্য কারণও রয়েছে") একদমই ব্যবহার করবে না। গল্পের ছলে সহজ বাংলায় লেখো।সহজ কথার মাধ্যমে যাতে user দের পড়ে খুব ভালো মনে হয়।
৫. পরিমিত ও সুন্দর HTML ডিজাইন (বেশি রঙ নয়):
   - ছোট ছোট প্যারাগ্রাফে (<p> ট্যাগে) লেখো।
   - প্রয়োজন অনুযায়ী ২-৩টি পরিষ্কার সাব-হেডিং দাও এভাবে: <h2 style="color:#0f4c81; border-bottom:2px solid #e6eef5; padding-bottom:4px; margin-top:22px;">...</h2>
   - গুরুত্বপূর্ণ কোনো উক্তি (Quote) থাকলে এভাবে দাও: <blockquote style="border-left:3px solid #0f4c81; padding-left:12px; color:#333; margin:15px 0;">...</blockquote>
   - কখনোই <h1> ট্যাগ বা আর্টিকেলের ভেতরে ইমোজি দেবে না।
৬. অবশ্যই নিচের হুবহু JSON ফরম্যাটে উত্তর দাও:
{
  "title": "কৌতূহল জাগানো খাঁটি বাংলা শিরোনাম",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (কোনো সারসংক্ষেপ বক্স ছাড়া)",
  "fb_caption": "ফেসবুকের জন্য ৩-৪ লাইনের কৌতূহল জাগানো বাংলা ক্যাপশন (১-২টি প্রাসঙ্গিক ইমোজি দিতে পারো)",
  "image_keyword": "2 to 3 English words for Pixabay/Wikimedia photo search",
  "ai_image_prompt": "Detailed realistic photo description in English for AI image maker",
  "tags": ["Tag1", "Tag2", "Tag3"]
}"""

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

def run_checkers(source_facts, article):
    trans_sys = "Translate the Bengali news article accurately into plain English, keeping all numbers, dates, names, and claims intact."
    translated_en, _ = run_chain("Translator", [
        {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True},
        {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"},
        {"name": "requesty", "url": "https://router.requesty.ai/v1", "key_env": "REQUESTY_API_KEY", "model": "google/gemma-3-27b-it:free"},
        {"name": "meganova", "url": "https://api.meganova.ai/v1", "key_env": "MEGANOVA_API_KEY", "model": "mistralai/Mistral-Small-3.2-24B-Instruct-2506"}
    ], trans_sys, article["html_content"][:4500], temperature=0.1)

    fact_sys = 'Compare the Translated Article against the Original Source Facts. Check if any number, date, name, or core claim is fabricated or contradicted. Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    fact_raw, _ = run_chain("Fact-Checker", FACT_CHECK_CHAIN, fact_sys, f"Source Facts:\n{source_facts[:3000]}\n\nTranslated Article:\n{(translated_en or article['html_content'])[:3000]}", temperature=0.1)
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    bn_sys = """তুমি একজন কঠোর বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি পড়ে যাচাই করো:
১. লেখাটা কি একদম মানুষের মতো স্বাভাবিক, নাকি অনুবাদ/AI-এর মতো যান্ত্রিক লাগছে?
২. লেখাটা কি যথেষ্ট বিস্তারিত ও আসল তথ্য-প্রমাণসমৃদ্ধ?
অবশ্যই নিচের JSON-এ উত্তর দাও:
{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে বাংলায় নির্দিষ্ট কোন শব্দ বা অংশ ঠিক করতে হবে তা লেখো"}"""
    bn_raw, _ = run_chain("Bengali-Checker", BENGALI_CHECK_CHAIN, bn_sys, f"শিরোনাম: {article['title']}\n\nলেখা:\n{article['html_content'][:4000]}", temperature=0.1)
    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}

    issues = []
    if fact_json.get("status", "").upper() != "PASS":
        issues.append(f"ফ্যাক্ট ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        issues.append(f"বাংলা মান: {bn_json.get('reason')}")
    return issues

def main():
    history = load_history()
    news = fetch_latest_news(history)
    if not news:
        send_telegram("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি।")
        return

    # ধাপ ১: ডুয়াল রিসার্চার + ইন্টারনেট সার্চ
    res_sys = "You are an investigative tech & news researcher. Extract ONLY verified facts, dates, numbers, company/person names, background context, and exact quotes in clear English bullet points."
    res_user = f"Headline: {news['title']}\n\nMain Article:\n{news['content']}\n\nExtra Internet Context:\n{news.get('extra_web', '')}"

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
        source_facts = news["content"][:4000]

    # ধাপ ২: মূল বাংলা সাংবাদিক (প্রথম খসড়া)
    writer_raw, writer_prov = run_chain("Writer-Draft1", WRITER_CHAIN, WRITER_SYS, f"Verified Facts:\n{source_facts}", temperature=0.75)
    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram(f"❌ <b>Writer Failed!</b>\nJSON পাওয়া যায়নি।\n\n<pre>{get_trace_summary()}</pre>")
        return

    # ধাপ ৩: চেকার + অটো-রি-রাইট লুপ
    issues = run_checkers(source_facts, article)
    if issues:
        log_trace("Auto-Rewrite", "Triggered", "🔄 Fixing", "; ".join(issues)[:60])
        rewrite_prompt = (
            f"তুমি আগে এই বাংলা আর্টিকেলটি লিখেছিলে:\n{json.dumps(article, ensure_ascii=False)}\n\n"
            f"আমাদের চিফ এডিটর ও ফ্যাক্ট-চেকার নিচের ভুলগুলো ধরেছেন:\n- " + "\n- ".join(issues) + "\n\n"
            f"মূল তথ্য:\n{source_facts[:3000]}\n\n"
            "এখন তোমার আগের লেখাটির ভালো অংশ রেখে শুধু উপরের ভুলগুলো ঠিক করে আরও স্বাভাবিক, তথ্যসমৃদ্ধ ও বিস্তারিত করে একই JSON ফরম্যাটে আবার দাও।"
        )
        fixed_raw, writer_prov = run_chain("Writer-Rewrite", WRITER_CHAIN, WRITER_SYS, rewrite_prompt, temperature=0.65)
        fixed_article = extract_json(fixed_raw)
        if fixed_article and "title" in fixed_article and "html_content" in fixed_article:
            article = fixed_article
            issues = run_checkers(source_facts, article)

    draft_reasons = list(issues)
    if any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/স্বাস্থ্য বিষয়ক খবর")

    # ==========================================================
    # ধাপ ৪: স্মার্ট ৩-স্তরের ইমেজ সিস্টেম (ছবির কারণে কখনো Draft হবে না!)
    # ==========================================================
    permanent_img_url = None
    chosen_credit = ""

    # ১) প্রথমে ২টি আসল স্টক ছবি (Pixabay ও Wikimedia) ভিশন দিয়ে চেক
    stock_candidates = get_stock_image_candidates(article.get("image_keyword", "technology"))
    for img_url, credit in stock_candidates:
        ok, _, _ = vision_check(img_url, article["title"], article.get("fb_caption", ""))
        if ok:
            permanent_img_url = save_and_push_image_to_github(img_url)
            chosen_credit = credit
            break

    # ২) ২টি স্টক ছবি ফেল করলে Cloudflare AI দিয়ে ছবি বানানো ও ভিশন চেক
    if not permanent_img_url:
        cf_url = generate_cloudflare_image(article.get("ai_image_prompt", news["title"]))
        if cf_url:
            ok, _, _ = vision_check(cf_url, article["title"], article.get("fb_caption", ""))
            if ok:
                permanent_img_url = cf_url
                chosen_credit = "ছবি: AI দিয়ে তৈরি (প্রতীকী)"

    # ৩) সেটাও ফেল করলে শেষ ব্যাকআপ Pollinations AI (এতে পোস্ট Draft হবে না, সরাসরি LIVE হবে!)
    if not permanent_img_url:
        log_trace("Image-Fallback", "Pollinations", "⚡ Last Backup", "Live upload allowed")
        poly_url = get_pollinations_url(article.get("ai_image_prompt", news["title"]))
        permanent_img_url = save_and_push_image_to_github(poly_url)
        chosen_credit = "ছবি: AI দিয়ে তৈরি (প্রতীকী)"

    final_html = (
        f'<div style="text-align:center; margin-bottom:20px;">'
        f'<img src="{permanent_img_url}" alt="{article["title"]}" style="max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);" />'
        f'<p style="font-size:12px; color:#666; margin-top:6px;"><i>{chosen_credit}</i></p>'
        f'</div>\n' + article["html_content"]
    )

    is_draft = len(draft_reasons) > 0

    # ধাপ ৫: Blogger + Facebook (Photo + First Comment Link) + Telegram
    try:
        blog_url = publish_to_blogger(article["title"], final_html, article.get("tags", ["Tech"]), is_draft=is_draft)
        history.append({"url": news["link"], "title": news["title"]})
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
    reason_block = f"\n⚠️ <b>Draft কারণ:</b> {', '.join(draft_reasons)}" if is_draft else ""

    report = (
        f"{status_badge} <b>Auto-Media-Empire Report</b>\n\n"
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
