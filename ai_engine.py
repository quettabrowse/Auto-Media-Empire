import os
import re
import json
import base64
import requests

TRACE_LOG = []

def log_trace(step, provider, status, detail=""):
    msg = f"[{step}] {provider}: {status}" + (f" ({detail})" if detail else "")
    print(msg)
    TRACE_LOG.append(msg)

def get_trace_summary():
    return "\n".join(TRACE_LOG[-35:])

def extract_json(text):
    if not text:
        return None
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            text = text[start:end + 1]
    try:
        return json.loads(text, strict=False)
    except Exception:
        try:
            # অযাচিত কন্ট্রোল ক্যারেক্টার পরিষ্কার করে আবার চেষ্টা
            cleaned = re.sub(r'[\x00-\x1f]+', ' ', text)
            return json.loads(cleaned, strict=False)
        except Exception:
            return None

def call_gemini(system_prompt, user_prompt, temperature=0.5, use_search=False):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None, "No GEMINI_API_KEY"

    models = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"]
    gen_config = {"temperature": temperature}
    if not use_search and "JSON" in system_prompt:
        gen_config["responseMimeType"] = "application/json"

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config
        }
        if use_search:
            payload["tools"] = [{"google_search": {}}]

        try:
            r = requests.post(url, json=payload, timeout=55)
            if r.status_code == 200:
                data = r.json()
                cand = data.get("candidates", [{}])[0]
                parts = cand.get("content", {}).get("parts", [])
                text = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
                if text:
                    sources = []
                    grounding = cand.get("groundingMetadata", {})
                    for chunk in grounding.get("groundingChunks", []):
                        web = chunk.get("web", {})
                        if web.get("uri") and web.get("title"):
                            sources.append(f"- {web['title']}: {web['uri']}")
                    if use_search and sources:
                        text += "\n\nVerified Live Google Sources:\n" + "\n".join(sources[:5])
                    return text, f"Gemini/{model}"
            else:
                log_trace("Gemini-Try", model, "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace("Gemini-Try", model, "❌ ERR", str(e)[:45])
    return None, "Gemini Failed"

def gemini_live_search(query, current_ist):
    """সরাসরি Gemini API-এর লাইভ Google Search Grounding দিয়ে ২০২৬-এর আসল তথ্য আনা"""
    sys_p = (
        f"Today's exact date in India is {current_ist}. "
        "You are a live news researcher with real-time Google Search access. "
        "Search the web and provide ONLY verified, up-to-date facts, exact dates, numbers, quotes, "
        "and the primary official news source name & URL in clear English bullet points."
    )
    user_p = f"Find the latest verified news and exact facts about: {query}"
    text, prov = call_gemini(sys_p, user_p, temperature=0.1, use_search=True)
    if text:
        log_trace("Live-Google-Search", prov, "✅ OK", f"{len(text)} chars")
        return text
    log_trace("Live-Google-Search", "Gemini", "❌ FAIL", "Fallback to RSS/Web")
    return ""

def call_openai_compat(url, api_key, model, system_prompt, user_prompt, temperature=0.5):
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": temperature
    }
    r = requests.post(f"{url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=55)
    if r.status_code == 200:
        content = r.json()["choices"][0]["message"]["content"]
        if content and content.strip():
            return content.strip()
        raise Exception("Empty response")
    raise Exception(f"HTTP {r.status_code}")

def call_cohere(system_prompt, user_prompt, temperature=0.4):
    api_key = os.getenv("COHERE_API_KEY")
    if not api_key:
        raise Exception("No COHERE_API_KEY")
    r = requests.post(
        "https://api.cohere.com/v2/chat",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": "command-a-03-2025",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": temperature
        },
        timeout=55
    )
    if r.status_code == 200:
        return r.json()["message"]["content"][0]["text"].strip()
    raise Exception(f"HTTP {r.status_code}")

def call_cloudflare(system_prompt, user_prompt):
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        raise Exception("No CF Keys")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={"messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]},
        timeout=55
    )
    if r.status_code == 200:
        return r.json()["result"]["response"].strip()
    raise Exception(f"HTTP {r.status_code}")

def run_chain(step_name, chain, system_prompt, user_prompt, temperature=0.5):
    for item in chain:
        name = item["name"]
        try:
            if name == "gemini":
                out, prov = call_gemini(system_prompt, user_prompt, temperature=temperature)
                if out:
                    log_trace(step_name, prov, "✅ OK")
                    return out, prov
            elif name == "cohere":
                out = call_cohere(system_prompt, user_prompt, temperature=temperature)
                log_trace(step_name, "Cohere/Command-A", "✅ OK")
                return out, "Cohere/Command-A"
            elif name == "cloudflare":
                out = call_cloudflare(system_prompt, user_prompt)
                log_trace(step_name, "Cloudflare/Llama-3.3", "✅ OK")
                return out, "Cloudflare/Llama-3.3"
            else:
                key = None if item.get("keyless") else os.getenv(item.get("key_env", ""))
                if not item.get("keyless") and not key:
                    continue
                out = call_openai_compat(item["url"], key, item["model"], system_prompt, user_prompt, temperature)
                prov = f"{name}/{item['model']}"
                log_trace(step_name, prov, "✅ OK")
                return out, prov
        except Exception as e:
            log_trace(step_name, f"{name}/{item.get('model', '')}", "❌ FAIL", str(e)[:40])
    return None, "All Failed"

def vision_check(image_url, title, caption=""):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return True, "No Vision Key", "", ""
    try:
        img_r = requests.get(image_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if img_r.status_code != 200 or len(img_r.content) < 5000:
            return False, "Image download failed", "", ""
        b64 = base64.b64encode(img_r.content).decode("utf-8")
        mime = img_r.headers.get("Content-Type", "image/jpeg").split(";")[0]

        prompt = (
            f"News Title: {title}\nCaption: {caption}\n"
            "Check if this image is clear, watermark-free, has no gibberish text, and visually matches the news topic. "
            'Reply ONLY in JSON: {"pass": true/false, "reason": "short reason", "better_keyword": "2-3 English search words if false"}'
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": b64}}
                ]
            }],
            "generationConfig": {"responseMimeType": "application/json"}
        }
        r = requests.post(url, json=payload, timeout=30)
        if r.status_code == 200:
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            res = extract_json(txt)
            if res:
                if res.get("pass"):
                    log_trace("Vision", "Gemini-2.5", "✅ PASS", res.get("reason", "")[:50])
                    return True, res.get("reason", ""), "", ""
                log_trace("Vision", "Gemini-2.5", "⚠️ REJECT", res.get("reason", "")[:50])
                return False, res.get("reason", ""), "", res.get("better_keyword", "")
    except Exception as e:
        log_trace("Vision", "Gemini-Vision", "❌ ERR", str(e)[:40])
    return True, "Vision skipped", "", ""
            
