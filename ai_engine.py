import os
import json
import re
import time
import base64
import requests

TRACE_LOGS = []

def log_trace(step, provider, status, detail=""):
    msg = f"[{step}] {provider}: {status}" + (f" ({detail})" if detail else "")
    print(msg)
    TRACE_LOGS.append(msg)

def get_trace_summary():
    return "\n".join(TRACE_LOGS[-32:])

def call_openai_compatible(base_url, api_key, model, system_prompt, user_prompt, step_name, provider_name, max_tokens=3500, temperature=0.7, allow_keyless=False):
    if not api_key and not allow_keyless:
        return None
    time.sleep(1.5)  # Rate Limit (429) কমাতে ছোট্ট বিরতি
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "max_tokens": max_tokens,
        "temperature": temperature
    }
    try:
        r = requests.post(f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=55)
        if r.status_code == 200:
            choices = r.json().get("choices") or []
            if choices:
                content = (choices[0].get("message", {}).get("content") or "").strip()
                if content:
                    log_trace(step_name, f"{provider_name}/{model}", "✅ OK")
                    return content
            log_trace(step_name, f"{provider_name}/{model}", "❌ FAIL", "Empty response")
        else:
            log_trace(step_name, f"{provider_name}/{model}", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace(step_name, f"{provider_name}/{model}", "❌ ERR", str(e)[:45])
    return None

def call_gemini(system_prompt, user_prompt, step_name, temperature=0.75):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None, None
    models = [
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite"
    ]
    for m in models:
        time.sleep(1.5)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature}
        }
        try:
            r = requests.post(url, json=payload, timeout=60)
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                if cands:
                    parts = cands[0].get("content", {}).get("parts") or []
                    if parts:
                        text = (parts[0].get("text") or "").strip()
                        if text:
                            log_trace(step_name, f"Gemini/{m}", "✅ OK")
                            return text, f"Gemini/{m}"
            log_trace(step_name, f"Gemini/{m}", "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace(step_name, f"Gemini/{m}", "❌ ERR", str(e)[:45])
    return None, None

def call_cloudflare_text(system_prompt, user_prompt, step_name, model="@cf/meta/llama-3.3-70b-instruct-fp8-fast"):
    acc_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not acc_id or not token:
        return None
    time.sleep(1.5)
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{model}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=50)
        if r.status_code == 200:
            res = (r.json().get("result", {}).get("response") or "").strip()
            if res:
                log_trace(step_name, "Cloudflare/Llama-3.3", "✅ OK")
                return res
        log_trace(step_name, "Cloudflare/Llama-3.3", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace(step_name, "Cloudflare/Llama-3.3", "❌ ERR", str(e)[:45])
    return None

def call_cohere(system_prompt, user_prompt, step_name):
    api_key = os.getenv("COHERE_API_KEY")
    if not api_key:
        return None
    time.sleep(1.5)
    url = "https://api.cohere.com/v2/chat"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": "command-a-03-2025",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=50)
        if r.status_code == 200:
            content_list = r.json().get("message", {}).get("content") or []
            if content_list:
                text = (content_list[0].get("text") or "").strip()
                if text:
                    log_trace(step_name, "Cohere/Command-A", "✅ OK")
                    return text
        log_trace(step_name, "Cohere/Command-A", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace(step_name, "Cohere/Command-A", "❌ ERR", str(e)[:45])
    return None

def run_chain(step_name, chain, system_prompt, user_prompt, temperature=0.7):
    for p in chain:
        name = p["name"]
        res, exact_name = None, f"{name}/{p.get('model', 'auto')}"
        if name == "gemini":
            res, exact_name = call_gemini(system_prompt, user_prompt, step_name, temperature)
        elif name == "cloudflare":
            res = call_cloudflare_text(system_prompt, user_prompt, step_name, p.get("model", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"))
            exact_name = "Cloudflare/Llama-3.3"
        elif name == "cohere":
            res = call_cohere(system_prompt, user_prompt, step_name)
            exact_name = "Cohere/Command-A"
        else:
            api_key = os.getenv(p["key_env"]) if p.get("key_env") else None
            res = call_openai_compatible(
                p["url"], api_key, p["model"], system_prompt, user_prompt,
                step_name, name, temperature=temperature, allow_keyless=p.get("keyless", False)
            )
        if res:
            return res, exact_name
    return None, "NONE"

def vision_check(image_url, title, caption):
    """স্মার্ট ভিশন সুপার-চেকার: ছবি REJECT করলে নিজেই better_keyword বলে দেয়"""
    prompt = (
        f"Bengali News Title: {title}\nFacebook Caption: {caption}\n"
        "Inspect this image carefully:\n"
        "1. Is it clear, sharp, and free of ugly watermarks or broken/misspelled text?\n"
        "2. Does it genuinely match the news topic?\n"
        "If REJECT, also suggest a much better 2-3 word English stock-photo search keyword.\n"
        'Reply strictly in JSON: {"status": "PASS" or "REJECT", "reason": "short reason", "better_keyword": "2-3 English words if REJECT else empty"}'
    )
    # 1. Gemini Vision
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key and image_url.startswith("http"):
        try:
            img_bytes = requests.get(image_url, timeout=15).content
            b64_img = base64.b64encode(img_bytes).decode("utf-8")
            for m in ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]:
                time.sleep(1.5)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={gemini_key}"
                payload = {
                    "contents": [{
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}
                        ]
                    }]
                }
                r = requests.post(url, json=payload, timeout=40)
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    if cands:
                        raw_txt = cands[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        ans = extract_json(raw_txt)
                        if ans:
                            ok = ans.get("status", "").upper() == "PASS"
                            better_kw = (ans.get("better_keyword") or "").strip()
                            log_trace("Vision", f"Gemini/{m}", "✅ PASS" if ok else "⚠️ REJECT", ans.get("reason", ""))
                            return ok, f"Gemini/{m}", ans.get("reason", ""), better_kw
        except Exception as e:
            log_trace("Vision", "Gemini-Vision", "❌ ERR", str(e)[:40])

    # 2. ব্যাকআপ: Z.ai Vision
    zai_key = os.getenv("ZAI_API_KEY")
    if zai_key and image_url.startswith("http"):
        try:
            time.sleep(1.5)
            headers = {"Authorization": f"Bearer {zai_key}", "Content-Type": "application/json"}
            payload = {
                "model": "glm-4.6v-flash",
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_url}}
                    ]
                }]
            }
            r = requests.post("https://api.z.ai/api/paas/v4/chat/completions", headers=headers, json=payload, timeout=40)
            if r.status_code == 200:
                ans = extract_json(r.json()["choices"][0]["message"]["content"])
                if ans:
                    ok = ans.get("status", "").upper() == "PASS"
                    better_kw = (ans.get("better_keyword") or "").strip()
                    log_trace("Vision", "Z.ai/glm-4.6v-flash", "✅ PASS" if ok else "⚠️ REJECT", ans.get("reason", ""))
                    return ok, "Z.ai Vision", ans.get("reason", ""), better_kw
            log_trace("Vision", "Z.ai/glm-4.6v-flash", "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace("Vision", "Z.ai/glm-4.6v-flash", "❌ ERR", str(e)[:40])

    return False, "None", "Vision AI unavailable", ""

def extract_json(text):
    if not text:
        return None
    cleaned = re.sub(r"```json\s*|```", "", text).strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None
    raw = match.group(0)
    try:
        return json.loads(raw)
    except Exception:
        try:
            fixed = re.sub(r"[\x00-\x1f]+", " ", raw)
            return json.loads(fixed)
        except Exception:
            return None
    
