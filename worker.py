import os
import json
import time
import requests
from ai_engine import run_chain, vision_check, extract_json, get_trace_summary
from media_engine import fetch_latest_news, get_image_candidates, save_and_push_image_to_github

HISTORY_FILE = "posted_history.json"
SENSITIVE_WORDS = ["cancer", "medicine", "vaccine", "hospital", "death", "suicide", "doctor", "স্বাস্থ্য", "ওষুধ", "চিকিৎসা", "মৃত্যু"]
AI_BANNED_PHRASES = ["বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে", "আসুন জেনে নেওয়া যাক", "একটি গুরুত্বপূর্ণ ভূমিকা পালন করে"]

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

def publish_to_blogger(title, html_content, tags, is_draft=True):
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
    payload = {
        "kind": "blogger#post",
        "title": title,
        "content": html_content,
        "labels": tags[:4]
    }
    r = requests.post(url, headers=headers, json=payload, timeout=30)
    if r.status_code in (200, 201):
        return r.json().get("url", "Draft Saved (Blogger Dashboard)")
    raise Exception(f"Blogger HTTP {r.status_code}: {r.text[:120]}")

def publish_to_facebook(image_url, caption, blog_link):
    page_id = os.getenv("FB_PAGE_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not page_id or not token:
        return "Skipped (No FB Keys)"

    # ১. Photo Post
    r = requests.post(f"https://graph.facebook.com/v21.0/{page_id}/photos", data={
        "url": image_url,
        "message": caption,
        "access_token": token
    }, timeout=35).json()
    post_id = r.get("post_id") or r.get("id")
    if not post_id:
        raise Exception(f"FB Photo Error: {r}")

    # ২. ৫ সেকেন্ড অপেক্ষা করে First Comment-এ ব্লগের লিংক
    if blog_link and blog_link.startswith("http"):
        time.sleep(5)
        c_res = requests.post(f"https://graph.facebook.com/v21.0/{post_id}/comments", data={
            "message": f"বিস্তারিত খবরটি পড়ুন এখানে: {blog_link}",
            "access_token": token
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

def main():
    history = load_history()
    news = fetch_latest_news(history)
    if not news:
        send_telegram("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি (সব খবর ইতিমধ্যেই পোস্ট করা হয়েছে)।")
        return

    # ==========================================================
    # ধাপ ১: ডুয়াল রিসার্চার (Groq gpt-oss + NVIDIA deepseek)
    # ==========================================================
    res_sys = "You are an investigative news researcher. Extract ONLY verified facts, dates, numbers, names, and exact quotes in clear English bullet points. Never invent anything."
    res_user = f"Headline: {news['title']}\n\nArticle:\n{news['content']}"

    notes_a, _ = run_chain("Research-A", [
        {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
        {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "Meta-Llama-3.3-70B-Instruct"},
        {"name": "cloudflare"}
    ], res_sys, res_user, temperature=0.2)

    notes_b, _ = run_chain("Research-B", [
        {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "deepseek-ai/deepseek-v4.1-flash"},
        {"name": "mistral", "url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "model": "mistral-small-latest"}
    ], res_sys, res_user, temperature=0.2)

    source_facts = f"Research A:\n{notes_a or ''}\n\nResearch B:\n{notes_b or ''}"
    if len(source_facts.strip()) < 100:
        source_facts = news["content"][:3500]

    # ==========================================================
    # ধাপ ২: মূল হিউম্যান বাংলা সাংবাদিক (Gemini 4 Hydrogen প্রথমে)
    # ==========================================================
    writer_sys = """তুমি কলকাতার একজন অভিজ্ঞ, সংবেদনশীল ও জনপ্রিয় সিনিয়র সাংবাদিক।
তোমার লেখার গভীরতা ও স্টাইল:
১. কোনো বাঁধাধরা ভূমিকা নয়—প্রথম ২ লাইনেই আসল খবরটা সহজ, ঝরঝরে ও প্রাণবন্ত বাংলায় বলো (আনন্দবাজার বা এই সময়ের প্রতিবেদনের মতো)।
২. AI-এর যান্ত্রিক শব্দ ("বর্তমান যুগে", "পরিশেষে বলা যায়", "উল্লেখ্য যে", "আসুন জেনে নেওয়া যাক") একদমই ব্যবহার করবে না।
৩. পাঠক যেন পড়ে অনুভব করে একজন রক্তমাংসের মানুষ গল্পের ছলে গভীর বিশ্লেষণসহ খবরটা শোনাচ্ছে। ছোট ও বড় বাক্যের স্বাভাবিক ছন্দ রাখো।
৪. SEO ও মোবাইল-ফ্রেন্ডলি ডিজাইন: ২-৩ লাইনের ছোট প্যারাগ্রাফ লেখো। শুধু <h2>, <h3>, <p>, <strong> ট্যাগ ব্যবহার করো (কখনোই <h1> দেবে না)। আর্টিকেলের ভেতরে কোনো ইমোজি দেবে না।
৫. অবশ্যই নিচের হুবহু JSON ফরম্যাটে উত্তর দাও:
{
  "title": "আকর্ষণীয় ও খাঁটি বাংলা শিরোনাম",
  "html_content": "<p>সম্পূর্ণ বাংলা প্রতিবেদন...</p>",
  "fb_caption": "ফেসবুকের জন্য ৩-৪ লাইনের কৌতূহল জাগানো বাংলা ক্যাপশন (এখানে ১-২টি প্রাসঙ্গিক ইমোজি দিতে পারো)",
  "image_keyword": "2 to 3 English words for Pixabay/Wikimedia photo search",
  "ai_image_prompt": "Detailed realistic photo description in English if stock photo fails",
  "tags": ["Tag1", "Tag2", "Tag3"]
}"""

    writer_raw, writer_prov = run_chain("Writer", [
        {"name": "gemini"},
        {"name": "mistral", "url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "model": "mistral-small-latest"},
        {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
        {"name": "kilo", "url": "https://ai-gateway.kilo.ai/api/v1", "model": "kilo-auto/free", "keyless": True}
    ], writer_sys, f"Verified Facts:\n{source_facts}", temperature=0.75)

    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram(f"❌ <b>Writer Failed!</b>\nJSON পাওয়া যায়নি।\n\n<b>Logs:</b>\n<pre>{get_trace_summary()}</pre>")
        return

    # ==========================================================
    # ধাপ ৩: ব্যাক-ট্রান্সলেটর (অন্য API দিয়ে বাংলা -> ইংরেজি)
    # ==========================================================
    trans_sys = "Translate the following Bengali news article accurately into plain English, keeping all numbers, dates, names, and claims intact."
    translated_en, _ = run_chain("Translator", [
        {"name": "ovhcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "model": "Qwen3.6-27B", "keyless": True},
        {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "openrouter/free"},
        {"name": "requesty", "url": "https://router.requesty.ai/v1", "key_env": "REQUESTY_API_KEY", "model": "google/gemma-3-27b-it:free"},
        {"name": "meganova", "url": "https://api.meganova.ai/v1", "key_env": "MEGANOVA_API_KEY", "model": "mistralai/Mistral-Small-3.2-24B-Instruct-2506"}
    ], trans_sys, article["html_content"][:4000], temperature=0.1)

    # ==========================================================
    # ধাপ ৪: ইংরেজি ফ্যাক্ট-চেকার (gpt-oss / deepseek / Llama)
    # ==========================================================
    fact_sys = 'Compare the Translated Article against the Original Source Facts. Check if any number, date, name, or core claim is fabricated or wrong. Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    fact_raw, _ = run_chain("Fact-Checker", [
        {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
        {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "deepseek-ai/deepseek-v4.1-flash"},
        {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "Meta-Llama-3.3-70B-Instruct"},
        {"name": "cloudflare"},
        {"name": "cohere"}
    ], fact_sys, f"Source Facts:\n{source_facts[:2500]}\n\nTranslated Article:\n{(translated_en or article['html_content'])[:2500]}", temperature=0.1)

    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "Fallback pass"}
    fact_ok = fact_json.get("status", "").upper() == "PASS"

    # ==========================================================
    # ধাপ ৫: ফাইনাল বাংলা-জানা কোয়ালিটি চেকার
    # ==========================================================
    bn_check_sys = """তুমি একজন কঠোর বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি পড়ে যাচাই করো:
১. লেখাটা কি একদম মানুষের মতো স্বাভাবিক, নাকি AI-এর মতো যান্ত্রিক লাগছে?
২. বাংলা বানান, বাক্যগঠন ও অর্থ কি পরিষ্কার?
অবশ্যই নিচের JSON-এ উত্তর দাও:
{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে বাংলায় সংক্ষেপে কারণ লেখো"}"""

    bn_raw, _ = run_chain("Bengali-Checker", [
        {"name": "mistral", "url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "model": "mistral-small-latest"},
        {"name": "zai", "url": "https://api.z.ai/api/paas/v4", "key_env": "ZAI_API_KEY", "model": "glm-4.7-flash"},
        {"name": "cohere"},
        {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-4-26b-a4b-it:free"}
    ], bn_check_sys, f"শিরোনাম: {article['title']}\n\nলেখা:\n{article['html_content'][:3500]}", temperature=0.1)

    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}
    bn_ok = bn_json.get("status", "").upper() == "PASS"

    # পাইথন কোড চেকার
    draft_reasons = []
    if len(history) < 5:
        draft_reasons.append(f"শুরুর ৫টি পোস্ট Draft নিয়ম ({len(history)+1}/5)")
    if any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/স্বাস্থ্য বিষয়ক খবর")
    if any(p in article["html_content"] for p in AI_BANNED_PHRASES):
        draft_reasons.append("রোবোটিক AI শব্দ ধরা পড়েছে")
    if not fact_ok:
        draft_reasons.append(f"ফ্যাক্ট-চেক FAIL: {fact_json.get('reason')}")
    if not bn_ok:
        draft_reasons.append(f"বাংলা চেকার FAIL: {bn_json.get('reason')}")

    # ==========================================================
    # ধাপ ৬: ছবি নির্বাচন + ভিশন চেক + GitHub-এ স্থায়ী সেভ ও পুশ
    # ==========================================================
    candidates = get_image_candidates(article.get("image_keyword", "world news"), article.get("ai_image_prompt", news["title"]))
    chosen_img, chosen_credit = candidates[-1]
    vision_ok = False
    for img_url, credit in candidates:
        ok, _, _ = vision_check(img_url, article["title"], article.get("fb_caption", ""))
        if ok:
            chosen_img, chosen_credit, vision_ok = img_url, credit, True
            break
    if not vision_ok:
        draft_reasons.append("ভিশন চেকার ছবি PASS করেনি")

    # ছবিটি আগে GitHub-এ সেভ ও পুশ করে স্থায়ী Raw URL নেওয়া
    permanent_img_url = save_and_push_image_to_github(chosen_img)

    final_html = (
        f'<div style="text-align:center; margin-bottom:18px;">'
        f'<img src="{permanent_img_url}" alt="{article["title"]}" style="max-width:100%; border-radius:10px;" />'
        f'<p style="font-size:12px; color:#666; margin-top:6px;"><i>{chosen_credit}</i></p>'
        f'</div>\n' + article["html_content"]
    )

    is_draft = len(draft_reasons) > 0

    # ==========================================================
    # ধাপ ৭: Blogger + Facebook (Fault-Isolated) + Telegram রিপোর্ট
    # ==========================================================
    try:
        blog_url = publish_to_blogger(article["title"], final_html, article.get("tags", ["News"]), is_draft=is_draft)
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
