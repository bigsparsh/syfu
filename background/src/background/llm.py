"""Lazy model construction. The worker never binds tools to a provider."""
import os


def build_model():
    from dotenv import load_dotenv
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_google_genai.chat_models import GoogleRateLimitError

    load_dotenv()
    names = [v.strip() for v in os.getenv("SYFU_GEMINI_MODELS",
        "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-2.5-flash-lite").split(",") if v.strip()]
    key = None
    try:
        from syfu import provider
    except ImportError:
        pass
    else:
        names = provider.models(names)
        key = provider.read_key()
    if not names:
        raise ValueError("Configure an AI model.")
    models = [ChatGoogleGenerativeAI(model=name, timeout=45, max_retries=0,
              **({"api_key": key} if key else {})) for name in names]
    return models[0].with_fallbacks(models[1:], exceptions_to_handle=(GoogleRateLimitError,))
