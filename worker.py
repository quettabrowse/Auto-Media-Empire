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
    vision_pick_from_grid,
    vision_check_bytes,
)
from media_engine import (
    fetch_candidate_news,
    fetch_article_text,
    fetch_google_news_rss,
    fetch_nasa_candidates,
    fetch_pixabay_candidates,
    build_image_grid,
    generate_cloudflare_image,
    style_blog_image_16_9,
    create_social_news_card,
    create_story_news_card,
    upload_image_permanent,
)

HISTORY_FILE = "posted_history.json"
SENSITIVE_WORDS = []

# স্তর ১ -> স্তর ২ -> স্তর ৩: সর্বশেষ পাওয়ারফুল API চেইন (Gemini Helium + NVIDIA 40 RPM)
WRITER_CHAIN = [
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "moonshotai/kimi-k3.1-pro", "json_mode": False},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
    {"name": "gonka", "url": "https://hakyausfqsgbvgxxkluj.supabase.co/functions/v1/gonka", "key_env": "GONKA_API_KEY", "model": "zai-org/GLM-5.3-Flash"},
    {"name": "mistral", "url": "https://api.mistral.ai/v1", "key_env": "MISTRAL_API_KEY", "model": "mistral-large-latest", "json_mode": True},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "z-ai/glm-5.3:free"},
    {"name": "openrouter", "url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "model": "google/gemma-4-31b-it:free"},
    {"name": "anyapi", "url": "https://api.anyapi.ai/v1", "key_env": "ANYAPI_API_KEY", "model": "google/gemini-3.6-flash"},
    {"name": "cloudflare"},
    {"name": "meganova", "url": "https://api.meganova.ai/v1", "key_env": "MEGANOVA_API_KEY", "model": "meganova-ai/manta-flash-1.0"},
]

RESEARCH_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
    {"name": "sambanova", "url": "https://api.sambanova.ai/v1", "key_env": "SAMBANOVA_API_KEY", "model": "gpt-oss-120b"},
    {"name": "cloudflare"},
    {"name": "cohere"},
]

DEEP_RESEARCH_CHAIN = [
    {"name": "cohere"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "gemini"},
]

FACT_CHECK_CHAIN = [
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "cohere"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
    {"name": "cloudflare"},
]

