import os
import re
import json
import base64
import requests
from bs4 import BeautifulSoup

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
            cleaned = re.sub(r'[\x00-\x1f]+', ' ', text)
            return json.loads(cleaned, strict=False)
        except Exception:
            return None

def call_gemini(system_prompt, user_prompt, temperature=0.5, use_search=False, require_json=False):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None, "No GEMINI_API_KEY"

    models = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-2.5-flash"]
    gen_config = {"temperature": temperature, "maxOutputTokens": 8192}
    if not use_search and (require_json or "JSON" in system_prompt):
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
            r = requests.post(url, json=payload, timeout=60)
            if r.status_code == 200:
                data = r.json()
                cand = data.get("candidates", [{}])[0]
                parts = cand.get("content", {}).get("parts", [])
                text = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
                if text:
                    if require_json and not extract_json(text):
                        log_trace("Gemini-Try", model, "⚠️ Bad JSON", "Trying next")
                        continue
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

def duckduckgo_search(query, max_results=5):
    try:
        r = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=15
        )
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            results = []
            for res in soup.select(".result")[:max_results]:
                title_el = res.select_one(".result__a")
                snip_el = res.select_one(".result__snippet")
                if title_el:
                    t = title_el.get_text(" ", strip=True)
                    s = snip_el.get_text(" ", strip=True) if snip_el else ""
                    results.append(f"- {t}: {s}")
            if results:
                log_trace("DuckDuckGo-Search", "Free-Web", "✅ OK", f"{len(results)} hits")
                return "\n".join(results)
    except Exception as e:
        log_trace("DuckDuckGo-Search", "Free-Web", "❌ FAIL", str(e)[:35])
    return ""

def gemini_live_search(query, current_ist):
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
    log_trace("Live-Google-Search", "Gemini", "⚠️ Fallback", "Trying DuckDuckGo")
    return duckduckgo_search(query)

def call_openai_compat(url, api_key, model, system_prompt, user_prompt, temperature=0.5, json_mode=False):
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": temperature,
        "max_tokens": 4096
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    r = requests.post(f"{url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=70)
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
        timeout=60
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
        timeout=60
    )
    if r.status_code == 200:
        return r.json()["result"]["response"].strip()
    raise Exception(f"HTTP {r.status_code}")

def run_chain(step_name, chain, system_prompt, user_prompt, temperature=0.5, require_json=False, min_html_len=0):
    for item in chain:
        name = item["name"]
        try:
            if name == "gemini":
                out, prov = call_gemini(system_prompt, user_prompt, temperature=temperature, require_json=require_json)
                if not out:
                    continue
            elif name == "cohere":
                out = call_cohere(system_prompt, user_prompt, temperature=temperature)
                prov = "Cohere/Command-A"
            elif name == "cloudflare":
                out = call_cloudflare(system_prompt, user_prompt)
                prov = "Cloudflare/Llama-3.3"
            else:
                key = None if item.get("keyless") else os.getenv(item.get("key_env", ""))
                if not item.get("keyless") and not key:
                    continue
                use_json_mode = require_json and item.get("json_mode", False)
                out = call_openai_compat(item["url"], key, item["model"], system_prompt, user_prompt, temperature, json_mode=use_json_mode)
                prov = f"{name}/{item['model']}"

            if require_json:
                parsed = extract_json(out)
                if not parsed or (min_html_len > 0 and len(parsed.get("html_content", "")) < min_html_len):
                    log_trace(step_name, prov, "⚠️ Bad/Short JSON", "Trying next")
                    continue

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
        for v_model in ["gemini-4-hydrogen", "gemini-2.5-flash"]:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{v_model}:generateContent?key={api_key}"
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
                        log_trace("Vision", v_model, "✅ PASS", res.get("reason", "")[:50])
                        return True, res.get("reason", ""), "", ""
                    log_trace("Vision", v_model, "⚠️ REJECT", res.get("reason", "")[:50])
                    return False, res.get("reason", ""), "", res.get("better_keyword", "")
    except Exception as e:
        log_trace("Vision", "Gemini-Vision", "❌ ERR", str(e)[:40])
    return True, "Vision skipped", "", ""
            
