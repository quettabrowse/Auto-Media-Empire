import os
import re
import json
import time
import html
import random
from datetime import datetime, timezone, timedelta
import requests
from ai_engine import (
    run_chain,
    extract_json,
    get_full_trace,
    log_trace,
    gemini_live_search,
    tavily_search,
    vision_pick_hybrid,
    vision_check_bytes,
)
from media_engine import (
    fetch_candidate_news,
    fetch_article_text,
    fetch_google_news_rss,
    fetch_nasa_candidates,
    fetch_wikimedia_candidates,
    fetch_openverse_candidates,
    fetch_pixabay_candidates,
    build_image_grid,
    generate_cloudflare_image,
    style_blog_image_16_9,
    create_social_news_card,
    create_story_news_card,
    fetch_nocopyright_music,
    create_story_video_mp4,
    upload_image_permanent,
)

HISTORY_FILE = "posted_history.json"
SENSITIVE_WORDS = []

# স্তর ১ -> স্তর ২ -> স্তর ৩ সর্বশেষ শক্তিশালী API চেইন (Gemini Neon/Helium + NVIDIA 40 RPM)
WRITER_CHAIN = [
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "moonshotai/kimi-k2.5-pro", "json_mode": False},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
    {"name": "gonka", "url": "https://hakyaufqsgbvgxxxluj.supabase.co/functions/v1/gonka", "key_env": "GONKA_API_KEY", "model": "zai-org/GLM-4.5-Flash", "json_mode": False},
    {"name": "mistral", "url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "model": "mistral-large-latest", "json_mode": True},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "json_mode": False},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "z-ai/glm-4.5-air:free", "json_mode": False},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-3-27b-it:free", "json_mode": False},
    {"name": "anyapi", "url": "https://api.anyapi.ai/v1", "key_env": "ANYAPI_API_KEY", "model": "google/gemini-3.6-flash", "json_mode": False},
    {"name": "cloudflare"},
    {"name": "meganova", "url": "https://api.meganova.ai/v1", "key_env": "MEGANOVA_API_KEY", "model": "meganova-ai/manta-flash-1.0", "json_mode": False},
]

RESEARCH_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
    {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"},
]

DEEP_RESEARCH_CHAIN = [
    {"name": "cohere"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "gemini"},
]

FACT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cohere"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
    {"name": "cloudflare"},
]