SOLVER_JUDGE_CHAIN = [
    {"name": "cohere"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
]

BENGALI_CHECK_CHAIN = [
    {"name": "cohere"},
    {"name": "groq", "url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    {"name": "gemini"},
    {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
]


ARTICLE_STYLES = [
    {
        "name": "Storytelling Explainer",
        "best_for": "মহাকাশ, বিজ্ঞান, গবেষণা বা নতুন কোনো আবিষ্কার",
        "guide": (
            "স্টাইল ১ (গল্পের মতো সহজ ব্যাখ্যা): কোনো নীল ফ্যাক্ট-বক্স বা বুলেট পয়েন্ট ব্যবহার করবে না। "
            "যেন একজন অভিজ্ঞ বন্ধু গল্প বা নিবন্ধ বলার মতো কঠিন বিষয়কে একদম জলের মতো সহজ ভাষায় বুঝিয়ে দিচ্ছেন। "
            "শুধু ঝরঝরে ছোট প্যারাগ্রাফ, ২-৩টি সহজ সাব-হেডিং এবং সোর্সে থাকলে ১টি মাত্র দারুণ কোটেশন দেবে।"
        ),
    },
    {
        "name": "Q&A Explainer",
        "best_for": "নতুন AI টুল, অ্যাপ, ফিচার বা জটিল টেকনোলজি",
        "guide": (
            "স্টাইল ২ (সহজ প্রশ্ন ও সোজা উত্তর): কোনো নীল ফ্যাক্ট-বক্স বা কোটেশন বক্স দেবে না। "
            "সাধারণ মানুষের মনে যে ৩-৪টি আসল প্রশ্ন জাগে (যেমন: 'আসলে কী ঘটেছে?', 'এটি কীভাবে কাজ করে?', 'আমাদের ওপর এর প্রভাব কী?'), "
            "সেগুলোকেই সাব-হেডিং বানিয়ে একদম সহজ ও স্পষ্ট উত্তর লিখবে।"
        ),
    },
    {
        "name": "Data & Fact Brief",
        "best_for": "বড় রিপোর্ট, সমীক্ষা, জরিমানা, বাজেট বা সংখ্যার খবর",
        "guide": (
            "স্টাইল ৩ (তথ্য ও পরিসংখ্যান): প্রথমে ২ প্যারায় আসল খবর বলো, তারপর ১টি নীল ফ্যাক্ট-বক্স "
            "(<div style='background:#f0f7ff; border-left:4px solid #0f4c81; padding:14px 16px; border-radius:6px; margin:20px 0;'>...</div>) "
            "দিয়ে ৩-৪টি মূল পরিসংখ্যান বুলেট পয়েন্টে দেখাও। এরপর সহজ ভাষায় বিস্তারিত ব্যাখ্যা করবে।"
        ),
    },   
    {
        "name": "Impact & Reality Check",
        "best_for": "আইন, নিরাপত্তা, চাকরি, স্বাস্থ্য, পড়াশোনা বা সাধারণ মানুষের ওপর প্রভাব",
        "guide": (
            "স্টাইল ৪ (ভালো-মন্দ ও বাস্তব বিশ্লেষণ): কোনো নীল ফ্যাক্ট-বক্স দেবে না। "
            "এই নতুন প্রযুক্তি বা ঘটনার ভালো দিক, বাস্তব ঝুঁকি ও চ্যালেঞ্জ কী—তা সহজ ও প্রাসঙ্গিক উদাহরণসহ সাব-হেডিং দিয়ে স্বাভাবিকভাবে ব্যাখ্যা করবে।"
        ),
    },
    {
        "name": "Clean & Crisp News",
        "best_for": "প্রতিদিনের ছোট, দ্রুত বা ব্রেকিং টেক-নিউজ",
        "guide": (
            "স্টাইল ৫ (সোজাসাপ্টা ও ঝকঝকে ব্রেকিং রিপোর্ট): কোনো ফ্যাক্ট-বক্স, কোটেশন বক্স বা বুলেট লিস্ট ছাড়াই "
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
        r"\s*[-–—|:]\s*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired|ScienceDaily|MIT|Reuters|AP)[^-–—|]*$",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(
        r"\s*\([^(]*(?:দ্য হিন্দু|The Hindu|TechCrunch|Verge|Wired)[^)]*\)\s*$",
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
            "guide": f"সম্পাদক বিশেষ ফরম্যাট/লেআউট নির্দেশনা দিয়েছেন, তার নিচে হুবহু তাই অনুসরণ করবে: {custom_instructions}",
        }
        log_trace("Style-Engine", "Editor Custom", "🎨 Override")
        return style

    last_styles = [h.get("style") for h in history if h.get("style")][-2:]
    allowed = [s for s in ARTICLE_STYLES if s["name"] not in last_styles] or list(ARTICLE_STYLES)
    opts = "\n".join(f"{i+1}. {s['name']} — সেরা: {s['best_for']}" for i, s in enumerate(allowed))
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
🚨 সম্পাদকের সর্বোচ্চ নির্দেশ (SUPREME OVERRIDE — সবকিছুর ওপরে এটাই প্রাধান্য):
- নিচের যেকোনো ডিফল্ট নিয়মের (স্টাইল, HTML বক্স, দৈর্ঘ্য, টোন, টেমপ্লেট, বা শিরোনামের ফর্মুলা) সাথে সম্পাদকের নির্দেশনার কোনো বিরোধ হলে, ডিফল্ট নিয়ম বাদ দিয়ে **১০০% সম্পাদকের নির্দেশনাই পালন করবে**।
{f"- সম্পাদকের নির্দিষ্ট শিরোনাম (হুবহু এটাই রাখবে): {custom_title}" if custom_title else ""}
{f"- সম্পাদকের বিশেষ নির্দেশনা: {custom_instructions}" if custom_instructions else ""}
"""

    return f"""তুমি একজন অভিজ্ঞ, এক-নম্বর ভারতীয় বাঙালি বিজ্ঞান ও প্রযুক্তি সাংবাদিক।
বর্তমান তারিখ ও সময় (ভারতীয় সময়): {current_ist}
{override_block}
তোমার লেখার মূল উদ্দেশ্য: জটিল ও গভীর বিজ্ঞান বা প্রযুক্তির খবরকে একদম জলের মতো সহজ ভারতীয় বাংলায় মানুষকে বোঝানো—যেন পড়লে মনে হয় কোনো মানুষ নিজের অভিজ্ঞতা থেকে সহজ করে বুঝিয়ে বলছেন, বিন্দুমাত্র AI-এর ছোঁয়া না থাকে।
- লেখা শুরু করার আগে নিচের সব রিসার্চ নোট ভালো করে পড়ে পুরো বিষয়টা নিজে পরিষ্কারভাবে বুঝে নাও, তারপর একদম গুছিয়ে ও সহজ বাংলায় লেখো।

আজকের লেখার স্টাইল:
{chosen_style['guide']}

শিরোনাম (Title) লেখার কড়া সাইকোলজিক্যাল ফর্মুলা (যদি সম্পাদক আলাদা শিরোনাম না দেন):
- মূল ইংরেজি RSS শিরোনাম হুবহু অনুবাদ না করে পুরো খবরটা বুঝে একদম নতুন, রোমাঞ্চকর ও চমকে দেওয়া বাংলা শিরোনাম বানাও।
- পাঠকের মনের সাথে খেলো (Curiosity Hook): এমন কৌতূহল বা প্রশ্ন তৈরি করো যেন মানুষ স্ক্রল থামিয়ে ক্লিক করতে বাধ্য হয়।
- ১০০% পরিষ্কার লজিক: শিরোনামের দুটি অংশের মধ্যে যেন একদম স্পষ্ট সম্পর্ক থাকে—না পড়েও ১ সেকেন্ডে পুরো বিষয়টা বোঝা যায়।
- দৈর্ঘ্য ৮ থেকে ১৪ শব্দের মধ্যে, সহজ রোজকার ভারতীয় বাংলা। কোনো কঠিন বাগধারা ("পোয়াবারো", "অরণ্যে রোদন") বা মিথ্যা ক্লিকবেট নিষিদ্ধ।

মূল নিয়মাবলি (সম্পাদকের নির্দেশনা না থাকলে এগুলো মানবে):
১. সত্যতা, সময় ও ভারতীয় প্রেক্ষাপট:
   - কেবল Verified Facts থেকেই সব তথ্য লিখবে। কোনো মিথ্যা সংখ্যা বানিয়ে লিখবে না।
   - আজকের তারিখ ({current_ist}) মাথায় রেখো—এর আগের কোনো সালের রিপোর্ট বা সমীক্ষা থাকলে কখনোই 'চলতি সাল' লিখবে না (লিখবে '২০২৫ সালে' বা 'গত বছর')।
   - মুদ্রার হিসাব বোঝাতে হলে অবশ্যই **ভারতীয় মুদ্রা (টাকা বা রুপি)** ব্যবহার করবে—কখনোই 'বাংলাদেশি মুদ্রা' লিখবে না।
   - শুধুমাত্র যে খবরের সাথে ভারতের সরাসরি সম্পর্ক আছে, সেখানেই ভারতের কথা স্বাভাবিকভাবে লেখো; সব পোস্টের শেষে জোর করে 'ভারতের ওপর প্রভাব' বলে আলাদা হেডিং দেবে না।
২. ১০০% মানুষের মতো লেখার নিয়ম (AI-ছোঁয়া নিষিদ্ধ):
   - নিষিদ্ধ শব্দ/বাক্য: "বদলে যাওয়া", "নতুন দিগন্ত খুলে দিয়েছে", "বর্তমান যুগে", "ভবিষ্যতে বলা যায়", "উল্লেখ্য যে", "বৈপ্লবিক পরিবর্তন", "অভূতপূর্ব সাফল্য", "পোয়াবারো"—এগুলো লিখবে না।
   - প্রথম লাইনে কোনো ভূমিকা বা দর্শন নয়—সরাসরি আসল খবর ও চমক দিয়ে শুরু করবে (প্রথম ২ লাইনই গুগলের Meta Description)।
   - বাক্যের ছন্দে বৈচিত্র্য রাখবে: লম্বা বাক্যের সাথে মাঝে ১-২ লাইনের ছোট বাক্য ব্যবহার করবে।
   - কঠিন কোনো ইংরেজি টেকনিক্যাল শব্দ এলে 'বাংলা (English)' ফরম্যাটে লিখে পাশে রোজকার জীবনের উদাহরণ অবশ্যই দেবে—তবে সেই উদাহরণ যেন ১০০% সঠিক, প্রাসঙ্গিক ও আসল প্রযুক্তির সাথে পুরোপুরি মেলে; কখনোই বানানো, ভুল বা বেকার উদাহরণ দেবে না।  
   - কোনো কোটেশন (Quote) থাকলে তা সরাসরি ঝরঝরে বাংলায় অনুবাদ করে দেবে।
   - লেখার শেষে 'উপসংহার' দিয়ে শেষ করবে না; খবর যেভাবে শেষ, লেখাও সেভাবেই স্বাভাবিকভাবে শেষ হবে।
৩. লেখার দৈর্ঘ্য ও HTML ডিজাইন:
   - লেখাটি বিস্তারিত (৬০০ থেকে ৮৫০+ শব্দ) এবং ছোট ছোট প্যারাগ্রাফে ভাগ করা হবে।
   - HTML-এর ভেতর সবসময় সিঙ্গল কোটেশন (') ব্যবহার করবে, কখনোই ডবল কোটেশন (") নয়।
   - সাব-হেডিং: <h2 style='color:#0f4c81; border-bottom:2px solid #e6eef5; padding-bottom:5px; margin-top:24px; font-size:21px;'>...</h2>
   - কোটেশন (যদি স্টাইলে থাকে): <blockquote style='border-left:4px solid #0f4c81; padding:10px 16px; background:#f8fafc; margin:18px 0; font-style:italic; font-size:15.5px; line-height:1.65;'>...</blockquote>
   - শেষে পাঠকদের মতামত নেওয়ার বক্স (যদি সম্পাদক বারণ না করেন):
     <div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:22px; color:#334155;'><strong>আপনার কী মনে হয়?</strong> ... (১টি সহজ প্রশ্ন)</div>
   - কখনোই <h1> ট্যাগ দেবে না।
৪. সরাসরি নিচের হুবহু বৈধ JSON ফরম্যাটে উত্তর দাও:
{{
  "title": "সহজ, কৌতূহল-জাগানো ও ক্লিকেবল ভারতীয় বাংলা শিরোনাম (সোর্সের নাম ও কঠিন বাগধারা ছাড়া)",
  "category": "যেকোনো একটি বেছে নাও: 'AI নিউজ', 'মহাকাশ ও বিজ্ঞান', 'সাইবার নিরাপত্তা', 'টেকনোলজি'",
  "image_alt": "ছবির জন্য SEO-বান্ধব দারুণ বাংলা বর্ণনা (৬-১২ শব্দ)",
  "html_content": "সম্পূর্ণ HTML বাংলা প্রতিবেদন (সব HTML অ্যাট্রিবিউটে সিঙ্গল কোটেশন ' ব্যবহার করে)",
  "fb_caption": "ফেসবুক ও ইনস্টাগ্রামের জন্য আকর্ষণীয় বাংলা ক্যাপশন: শুরুতে ১ লাইনের চমক, এরপর ৩টি ছোট বুলেট পয়েন্টে মূল খবর, শেষে পাঠকদের জন্য ১টি সহজ প্রশ্ন এবং ৪-৫টি প্রাসঙ্গিক হ্যাশট্যাগ (#TheDailyInsight সহ)",
  "image_keyword": "2 to 3 visual English words for stock photo search (avoid brand or model names)",
  "ai_image_prompt": "Detailed realistic editorial photo description in English without any text, letters, numbers, logos, nameplates, close-up of human hands, or text on screens/backgrounds",
  "tags": ["AI নিউজ"]
}}"""


def human_polish_editor(article, custom_title="", custom_instructions=""):
    override_note = ""
    if custom_instructions or custom_title:
        override_note = (
            "সর্বোচ্চ নিয়ম: সম্পাদকের নির্দেশনা/শিরোনাম কোনোভাবেই বদলাবে না বা মুছবে না!\n"
            f"নির্দিষ্ট শিরোনাম: {custom_title}\nবিশেষ নির্দেশনা: {custom_instructions}\n"
        )
    polish_sys = f"""তুমি একজন অভিজ্ঞ ভারতীয় বাঙালি চিফ এডিটর। নিচের বাংলা আর্টিকেলটি পড়ে এর ভাষা আরও সহজ, স্বাভাবিক ও মানুষের মতো করে দাও।
{override_note}- কোনো আসল তথ্য, সংখ্যা, তারিখ, নাম বা HTML ডিজাইন বদলাবে না।
- শিরোনাম বা লেখায় কোনো কঠিন বাগধারা ("পোয়াবারো" ইত্যাদি) বা AI-এর মতো খটমট শব্দ থাকলে তা মুছে সবার চেনা সহজ ভারতীয় বাংলা করে দাও।
- কোথাও 'বাংলাদেশি মুদ্রা' থাকলে তা ভারতীয় মুদ্রা করে দাও এবং কোনো কোটেশন ইংরেজিতে থাকলে বাংলায় অনুবাদ করে দাও।
- HTML অ্যাট্রিবিউটে সবসময় সিঙ্গল কোটেশন ' রাখবে।
সরাসরি আগের মতোই হুবহু বৈধ JSON ফরম্যাটেই উত্তর দাও।"""
    raw, _ = run_chain(
        "Human-Polish",
        [
            {"name": "gemini"},
            {"name": "nvidia", "url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "json_mode": False},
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
        f"<li style='margin-bottom:6px;'><a href='{h['blog_url']}' style='color:#0f4c81; text-decoration:none; font-weight:600;'>{h['bn_title']}</a></li>"
        for h in picked
    )
    return (
        f"<div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-top:20px;'>"
        f"<strong style='color:#0f4c81; font-size:15px;'>আরও পড়ুন:</strong>"
        f"<ul style='margin:8px 0 0 18px; padding:0;'>{lis}</ul>"
        f"</div>\n"
    )


def build_json_ld_schema(title, img_url, current_ist):
    schema = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": title,
        "image": [img_url] if img_url else [],
        "datePublished": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": {"@type": "Organization", "name": "The Daily Insight"},
        "publisher": {"@type": "Organization", "name": "The Daily Insight"},
    }
    return f"<script type='application/ld+json'>{json.dumps(schema, ensure_ascii=False)}</script>\n"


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


def publish_to_facebook(feed_img_url, story_img_url, caption, blog_link):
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
        "NOTE: Accurate currency conversions to Indian Rupees (Lakh/Crore INR, e.g., $3M USD ≈ 25 Crore INR) are CORRECT—do NOT flag them as errors.\n"
        "IGNORE creative title phrasing, custom layout/style, and minor spelling differences.\n"
        "FAIL only if the article is about a completely different invented topic, major fabricated event, wrong number, or harmful lie.\n"
        'Reply ONLY in JSON: {"status": "PASS" or "FAIL", "reason": "short reason"}'
    )
    fact_raw, _ = run_chain(
        "Fact-Checker",
        FACT_CHECK_CHAIN,
        fact_sys,
        f"Source Facts (English):\n{source_facts[:8000]}\n\nArticle (Bengali):\n{article['title']}\n{article['html_content'][:9000]}",
        temperature=0.1,
    )
    fact_json = extract_json(fact_raw) or {"status": "PASS", "reason": "OK"}

    custom_rule = (
        f"\nবিশেষ নোট: সম্পাদক বিশেষ নির্দেশনা দিয়েছেন ({custom_instructions}); তাই স্টাইল/ফরম্যাটের কারণে কখনোই FAIL দেবে না।\n"
        if custom_instructions
        else ""
    )
    bn_sys = f"""তুমি একজন অভিজ্ঞ ভারতীয় বাঙালি চিফ এডিটর। বাংলা শিরোনাম ও লেখাটি যাচাই করো:{custom_rule}
১. কোথাও বাংলা বানান ভুল, ভাঙা শব্দ, বাংলাদেশি মুদ্রা বা কঠিন বাগধারা ("পোয়াবারো" ইত্যাদি) আছে কি না।
২. শিরোনামটি সহজ, কৌতূহল-জাগানো, ক্লিকেবল ও খবরের মূল তথ্যের সাথে মিলছে কি না এবং শিরোনামে কোনো বানান ভুল বা পত্রিকার নাম নেই তো।
৩. ভাষা সহজ, স্বাভাবিক ও নির্ভুল কি না এবং কোনো কোটেশন ইংরেজিতে পড়ে নেই তো।
সরাসরি নিচের JSON-এ উত্তর দাও:
{{"status": "PASS" বা "FAIL", "reason": "যদি FAIL হয় তবে একদম নির্দিষ্ট বানান ভুল বা সমস্যার কারণ লেখো"}}"""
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
        fact_issues.append(f"তথ্যগত ভুল: {fact_json.get('reason')}")
    if bn_json.get("status", "").upper() != "PASS":
        style_issues.append(f"বাংলা/টাইটেল দোষ: {bn_json.get('reason')}")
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

    # Step 1: মহাকাশ/বিজ্ঞান হলে NASA + সাধারণ ছবি = Pixabay গ্রিড
    candidates = []
    space_words = ("nasa", "space", "hubble", "jwst", "webb", "mars", "moon", "galaxy", "star", "planet", "orbit", "telescope")
    if category == "মহাকাশ ও বিজ্ঞান" or any(w in fallback_title.lower() for w in space_words):
        candidates.extend(fetch_nasa_candidates(kw, count=3))
    candidates.extend(fetch_pixabay_candidates(kw, count=6 - len(candidates)))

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

    blog_img_bytes = style_blog_image_16_9(raw_bytes) if raw_bytes else create_social_news_card(None, article["title"], category)
    social_card_bytes = create_social_news_card(raw_bytes, article["title"], category)
    story_card_bytes = create_story_news_card(raw_bytes, article["title"], category)

    blog_img_url = upload_image_permanent(blog_img_bytes, name="blog")
    social_card_url = upload_image_permanent(social_card_bytes, name="social") or blog_img_url
    story_card_url = upload_image_permanent(story_card_bytes, name="story") or social_card_url

    return blog_img_url, social_card_url, story_card_url, chosen_credit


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
        "Provide deep background context, why this technology/news matters, and 1-2 100% technically accurate real-life analogies to explain any complex concept simply (max 5 concise English bullet points)."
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
        f"Research A (Verified Facts & Numbers):\n{(notes_a or '')[:2200]}\n\n"
        f"Research B (Deep Context & Accurate Analogies):\n{(notes_b or '')[:2200]}"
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
            f"মূল তথ্য:\n{source_facts[:4000]}\n\n"
            "ভুলগুলো ঠিক করে (বিশেষ করে শিরোনামের বানান ভুল থাকলে তা অবশ্যই ঠিক করবে) সহজ ভারতীয় বাংলা, কৌতূহল-জাগানো ক্লিকেবল শিরোনাম ও মানুষের মতো স্বাভাবিক রেখে একই বৈধ JSON ফরম্যাটে উত্তর দাও।"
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
        draft_reasons.append("সংবেদনশীল/কড়া বিতর্কিত খবর")

    blog_img_url, social_card_url, story_card_url, chosen_credit = find_best_images(article, news["title"])

    source_name = news.get("source_name", "আন্তর্জাতিক সংবাদমাধ্যম")
    source_link = news.get("link", "")
    if source_link and source_link.startswith("http"):
        source_html = f"<a href='{source_link}' target='_blank' rel='nofollow noopener noreferrer' style='color:#0f4c81; text-decoration:none;'>{source_name}</a>"
    else:
        source_html = source_name

    credit_suffix = f" | {chosen_credit}" if chosen_credit else ""
    category = article.get("category", "টেকনোলজি")
    related_html = build_related_posts_html(history, current_category=category, current_tags=article.get("tags"))
    schema_html = build_json_ld_schema(article["title"], blog_img_url, current_ist)

    arial_css = (
        "<style>"
        ".tdi-post, .tdi-post * { font-family: Arial, Helvetica, sans-serif !important; }"
        ".tdi-post blockquote { font-size: 15.5px !important; line-height: 1.65 !important; }"
        "</style>\n"
    )
    img_alt = (article.get("image_alt") or article["title"]).replace("'", "")
    img_block = (
        f"<div style='text-align:center; margin-bottom:22px;'>"
        f"<img src='{blog_img_url}' alt='{img_alt}' "
        f"style='max-width:100%; border-radius:10px; box-shadow:0 4px 12px rgba(0,0,0,0.08);' />"
        f"</div>\n"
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
        f"<div class='tdi-post' style='font-family: Arial, Helvetica, sans-serif !important;'>\n"
        f"{img_block}"
        f"<div style='font-size:16px; line-height:1.75; color:#1f2937;'>\n"
        f"{article['html_content']}\n"
        f"{related_html}"
        f"{author_box}"
        f"<p style='margin-top:16px; padding-top:12px; border-top:1px solid #e5e7eb; font-size:14px; color:#4b5563;'>"
        f"<strong>তথ্যসূত্র:</strong> {source_html}{credit_suffix}</p>\n"
        f"</div>\n"
        f"</div>"
    )

    is_draft = len(draft_reasons) > 0
    clean_labels = [category] if category in ("AI নিউজ", "মহাকাশ ও বিজ্ঞান", "সাইবার নিরাপত্তা", "টেকনোলজি") else ["টেকনোলজি"]

    try:
        blog_url = publish_to_blogger(article["title"], final_html, clean_labels, is_draft=is_draft)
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
            fb_status = publish_to_facebook(social_card_url, story_card_url, caption, blog_url)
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
    print("সব ধাপ সফলভাবে শেষ হয়েছে!")


if __name__ == "__main__":
    main()
    
