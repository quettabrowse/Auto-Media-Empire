import os
import re
import json
import base64
import requests
from bs4 import BeautifulSoup

TRACE_LOG = []

GEMINI_MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.5-flash-lite",
]


def log_trace(step, provider, status, detail=""):
    msg = f"[{step}] {provider}: {status}" + (f" ({detail})" if detail else "")
    print(msg)
    TRACE_LOG.append(msg)


def get_full_trace():
    return "\n".join(TRACE_LOG)


def strip_thinking(text):
    if not text:
        return ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def extract_json(text):
    if not text:
        return None
    text = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            text = text[start : end + 1]
    try:
        return json.loads(text, strict=False)
    except Exception:
        try:
            cleaned = re.sub(r"[\x00-\x1f]+", " ", text)
            return json.loads(cleaned, strict=False)
        except Exception:
            return None


def call_gemini(system_prompt, user_prompt, temperature=0.5, use_search=False, require_json=False):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None, "No GEMINI_API_KEY"

    gen_config = {"temperature": temperature, "maxOutputTokens": 8192}
    if not use_search and (require_json or "JSON" in system_prompt):
        gen_config["responseMimeType"] = "application/json"

    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        if use_search:
            payload["tools"] = [{"google_search": {}}]

        try:
            r = requests.post(url, json=payload, timeout=40)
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
                        text += "\n\nVerified Sources:\n" + "\n".join(sources[:5])
                    return text, f"Gemini/{model}"
            else:
                log_trace("Gemini-Try", model, "❌ FAIL", f"HTTP {r.status_code}")
        except Exception as e:
            log_trace("Gemini-Try", model, "❌ ERR", str(e)[:40])

    return None, "All Gemini Failed"


def tavily_search(query, max_results=4):
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return ""
    try:
        r = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
                "include_answer": True,
            },
            timeout=20,
        )
        if r.status_code == 200:
            data = r.json()
            chunks = []
            if data.get("answer"):
                chunks.append(f"Summary: {data['answer']}")
            for res in data.get("results", [])[:max_results]:
                title = res.get("title", "")
                content = res.get("content", "")[:500]
                url = res.get("url", "")
                chunks.append(f"- {title} ({url}): {content}")
            out = "\n".join(chunks)
            if out:
                log_trace("Tavily-Search", "Tavily", "✅ OK", f"{len(out)} chars")
            return out
        else:
            log_trace("Tavily-Search", "Tavily", "❌ FAIL", f"HTTP {r.status_code}")
    except Exception as e:
        log_trace("Tavily-Search", "Tavily", "❌ ERR", str(e)[:35])
    return ""


def duckduckgo_search(query, max_results=5):
    try:
        r = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
        )
        soup = BeautifulSoup(r.text, "html.parser")
        results = []
        for a in soup.select(".result__snippet")[:max_results]:
            results.append(a.get_text(" ", strip=True))
        return "\n".join(results)
    except Exception as e:
        log_trace("DuckDuckGo-Search", "Free-Web", "❌ FAIL", str(e)[:35])
        return ""


def gemini_live_search(query, current_ist):
    tav = tavily_search(query, max_results=4)
    if tav and len(tav) > 150:
        return tav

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
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": 4096,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    r = requests.post(f"{url.rstrip('/')}/chat/completions", headers=headers, json=payload, timeout=45)
    if r.status_code == 200:
        content = r.json()["choices"][0]["message"]["content"]
        if content and content.strip():
            return strip_thinking(content)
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
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        },
        timeout=45,
    )
    if r.status_code == 200:
        return strip_thinking(r.json()["message"]["content"][0]["text"])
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
        timeout=45,
    )
    if r.status_code == 200:
        return strip_thinking(r.json()["result"]["response"])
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
                out = call_openai_compat(item["url"], key, item["model"], system_prompt, user_prompt, temperature, use_json_mode)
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


def vision_pick_from_grid(grid_bytes, title, num_images):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not grid_bytes:
        return 1, "No Vision Key", ""
    b64 = base64.b64encode(grid_bytes).decode("utf-8")
    prompt = (
        f"News Headline: {title}\n"
        f"This grid shows {num_images} numbered stock photos (1 to {num_images}).\n"
        "Pick the SINGLE best photo that is clear, watermark-free, has no weird text, and visually matches the news topic.\n"
        "If NONE of the photos match the topic well, return best_index: 0.\n"
        'Reply ONLY in JSON: {"best_index": 0, "reason": "short reason", "ai_prompt": "detailed English editorial photo prompt if 0"}'
    )
    for v_model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{v_model}:generateContent?key={api_key}"
        payload = {
            "contents": {"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]},
            "generationConfig": {"responseMimeType": "application/json"},
        }
        try:
            r = requests.post(url, json=payload, timeout=30)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                res = extract_json(txt)
                if res:
                    idx = int(res.get("best_index", 0))
                    reason = res.get("reason", "")
                    ai_p = res.get("ai_prompt", "")
                    log_trace("Vision-Grid", v_model, "✅ Picked" if idx > 0 else "⚠️ Rejected All", f"#{idx} {reason[:35]}")
                    return idx, reason, ai_p
        except Exception as e:
            log_trace("Vision-Grid", v_model, "❌ ERR", str(e)[:35])
    return 1, "Vision fallback", ""


def vision_check_bytes(img_bytes, title):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not img_bytes:
        return True, "No Vision Key", ""
    b64 = base64.b64encode(img_bytes).decode("utf-8")
    prompt = (
        f"News Headline: {title}\n"
        "Check if this AI-generated image looks realistic, clean, free of garbled text/watermarks, and visually matches the news.\n"
        'Reply ONLY in JSON: {"pass": true/false, "reason": "short reason", "improved_prompt": "better detailed English prompt if false"}'
    )
    for v_model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{v_model}:generateContent?key={api_key}"
        payload = {
            "contents": {"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]},
            "generationConfig": {"responseMimeType": "application/json"},
        }
        try:
            r = requests.post(url, json=payload, timeout=25)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                res = extract_json(txt)
                if res:
                    passed = bool(res.get("pass", True))
                    reason = res.get("reason", "")
                    imp = res.get("improved_prompt", "")
                    log_trace("Vision-AI-Img", v_model, "✅ PASS" if passed else "⚠️ REJECT", reason[:40])
                    return passed, reason, imp
        except Exception as e:
            log_trace("Vision-AI-Img", v_model, "❌ ERR", str(e)[:35])
    return True, "Vision skipped", ""
        
