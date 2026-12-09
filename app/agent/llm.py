"""Ask Gemini a question and get back JSON that matches a Pydantic class."""

import os
import time

from google import genai
from google.genai import types


def ask_gemini(system_prompt, user_prompt, answer_class, model_name=None):
    """answer_class is a Pydantic class that describes the JSON we want back.
    model_name: which Gemini model to use. If not given, GEMINI_LLM_MODEL is used.
    Returns an object of that class."""
    if not model_name:
        model_name = os.environ["GEMINI_LLM_MODEL"]
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0,  # same question, same answer
        response_mime_type="application/json",
        response_schema=answer_class,
    )

    # Retry a few times when Gemini is busy (429) or unavailable (503)
    for attempt in range(5):
        try:
            response = client.models.generate_content(
                model=model_name, contents=user_prompt, config=config)
            return response.parsed
        except Exception as error:
            busy = "429" in str(error) or "503" in str(error)
            if not busy or attempt == 4:
                raise
            time.sleep(15 * (attempt + 1))