SOLVER_JUDGE_CHAIN = [
    {"name": "cohere"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
]

BENGALI_CHECK_CHAIN = [
    {"name": "cohere"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
]

ARTICLE_STYLES = [
    {
        "name": "Storytelling Explainer",
        "best_for": "মহাকাশ, বিজ্ঞান, গবেষণা বা নতুন কোনো আবিষ্কার",
        "guide": (
            "স্টাইল ১ (গল্পের মতো সহজ ব্যাখ্যা): কোনো নীল সামারি-বক্স বা বুলেট পয়েন্ট ব্যবহার করবে না। "
            "যেন একজন অভিজ্ঞ বন্ধু গল্পের ছলে কঠিন বিষয়কে একদম জলের মতো সহজ ভাষায় বুঝিয়ে দিচ্ছেন। "
            "শুধু ঝরঝরে ছোট প্যারাগ্রাফ, ২-৩টি সহজ সাব-হেডিং এবং শেষে থাকলে ১টি দারুণ কোটেশন দেবে।"
        ),
    },
    {
        "name": "Q&A Explainer",
        "best_for": "নতুন AI টুল, অ্যাপ, ফিচার বা কঠিন টেকনোলজি",
        "guide": (
            "স্টাইল ২ (সহজ প্রশ্ন ও সোজা উত্তর): কোনো নীল সামারি-বক্স বা কোটেশন বক্স দেবে না। "
            "সাধারণ মানুষের মনে যে ৩-৪টি দারুণ প্রশ্ন জাগে (যেমন: 'আসলে কী ঘটেছে?', 'এটি কীভাবে কাজ করে?', 'আমাদের ওপর এর প্রভাব কী?'), "
            "সেগুলোকেই সাব-হেডিং বানিয়ে একদম সহজ ও স্পষ্ট উত্তর লিখবে।"
        ),
    },
    {
        "name": "Data & Fact Brief",
        "best_for": "বড় রিপোর্ট, সমীক্ষা, জরিপ, ফান্ডিং ও সংখ্যার খবর",
        "guide": (
            "স্টাইল ৩ (তথ্য ও পরিসংখ্যান): প্রথমে ১ প্যারায় আসল খবর বলে, তারপর ১টি নীল সামারি-বক্স "
            "(<div style='background:#f0f7ff; border-left:4px solid #0f4c81; padding:14px 16px; border-radius:6px; margin:20px 0;'>...</div>) "
            "দিয়ে ২-৩টি মূল পরিসংখ্যান বুলেট পয়েন্টে দেখাও। এরপর সহজ ভাষায় বিস্তারিত ব্যাখ্যা করবে।"
        ),
    },
    {
        "name": "Impact & Reality Check",
        "best_for": "আইন, নিরাপত্তা, চাকরি, স্বাস্থ্য, পড়াশোনা বা সাধারণ মানুষের ওপর প্রভাব",
        "guide": (
            "স্টাইল ৪ (ভালো-মন্দ ও বাস্তব বিশ্লেষণ): কোনো নীল সামারি-বক্স দেবে না। "
            "এই নতুন প্রযুক্তি বা ঘোষণা ভালো দিক, বাস্তব ঝুঁকি ও চ্যালেঞ্জ কী—তা সহজ ও প্রাসঙ্গিক উদাহরণসহ সাব-হেডিং দিয়ে স্বাভাবিক প্যারাগ্রাফে ব্যাখ্যা করবে।"
        ),
    },
    {
        "name": "Clean & Crisp News",
        "best_for": "অফিশিয়াল লঞ্চ, দ্রুত বা ব্রেকিং টেক-নিউজ",
        "guide": (
            "স্টাইল ৫ (সরাসরি ও ঝকঝকে ব্রেকিং রিপোর্ট): কোনো সামারি-বক্স, কোটেশন বক্স বা বুলেট লিস্ট ছাড়াই। "
            "প্রথম লাইনেই মূল চমক দিয়ে শুরু করবে এবং ২-৩টি পরিষ্কার সাব-হেডিং ও ছোট ছোট প্যারাগ্রাফে একদম প্রফেশনাল খবরের কাগজের মতো লিখবে।"
        ),
    },
]


def get_india_datetime():
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist).strftime("%d %B %Y, %I:%M %p IST")


def clean_bengali_title(title):
    if not title:
        return ""
    title = re.sub(
        r"\s*[—–\-|:]\s*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired|ScienceDaily|MIT|Reuters|AP)[—–\-|]*$",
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


def pick_best_viral_news(candidates, history):
    if not candidates:
        return None
    recent_list = [
        f"- {h.get('title', '')} | {h.get('bn_title', '')}"
        for h in history[-15:]
        if h.get("title") or h.get("bn_title")
    ]
    recent_block = "\n".join(recent_list) if recent_list else "(none)"
    lines = [f"{i+1}. [{c['source_name']}] {c['title']}" for i, c in enumerate(candidates)]
    sys_p = (
        "You are the Chief Editor of an Indian Bengali Science & Tech news portal. "
        "CRITICAL: Compare candidates against the ALREADY POSTED list. "
        "NEVER pick a story about the SAME event, ruling, fine, product launch, or study as ANY item in ALREADY POSTED, "
        "even if the wording or news outlet is completely different (e.g., Wired vs The Hindu covering the same fine). "
        "From the remaining fresh candidates, pick the SINGLE most interesting, curious, viral-worthy story for Indian readers. "
        "If ALL candidates are duplicates of ALREADY POSTED, return pick: 0. "
        'Reply ONLY in JSON: {"pick": 1, "reason": "short reason"}'
    )
    user_p = f"ALREADY POSTED (last 15):\n{recent_block}\n\nNEW CANDIDATES:\n" + "\n".join(lines)
    raw, _ = run_chain("Viral-Picker", RESEARCH_CHAIN, sys_p, user_p, temperature=0.1, require_json=True)
    res = extract_json(raw)
    if res:
        pick_num = int(res.get("pick", 0))
        if pick_num == 0:
            log_trace("Viral-Picker", "Dedupe", "⏭️ Skipped", res.get("reason", "All duplicates")[:45])
            return None
        idx = pick_num - 1
        if 0 <= idx < len(candidates):
            log_trace("Viral-Picker", "Selected", "✅ OK", f"#{pick_num} {candidates[idx]['title'][:42]}")
            return candidates[idx]
    return candidates[0]


def choose_best_style_ai(title, content_preview, history, custom_instructions=""):
    if custom_instructions:
        style = {
            "name": "Custom (Editor Override)",
            "guide": f"সম্পাদক বিশেষ ফরম্যাট/লেআউট নির্দেশনা দিয়েছেন, তার নিচে প্রদত্ত শর্ত অনুসরণ করবে: {custom_instructions}",
        }
        log_trace("Style-Engine", "Editor Custom", "🎨 Override")
        return style

    last_styles = [h.get("style") for h in history if h.get("style")][-2:]
    allowed = [s for s in ARTICLE_STYLES if s["name"] not in last_styles] or list(ARTICLE_STYLES)
    opts = "\n".join(f"{i+1}. {s['name']} - সেরা: {s['best_for']}" for i, s in enumerate(allowed))
    sys_p = (
        "You are an expert Bengali magazine editor. "
        "Choose the SINGLE best article structure/style for the news story so complex facts become crystal clear to readers. "
        'Reply ONLY in JSON: {"pick": 1, "reason": "short reason"}'
    )
    user_p = f"Headline: {title}\nSummary: {content_preview[:800]}\n\nAvailable Styles (last 2 already excluded):\n{opts}"
    raw, _ = run_chain("Style-AI", RESEARCH_CHAIN, sys_p, user_p, temperature=0.2, require_json=True)
    res = extract_json(raw)
    if res:
        idx = int(res.get("pick", 1)) - 1
        if 0 <= idx < len(allowed):
            log_trace("Style-Engine", allowed[idx]["name"], "🎨 AI Picked", res.get("reason", "")[:35])
            return allowed[idx]
    fallback = random.choice(allowed)
    log_trace("Style-Engine", fallback["name"], "🎨 Selected")
    return fallback


def build_writer_sys(current_ist, chosen_style, custom_title="", custom_instructions=""):
    override_block = ""
    if custom_title or custom_instructions:
        override_block = f"""
🚨 সম্পাদকের সর্বোচ্চ নির্দেশ (SUPREME OVERRIDE - সবকিছুর ওপরে এটিই প্রাধান্য):
- নিচের যেকোনো ডিফল্ট নিয়মের (স্টাইল, দৈর্ঘ্য, বক্স, লিস্ট, টোন, ফরম্যাট) সাথে সম্পাদকের নির্দেশনার কোনো বিরোধ হলে, ডিফল্ট নিয়ম বাদ দিয়ে সম্পাদকের নির্দেশনাই মানবে।
{f"- সম্পাদকের নির্দিষ্ট শিরোনাম (হুবহু এটিই রাখবে): {custom_title}" if custom_title else ""}
{f"- সম্পাদকের বিশেষ নির্দেশনা: {custom_instructions}" if custom_instructions else ""}
"""

    return f"""তুমি একজন অভিজ্ঞ, এক-নম্বর ভারতীয় বাঙালি বিজ্ঞান ও প্রযুক্তি সাংবাদিক।
বর্তমান তারিখ ও সময় (ভারতীয় সময়): {current_ist}
{override_block}
তোমার লেখার মূল উদ্দেশ্য: জটিল ও গভীর বিজ্ঞান বা প্রযুক্তির খবরকে একদম জলের মতো সহজ ভারতীয় বাংলায় মানুষের বোধগম্য করে তোলা।
- লেখা শুরু করার আগে বিষয়টি খুব নিখুঁত করে ভাবো এবং পরে পুরো বিষয়টি নিজে পরিষ্কারভাবে বুঝে নাও, তারপর একদম গুছিয়ে ও সহজ ভাষায় লেখো।

আজকের লেখার স্টাইল:
{chosen_style['guide']}

শিরোনাম (Title) লেখার কড়া ও অবিশ্বাস্য ফর্মুলা (যদি সম্পাদক আলাদা শিরোনাম না দেন):
- মূল ইংরেজি RSS শিরোনাম হুবহু অনুবাদ না করে পুরো খবরটি বুঝে একদম নতুন, কৌতূহলকর ও চোখে পড়ার মতো বাংলা শিরোনাম বানাও।
- পাঠকের মনে কৌতূহল (Curiosity Hook) তৈরি করো যেন মানুষ ড্রপ না করে ক্লিক করতে বাধ্য হয়।
- ১০০% পরিষ্কার অর্থ: শিরোনামের দুটি অংশের মধ্যে যেন একদম স্পষ্ট সম্পর্ক থাকে—না পড়েই ১ সেকেন্ডে পুরো বিষয়টা বোঝা যায়।
- দৈর্ঘ্য ৮ থেকে ১৪ শব্দের মধ্যে, সহজ রোজকার ভারতীয় বাংলা। কোনো কঠিন বাংলা ('গবেষণাগার', 'অতল জলে') বা মিডিয়া ব্র্যান্ডের নাম লিখবে না।

মূল নিয়মাবলি (সম্পাদকের নির্দেশনা না থাকলে এগুলো মানবে):
১. সত্যতা, সাল ও ভারতীয় প্রেক্ষাপট:
   - কেবল Verified Facts থেকেই সব তথ্য লিখবে। কোনো মিথ্যা তথ্য বানিয়ে লিখবে না।
   - আজকের তারিখ ({current_ist}) মাথায় রাখো—এর আগের কোনো সালের রিপোর্ট বা সমীক্ষা থাকলে কখনোই 'চলতি সাল' লিখবে না।
   - মুদ্রার হিসাব দেওয়ার সময় অবশ্যই ভারতীয় মুদ্রা (টাকা বা রুপি) ব্যবহার করবে—কখনোই 'বাংলাদেশি মুদ্রা' লিখবে না।
   - শুধুমাত্র যে খবরের সাথে ভারতের সরাসরি সম্পর্ক আছে, সেখানেই ভারতের কথা স্বাভাবিকভাবে লেখো।
২. ১০০% মানুষের মতো লেখার নিয়ম (AI-ছোঁয়া নিষিদ্ধ):
   - নিষিদ্ধ শব্দ/বাক্য: "ভবিষ্যতের নতুন দিগন্ত", "নতুন যুগের সূচনা", "বৈপ্লবিক পরিবর্তন", "অভূতপূর্ব সাফল্য", "পরিশেষে বলা যায়"।
   - প্রথম লাইনেই কোনো ভূমিকা না দিয়ে সরাসরি মূল খবর ও চমক দিয়ে শুরু করবে (এতে গুগলের Search Description আরও দারুণ হবে)।
   - বাংলায় ছন্দ বৈচিত্র্য রাখবে: বড় বাক্যের সাথে সাথে ১-২ লাইনের ছোট বাক্য ব্যবহার করবে।
   - কঠিন কোনো ইংরেজি টেকনিক্যাল শব্দ এলে 'বাংলা (English)' ফরম্যাটে লিখে পাশে রোজকার জীবনের উদাহরণ দিয়ে সহজ করে বুঝিয়ে দেবে।
   - লেখার শেষে 'উপসংহার' দিয়ে শেষ করবে না; খবর যেখানে শেষ, লেখাও সেখানেই স্বাভাবিকভাবে শেষ হবে।
৩. লেখার দৈর্ঘ্য ও HTML ডিজাইন:
   - লেখাটি বিস্তারিত (৬০০ থেকে ৮৫০ শব্দ) এবং ছোট ছোট প্যারাগ্রাফে ভাগ করা হবে।
   - HTML-এর ভেতর সবসময় সিঙ্গেল কোটেশন (') ব্যবহার করবে, কখনোই ডাবল কোটেশন (") নয়।
   - সাব-হেডিং: <h2 style='color:#0f4c81; border-bottom:2px solid #e0eef5; padding-bottom:5px; margin-top:24px; font-size:20px;'>...</h2>
   - কোটেশন (যদি স্টাইলে থাকে): <blockquote style='border-left:4px solid #0f4c81; padding:10px 16px; background:#f8fafc; font-style:italic; margin:18px 0;'>...</blockquote>
   - শেষে পাঠকের মতামত নেওয়ার বক্স: <div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:22px;'>...</div>
   - কখনোই <h1> ট্যাগ দেবে না।
৪. সরাসরি নিচের হুবহু বৈধ JSON ফরম্যাটেই উত্তর দাও:
{{
  "title": "সহজ, কৌতূহল-জাগানো ও ক্লিকেবল ভারতীয় বাংলা শিরোনাম",
  "seo_slug": "3-to-5-short-english-words-with-hyphens-for-url-permalink",
  "search_description": "১৩০ থেকে ১৫৫ অক্ষরের মধ্যে নিখুঁত ও ক্লিকেবল বাংলা SEO Search Description",
  "category": "যেকোনো একটি বেছে নাও: 'AI নিউজ', 'মহাকাশ ও বিজ্ঞান', 'ভারতের বিশ্বজয়', 'টেকনোলজি'",
  "image_alt": "ছবির জন্য SEO-বান্ধব দারুণ বাংলা বর্ণনা (৬-১২ শব্দ)",
  "image_caption": "ছবির নিচে দেখানোর জন্য ১ লাইনের ছোট বাংলা ক্যাপশন",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (সব HTML অ্যাট্রিবিউটে সিঙ্গেল কোটেশন ' ব্যবহার করে)",
  "fb_caption": "ফেসবুক ও ইনস্টাগ্রামের জন্য আকর্ষণীয় বাংলা ক্যাপশন: প্রথমে ১ লাইনের চমক, এরপর ৩টি ছোট বুলেট পয়েন্টে মূল খবর, শেষে পাঠকের মতামত চেয়ে প্রশ্ন",
  "image_keyword": "2 to 4 exact English keywords for real photo search (include exact product/brand name like Tesla Cybercab or ISRO rocket)",
  "ai_image_prompt": "Detailed realistic 35mm editorial photo description in English without any text, letters, numbers, or logos",
  "music_mood": "2 to 3 English words for no-copyright background music mood (e.g. ambient technology, space cinematic, upbeat modern)",
  "tags": ["AI নিউজ"]
}}"""

def human_polish_editor(article, custom_title="", custom_instructions=""):
    override_note = ""
    if custom_instructions or custom_title:
        override_note = (
            "সর্বোচ্চ নিয়ম: সম্পাদকের নির্দেশনা/শিরোনাম কোনোভাবেই বদলাবে না বা মুছবে না!\n"
            f"নির্দিষ্ট শিরোনাম: {custom_title}\nবিশেষ নির্দেশনা: {custom_instructions}\n"
        )
    polish_sys = f"""তুমি একজন অভিজ্ঞ ভারতীয় বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি পড়ে এর ভাষা আরও সহজ, স্বাভাবিক ও মানুষের মতো করো।
{override_note}- কোনো আসল তথ্য, সংখ্যা, তারিখ, নাম, seo_slug, search_description বা HTML ডিজাইন বদলাবে না।
- শিরোনাম বা লেখায় কোনো কঠিন বঙ্গানুবাদ বা AI-এর মতো রোবটিক শব্দ থাকলে তা মুছে সবার চেনা সহজ ভারতীয় বাংলা করে দাও।
- কোথাও 'বাংলাদেশি মুদ্রা' থাকলে তা ভারতীয় মুদ্রা করে দাও এবং কোনো কোটেশন ইংরেজিতে থাকলে বাংলায় অনুবাদ করে দাও।
- HTML অ্যাট্রিবিউটে সবসময় সিঙ্গেল কোটেশন ' রাখবে।
সরাসরি আগের মতোই হুবহু বৈধ JSON ফরম্যাটেই উত্তর দাও।"""
    raw, _ = run_chain(
        "Human-Polish",
        [
            {"name": "gemini"},
            {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-v1-120b-a12b", "json_mode": False},
            {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
        ],
        polish_sys,
        json.dumps(article, ensure_ascii=False),
        temperature=0.35,
        require_json=True,
        min_html_len=600 if custom_instructions else 900,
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


def build_related_posts_html(history, current_category="", current_tags=None):
    valid = [h for h in reversed(history) if h.get("blog_url") and h.get("bn_title")]
    if not valid:
        return ""
    same_cat = [h for h in valid if current_category and h.get("category") == current_category]
    picked = same_cat[:2]
    if len(picked) < 2:
        for h in valid:
            if h not in picked:
                picked.append(h)
                if len(picked) == 2:
                    break
    lis = "".join(
        f"<li style='margin-bottom:6px;'><a href='{h['blog_url']}' style='color:#0f4c81; text-decoration:none; font-weight:600;'>{html.escape(h['bn_title'])}</a></li>"
        for h in picked
    )
    return (
        "<div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:20px;'>"
        "<strong style='color:#0f4c81; font-size:15px;'>আরও পড়ুন:</strong>"
        f"<ul style='margin:8px 0 0 18px; padding:0;'>{lis}</ul>"
        "</div>\n"
    )


def build_json_ld_schema(title, img_url, current_ist, description=""):
    schema = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": title,
        "description": description or title,
        "image": [img_url] if img_url else [],
        "datePublished": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": {"@type": "Organization", "name": "The Daily Insight"},
        "publisher": {"@type": "Organization", "name": "The Daily Insight"},
    }
    return f"<script type='application/ld+json'>{json.dumps(schema, ensure_ascii=False)}</script>\n"


def clean_seo_slug(slug_raw):
    if not slug_raw:
        return ""
    slug = re.sub(r"[^a-zA-Z0-9\s\-]", "", str(slug_raw)).strip().lower()
    words = [w for w in re.split(r"[\s\-]+", slug) if w][:6]
    return " ".join(words)


def publish_to_blogger(title, html_content, tags, is_draft=False, seo_slug=""):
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

    # ২-স্টেপ Custom Permalink ট্রিক (আগে ইংরেজি Slug দিয়ে পাবলিশ, ১ সেকেন্ড পর বাংলা শিরোনাম PATCH)
    clean_slug = clean_seo_slug(seo_slug)
    use_slug_trick = bool(clean_slug) and not is_draft
    initial_title = clean_slug if use_slug_trick else title

    payload = {"kind": "blogger#post", "title": initial_title, "content": html_content, "labels": tags[:4]}
    r = requests.post(url, headers=headers, json=payload, timeout=30)
    if r.status_code in (200, 201):
        post_data = r.json()
        post_id = post_data.get("id")
        post_url = post_data.get("url", "Draft Saved (Blogger Dashboard)")

        if use_slug_trick and post_id:
            time.sleep(1.5)
            patch_url = f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/{post_id}"
            pr = requests.patch(patch_url, headers=headers, json={"title": title}, timeout=25)
            if pr.status_code == 200:
                log_trace("Blogger-SEO", "Custom-Permalink", "✅ OK", clean_slug.replace(" ", "-"))
            else:
                log_trace("Blogger-SEO", "Title-Patch", "⚠️ Warn", f"HTTP {pr.status_code}")

        return post_url
    raise Exception(f"Blogger HTTP {r.status_code}: {r.text[:120]}")


def _upload_fb_video_story(page_id, token, video_path):
    try:
        file_size = os.path.getsize(video_path)
        s_res = requests.post(
            f"https://graph.facebook.com/v21.0/{page_id}/video_stories",
            data={"upload_phase": "start", "access_token": token},
            timeout=25,
        ).json()
        video_id = s_res.get("video_id")
        upload_url = s_res.get("upload_url")
        if not video_id or not upload_url:
            return False

        with open(video_path, "rb") as vf:
            u_res = requests.post(
                upload_url,
                headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(file_size)},
                data=vf.read(),
                timeout=60,
            )
        if u_res.status_code not in (200, 201):
            return False

        f_res = requests.post(
            f"https://graph.facebook.com/v21.0/{page_id}/video_stories",
            data={"upload_phase": "finish", "video_id": video_id, "access_token": token},
            timeout=30,
        ).json()
        return bool(f_res.get("success") or f_res.get("post_id"))
    except Exception:
        return False


def publish_to_facebook(feed_img_url, story_img_url, caption, blog_link, story_video_path=None):
    page_id = os.getenv("FB_PAGE_ID")
    token = os.getenv("FB_PAGE_ACCESS_TOKEN")
    if not page_id or not token or not feed_img_url:
        return "Skipped (No FB Keys/Image)"

    r = requests.post(
        f"https://graph.facebook.com/v21.0/{page_id}/photos",
        data={"url": feed_img_url, "message": caption, "access_token": token},
        timeout=35,
    ).json()
    post_id = r.get("post_id") or r.get("id")
    if not post_id:
        raise Exception(f"FB Photo Error: {r}")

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

    story_note = "Story OK"
    if story_video_path and os.path.exists(story_video_path):
        if _upload_fb_video_story(page_id, token, story_video_path):
            story_note = "Video-Story OK"
            log_trace("Facebook-Story", "Video-MP4+Music", "✅ OK")
            return f"Success ({post_id} | {comment_note} | {story_note})"
        log_trace("Facebook-Story", "Video-MP4", "⚠️ Fallback", "Using Photo Story")

    st_url = story_img_url or feed_img_url
    try:
        up = requests.post(
            f"https://graph.facebook.com/v21.0/{page_id}/photos",
            data={"url": st_url, "published": "false", "access_token": token},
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

        time.sleep(6)
        p_res = requests.post(
            f"https://graph.facebook.com/v21.0/{ig_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=30,
        ).json()
        if p_res.get("id"):
            return f"Success ({p_res['id']})"
        return f"IG Publish Err: {str(p_res)[:60]}"
    except Exception as e:
        return f"IG Err: {str(e)[:60]}"


def send_telegram_text(message):
    token = os.getenv("TELEGRAM_API_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id or not message:
        return
    max_len = 3600
    parts = [message[i : i + max_len] for i in range(0, len(message), max_len)]
    for idx, part in enumerate(parts):
        prefix = f"<b>(Part {idx+1}/{len(parts)})</b>\n" if len(parts) > 1 else ""
        try:
            requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": chat_id, "text": prefix + part, "parse_mode": "HTML"},
                timeout=15,
            )
            time.sleep(1)
        except Exception as e:
            print(f"[Telegram Error]: {e}")


def send_telegram_photo_report(photo_url, short_caption, trace_text):
    token = os.getenv("TELEGRAM_API_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return

    sent_photo = False
    if photo_url:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": chat_id, "photo": photo_url, "caption": short_caption[:1000], "parse_mode": "HTML"},
                timeout=20,
            )
            if r.status_code == 200:
                sent_photo = True
        except Exception:
            pass

    if not sent_photo:
        send_telegram_text(short_caption)

    if trace_text:
        chunk_size = 3300
        chunks = [trace_text[i : i + chunk_size] for i in range(0, len(trace_text), chunk_size)]
        for i, ch in enumerate(chunks):
            hdr = f"📊 <b>AI Execution Trace ({i+1}/{len(chunks)}):</b>\n"
            send_telegram_text(f"{hdr}<pre>{html.escape(ch)}</pre>")

def run_checkers(source_facts, article, current_ist, custom_instructions=""):
    fact_sys = (
        f"Today's exact date in India is {current_ist}.\n"
        "You understand both Bengali and English fluently. Compare the Bengali Article directly against the English Source Facts.\n"
        "NOTE: Accurate currency conversions to Indian Rupees (Lakh/Crore INR, e.g., $3M USD = 25 Crore INR) are CORRECT.\n"
        "IGNORE creative title phrasing, custom layout/style, and minor spelling differences.\n"
        "FAIL only if the article is about a completely different invented topic, major fabricated event, wrong number, or wrong year.\n"
        'Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    )
    fact_raw, _ = run_chain(
        "Fact-Checker",
        FACT_CHECK_CHAIN,
        fact_sys,
        f"Source Facts (English):\n{source_facts[:8000]}\n\nArticle (Bengali):\n{article['title']}\n{article['html_content'][:8000]}",
        temperature=0.1,
    )
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    custom_rule = (
        f"বিশেষ নোট: সম্পাদক বিশেষ নির্দেশনা দিয়েছেন ({custom_instructions}), তাই স্টাইল/ফরম্যাটের কারণে কখনোই FAIL দেবে না।\n"
        if custom_instructions
        else ""
    )
    bn_sys = f"""তুমি একজন অভিজ্ঞ ভারতীয় বাঙালি চিফ এডিটর। বাংলা শিরোনাম ও লেখাটি যাচাই করো:
{custom_rule}১. লেখায় বড় বানান ভুল, ভাঙা শব্দ, বাংলাদেশি মুদ্রা বা কঠিন বঙ্গানুবাদ আছে কি না।
২. শিরোনামটি সহজ, কৌতূহল-জাগানো ও খবরের মূল তথ্যের সাথে মিলছে কি না।
৩. ভাষা সহজ, স্বাভাবিক ও নির্ভুল কি না।
সরাসরি নিচের JSON-এ উত্তর দাও:
{{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে কেবল নির্দিষ্ট বানান ভুল বা ভাষার কারণ লেখো"}}"""
    bn_raw, _ = run_chain(
        "Bengali+Title-Checker",
        BENGALI_CHECK_CHAIN,
        bn_sys,
        f"শিরোনাম: {article['title']}\nলেখা:\n{article['html_content'][:12000]}",
        temperature=0.1,
    )
    bn_json = extract_json(bn_raw) or {"status": "PASS", "reason": "OK"}

    fact_issues, style_issues = [], []
    if fact_json.get("status", "").upper() != "PASS":
        fact_issues.append(f"তথ্যগত ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        style_issues.append(f"ভাষা/টাইটেল দোষ: {bn_json.get('reason')}")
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
        f"Objections: {fact_issues}\n\nLive Web Verification:\n{live_proof[:3000]}\n\n"
        f"Source Facts:\n{source_facts[:3500]}\n\nArticle:\n{article['title']}\n{article['html_content'][:3500]}"
    )
    raw, _ = run_chain("Solver-Judge", SOLVER_JUDGE_CHAIN, judge_sys, user_p, temperature=0.1)
    res = extract_json(raw)
    if res and res.get("decision", "").upper() == "OVERRIDE":
        log_trace("Solver-Judge", "Verified Live", "✅ OVERRIDE", res.get("reason", "")[:45])
        return True
    return False


def find_best_images(article, fallback_title):
    kw = article.get("image_keyword", "technology innovation")
    ai_prompt = article.get("ai_image_prompt", fallback_title)
    category = article.get("category", "টেকনোলজি")
    raw_bytes = None
    chosen_credit = ""

    # Step 1: Real Photos (NASA + Wikimedia Commons + Openverse + Pixabay)
    candidates = []
    space_words = ("nasa", "space", "hubble", "jwst", "webb", "mars", "moon", "galaxy", "star", "planet", "orbit", "telescope", "isro", "rocket")
    if category == "মহাকাশ ও বিজ্ঞান" or any(w in fallback_title.lower() for w in space_words):
        candidates.extend(fetch_nasa_candidates(kw, count=3))

    candidates.extend(fetch_wikimedia_candidates(kw, count=4))
    candidates.extend(fetch_openverse_candidates(kw, count=4))
    if len(candidates) < 10:
        candidates.extend(fetch_pixabay_candidates(kw, count=min(4, 12 - len(candidates))))

    # Step 2: Hybrid Vision (১-৫টি হলে সরাসরি আলাদা ছবি, বেশি হলে প্রতি ৪-৫টি করে গ্রিড)
    if candidates:
        if len(candidates) <= 5:
            direct_imgs = [c["bytes"] for c in candidates]
            best_idx, _, suggested_prompt = vision_pick_hybrid(direct_imgs, article["title"], len(candidates), is_direct=True)
        else:
            grids = []
            chunk_size = 4
            for i in range(0, len(candidates), chunk_size):
                chunk = candidates[i : i + chunk_size]
                g_bytes = build_image_grid(chunk, start_idx=i + 1)
                if g_bytes:
                    grids.append(g_bytes)
            best_idx, _, suggested_prompt = vision_pick_hybrid(grids, article["title"], len(candidates), is_direct=False)

        if 1 <= best_idx <= len(candidates):
            raw_bytes = candidates[best_idx - 1]["bytes"]
            chosen_credit = candidates[best_idx - 1]["credit"]
        elif suggested_prompt:
            ai_prompt = suggested_prompt

    # Step 3: Cloudflare AI Fallback + Smart Vision Check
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

    blog_img_bytes = style_blog_image_16_9(raw_bytes) if raw_bytes else create_social_news_card(None, article["title"], category)
    social_card_bytes = create_social_news_card(raw_bytes, article["title"], category)
    story_card_bytes = create_story_news_card(raw_bytes, article["title"], category)

    blog_img_url = upload_image_permanent(blog_img_bytes, name="blog")
    social_card_url = upload_image_permanent(social_card_bytes, name="social") or blog_img_url
    story_card_url = upload_image_permanent(story_card_bytes, name="story") or social_card_url

    # Step 4: No-Copyright Music + 15s Video Story MP4
    mood = article.get("music_mood", "ambient technology")
    log_trace("Music-AI", "Mood-Picker", "✅ Mood", mood)
    audio_bytes, _ = fetch_nocopyright_music(mood)
    story_video_path = create_story_video_mp4(story_card_bytes, audio_bytes)

    return blog_img_url, social_card_url, story_card_url, story_video_path, chosen_credit


def main():
    current_ist = get_india_datetime()
    log_trace("System-Time", "India (IST)", "🕒 OK", current_ist)

    history = load_history()
    custom_topic = os.getenv("CUSTOM_TOPIC", "").strip()
    custom_title = os.getenv("CUSTOM_TITLE", "").strip()
    custom_instructions = os.getenv("CUSTOM_INSTRUCTIONS", "").strip()
    is_custom = bool(custom_topic or custom_title or custom_instructions)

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
        candidates = fetch_candidate_news(history, max_candidates=10)
        if not candidates:
            send_telegram_text("ℹ️ <b>Auto-Media-Empire:</b> কোনো নতুন খবর পাওয়া যায়নি।")
            return
        picked = pick_best_viral_news(candidates, history)
        if not picked:
            send_telegram_text("⏭️ <b>Auto-Media-Empire:</b> সব প্রার্থী খবরই আগে পোস্ট হয়ে গেছে (ডুপ্লিকেট এড়ানো হলো)।")
            return
        full_text = fetch_article_text(picked["link"])
        live_search_notes = tavily_search(picked["title"], max_results=3)
        news = {
            "title": picked["title"],
            "link": picked["link"],
            "source_name": picked["source_name"],
            "content": full_text if len(full_text) > 250 else picked["summary"],
            "extra_web": fetch_google_news_rss(picked["title"]),
        }
        log_trace("Source", picked["source_name"], "✅ Found", picked["title"][:45])

    res_sys_a = (
        f"Today's exact date in India is {current_ist}. "
        "Extract ONLY verified facts, exact dates, numbers, company/person names, and quotes in 6-8 concise English bullet points. "
        "Cross-verify facts across the main article and Tavily/Google News results."
    )
    res_sys_b = (
        f"Today's exact date in India is {current_ist}. "
        "Provide deep background context, why this technology/news matters, and 1-2 100% technically accurate real-life analogies."
    )
    res_user = (
        f"Headline/Topic: {news['title']}\n\n"
        f"Main Content:\n{news['content'][:5000]}\n\n"
        f"Tavily/Live Web Evidence:\n{live_search_notes[:3000]}\n\n"
        f"Google News RSS:\n{news.get('extra_web', '')[:1500]}"
    )
    notes_a, _ = run_chain("Research-A", RESEARCH_CHAIN, res_sys_a, res_user, temperature=0.2)
    notes_b, _ = run_chain("Research-B", DEEP_RESEARCH_CHAIN, res_sys_b, res_user, temperature=0.3)

    source_facts = (
        f"Original Headline: {news['title']}\n\n"
        f"Tavily/Live Web:\n{live_search_notes[:2500]}\n\n"
        f"Research A (Verified Facts & Numbers):\n{notes_a or ''[:2200]}\n\n"
        f"Research B (Deep Context & Accurate Analogies):\n{notes_b or ''[:2200]}"
    )
    if len(source_facts.strip()) < 150:
        source_facts = f"Original Headline: {news['title']}\n\n{news['content'][:4500]}"

    chosen_style = choose_best_style_ai(news["title"], news["content"], history, custom_instructions)
    writer_sys = build_writer_sys(current_ist, chosen_style, custom_title=custom_title, custom_instructions=custom_instructions)

    writer_raw, writer_prov = run_chain(
        "Writer-Draft1",
        WRITER_CHAIN,
        writer_sys,
        f"Verified Facts:\n{source_facts}",
        temperature=0.72,
        require_json=True,
        min_html_len=600 if custom_instructions else 1100,
    )
    article = extract_json(writer_raw)
    if not article or "title" not in article or "html_content" not in article:
        send_telegram_text(f"❌ <b>Writer Failed!</b>\nবৈধ JSON পাওয়া যায়নি।\n<pre>{html.escape(get_full_trace()[:3000])}</pre>")
        return

    article["title"] = custom_title if custom_title else clean_bengali_title(article["title"])
    article = human_polish_editor(article, custom_title=custom_title, custom_instructions=custom_instructions)
    article["title"] = custom_title if custom_title else clean_bengali_title(article["title"])

    fact_issues, style_issues = run_checkers(source_facts, article, current_ist, custom_instructions=custom_instructions)
    if fact_issues and judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic=news["title"], is_custom=is_custom):
        fact_issues = []

    all_issues = fact_issues + style_issues
    if all_issues:
        log_trace("Auto-Rewrite", "Triggered", "🔄 Fixing", "; ".join(all_issues)[:60])
        rewrite_prompt = (
            f"বর্তমান তারিখ (IST): {current_ist}\n"
            f"বর্তমান লেখা:\n{json.dumps(article, ensure_ascii=False)}\n\n"
            f"ভুলগুলো:\n- " + "\n- ".join(all_issues) + "\n\n"
            f"মূল তথ্য:\n{source_facts[:4500]}\n\n"
            "ভুলগুলো ঠিক করে (বিশেষ করে শিরোনামের বানান ভুল থাকলে তা অবশ্যই ঠিক করবে) প্রকৃত ভারতীয় বাংলা, কৌতূহল-জাগানো শিরোনাম ও বৈধ JSON দাও।"
            + (f"\nসর্বোচ্চ নিয়ম (সম্পাদকের নির্দেশনা কোনোভাবেই বাদ দেবে না): {custom_instructions}" if custom_instructions else "")
        )
        fixed_raw, writer_prov = run_chain(
            "Writer-Rewrite",
            WRITER_CHAIN,
            writer_sys,
            rewrite_prompt,
            temperature=0.5,
            require_json=True,
            min_html_len=600 if custom_instructions else 1100,
        )
        fixed_article = extract_json(fixed_raw)
        if fixed_article and "title" in fixed_article and "html_content" in fixed_article:
            article = fixed_article
            article["title"] = custom_title if custom_title else clean_bengali_title(article["title"])
            fact_issues, style_issues = run_checkers(source_facts, article, current_ist, custom_instructions=custom_instructions)
            if fact_issues and judge_fact_dispute(source_facts, article, fact_issues, current_ist, raw_topic=news["title"], is_custom=is_custom):
                fact_issues = []

    draft_reasons = list(fact_issues)
    if not is_custom and SENSITIVE_WORDS and any(w in (news["title"] + article["title"]).lower() for w in SENSITIVE_WORDS):
        draft_reasons.append("সংবেদনশীল/অতি বিতর্কিত বিষয়")

    blog_img_url, social_card_url, story_card_url, story_video_path, chosen_credit = find_best_images(article, news["title"])

    source_name = news.get("source_name", "আন্তর্জাতিক সংবাদমাধ্যম")
    source_link = news.get("link", "")
    if source_link and source_link.startswith("http"):
        source_html = f"<a href='{source_link}' target='_blank' rel='nofollow noopener noreferrer' style='color:#0f4c81;'>{source_name}</a>"
    else:
        source_html = source_name

    credit_suffix = f" | {chosen_credit}" if chosen_credit else ""
    category = article.get("category", "টেকনোলজি")
    related_html = build_related_posts_html(history, current_category=category, current_tags=article.get("tags"))
    search_desc = article.get("search_description", "") or article["title"]
    schema_html = build_json_ld_schema(article["title"], blog_img_url, current_ist, description=search_desc)

    arial_css = (
        "<style>"
        ".tdi-post, .tdi-post * { font-family: Arial, Helvetica, sans-serif !important; }"
        ".tdi-post blockquote { font-size: 15.5px !important; line-height: 1.65 !important; }"
        "</style>\n"
    )

    img_alt = (article.get("image_alt") or article["title"]).replace("'", "")
    img_cap = html.escape(article.get("image_caption", "") or "")
    cap_html = f"<div style='font-size:13px; color:#64748b; margin-top:6px; font-style:italic;'>{img_cap}</div>" if img_cap else ""
    img_block = (
        "<div style='text-align:center; margin-bottom:22px;'>"
        f"<img src='{blog_img_url}' alt='{img_alt}' "
        "style='max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);' />"
        f"{cap_html}</div>\n"
    ) if blog_img_url else ""

    author_box = (
        "<div style='margin-top:22px; padding:12px 15px; background:#f8fafc; border-left:3px solid #0f4c81; border-radius:6px; font-size:13.5px; color:#334155;'>"
        "<strong>✍️ প্রতিবেদন: The Daily Insight বিজ্ঞান ও প্রযুক্তি ডেস্ক</strong><br/>"
        "সহজ ও নির্ভুল বাংলায় বিশ্বজুড়ে ঘটে যাওয়া AI, মহাকাশ, বিজ্ঞান ও প্রযুক্তির নির্ভরযোগ্য বিশ্লেষণ।"
        "</div>\n"
    )

    final_html = (
        f"{schema_html}"
        f"{arial_css}"
        "<div class='tdi-post' style='font-family: Arial, Helvetica, sans-serif !important;'>\n"
        f"{img_block}"
        "<div style='font-size:16px; line-height:1.75; color:#1f2937;'>\n"
        f"{article['html_content']}\n"
        f"{related_html}"
        f"{author_box}"
        "<p style='margin-top:16px; padding-top:12px; border-top:1px solid #e5e7eb; font-size:14px; color:#4b5563;'>"
        f"<strong>তথ্যসূত্র:</strong> {source_html}{credit_suffix}</p>\n"
        "</div>\n"
        "</div>"
    )

    is_draft = len(draft_reasons) > 0
    clean_labels = [category] if category in ("AI নিউজ", "মহাকাশ ও বিজ্ঞান", "ভারতের বিশ্বজয়", "টেকনোলজি") else ["টেকনোলজি"]

    try:
        blog_url = publish_to_blogger(
            article["title"],
            final_html,
            clean_labels,
            is_draft=is_draft,
            seo_slug=article.get("seo_slug", ""),
        )
        log_trace("Blogger", "Publish", "📝 DRAFT" if is_draft else "✅ LIVE")
        history.append({
            "url": news.get("link", ""),
            "title": news["title"],
            "bn_title": article["title"],
            "category": category,
            "style": chosen_style["name"],
            "blog_url": blog_url if not is_draft else "",
            "source": source_name,
        })
        save_history(history)
    except Exception as e:
        log_trace("Blogger", "Publish", "❌ FAIL", str(e)[:40])
        send_telegram_text(f"❌ <b>Blogger Publish Failed!</b>\n<b>Error:</b> {html.escape(str(e))}\n<pre>{html.escape(get_full_trace()[:2800])}</pre>")
        return

    fb_status = "Skipped (Post is Draft)"
    ig_status = "Skipped (Post is Draft)"
    caption = article.get("fb_caption", article["title"])

    if not is_draft:
        try:
            fb_status = publish_to_facebook(social_card_url, story_card_url, caption, blog_url, story_video_path=story_video_path)
            log_trace("Facebook", "Post+Comment+Story", "✅ OK" if fb_status.startswith("Success") else "⚠️ WARN")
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
        log_trace("Social", "Post", "Skipped", "Draft")

    status_badge = "📝 DRAFT" if is_draft else "🚀 LIVE"
    mode_tag = "🎯 Custom" if is_custom else "🤖 Auto"
    reason_block = f"\n⚠️ <b>Draft কারণ:</b> {', '.join(draft_reasons)}" if is_draft else ""

    short_report = (
        f"{status_badge} <b>Auto-Media-Empire ({mode_tag})</b>\n\n"
        f"🕒 <b>সময়:</b> {current_ist}\n"
        f"🎨 <b>স্টাইল:</b> {chosen_style['name']} | <b>ক্যাটাগরি:</b> {category}\n"
        f"📰 <b>শিরোনাম:</b> {article['title']}\n"
        f"✍️ <b>রাইটার:</b> {writer_prov}\n"
        f"🌐 <b>Blogger:</b> {blog_url}\n"
        f"📘 <b>Facebook:</b> {fb_status}\n"
        f"📸 <b>Instagram:</b> {ig_status}"
        f"{reason_block}"
    )
    send_telegram_photo_report(social_card_url, short_report, get_full_trace())
    print("সব কাজ সফলভাবে শেষ হয়েছে!")


if __name__ == "__main__":
    main()
