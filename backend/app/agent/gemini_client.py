from functools import lru_cache
import json
import os
import re

from google import genai
from google.genai import errors, types
import httpx
from pydantic import ValidationError

class ModelUnavailable(Exception):
    pass

def configured():
    return bool(os.getenv("GEMINI_API_KEY", "").strip())

@lru_cache(maxsize=1)
def discover_model():
    with new_client() as client:
        choices = []
        for model in client.models.list(config={"page_size": 100}):
            name = (model.name or "").removeprefix("models/")
            match = re.fullmatch(r"gemini-(\d+)(?:\.(\d+))?-flash(?:-\d+)?", name)
            if match and "generateContent" in (model.supported_actions or []):
                choices.append(((int(match[1]), int(match[2] or 0)), name))
    if not choices:
        raise ModelUnavailable("Set GEMINI_MODEL to a structured-output model available to your account.")
    return max(choices)[1]

def new_client():
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip(),
                        http_options=types.HttpOptions(timeout=20000, retry_options=types.HttpRetryOptions(
                            attempts=3, initial_delay=0.6, max_delay=2.0, http_status_codes=[500, 502, 503, 504]
                        )))

def generate(instruction, payload, schema):
    if not configured():
        raise ModelUnavailable("Configure GEMINI_API_KEY in backend/.env to use the AI Analyst.")
    try:
        model = os.getenv("GEMINI_MODEL", "").strip() or discover_model()
        with new_client() as client:
            response = client.models.generate_content(
                model=model, contents=json.dumps(payload, default=str, ensure_ascii=False),
                config=types.GenerateContentConfig(system_instruction=instruction,
                    response_mime_type="application/json", response_json_schema=schema.model_json_schema(),
                    max_output_tokens=5000))
        return schema.model_validate_json(response.text or "")
    except errors.APIError as exc:
        messages = {429: "Gemini is rate limited. Try again shortly.",
                    401: "Check the Gemini API credentials in backend/.env.",
                    403: "Check the Gemini API credentials and model permissions.",
                    404: "Set GEMINI_MODEL to a model available to your account.",
                    503: "Gemini is temporarily unavailable. Try again shortly."}
        raise ModelUnavailable(messages.get(exc.code, "Gemini could not complete this request. Try again shortly.")) from exc
    except (httpx.HTTPError, TimeoutError) as exc:
        raise ModelUnavailable("Gemini could not be reached in time. Try again shortly.") from exc
    except (ValidationError, ValueError) as exc:
        raise ModelUnavailable("Gemini returned a response that could not be validated. Try rephrasing.") from exc

