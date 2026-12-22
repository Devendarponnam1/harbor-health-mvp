import json
import os
import urllib.error
import urllib.request


SAFETY_NOTE = (
    "This is general wellness information, not a diagnosis or a substitute for care from your clinician."
)
URGENT_TERMS = (
    "chest pain",
    "can't breathe",
    "cannot breathe",
    "suicid",
    "self-harm",
    "self harm",
    "kill myself",
    "want to die",
    "don't want to live",
    "end my life",
    "overdose",
    "stroke",
    "unconscious",
    "shortness of breath",
)


def answer_wellness(message: str) -> tuple[str, str]:
    lowered = message.lower()
    if any(term in lowered for term in URGENT_TERMS):
        return (
            "This may need urgent attention. If you or someone else is in immediate danger, "
            "call your local emergency number now or go to the nearest emergency department. "
            "If you can, contact someone you trust and tell them what is happening. "
            + SAFETY_NOTE,
            "safety",
        )

    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        try:
            request = urllib.request.Request(
                os.getenv("AI_API_URL", "https://api.openai.com/v1/chat/completions"),
                data=json.dumps(
                    {
                        "model": os.getenv("AI_MODEL", "gpt-4o-mini"),
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You are a supportive general-wellness assistant. Offer brief, "
                                    "low-risk wellbeing information. Never diagnose, interpret test "
                                    "results, prescribe or change treatment, or discourage professional "
                                    "care. For urgent symptoms or self-harm, direct the person to local "
                                    "emergency services or a crisis line. Ask them to contact a clinician "
                                    "for personal medical advice."
                                ),
                            },
                            {"role": "user", "content": message},
                        ],
                        "temperature": 0.4,
                    }
                ).encode(),
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.loads(response.read())
            text = data["choices"][0]["message"]["content"].strip()
            return f"{text}\n\n{SAFETY_NOTE}", "ai"
        except (urllib.error.URLError, TimeoutError, AttributeError, KeyError, IndexError, ValueError):
            return (
                "I couldn’t reach the wellness service just now. Try again later, or contact your "
                "healthcare team for personal advice. "
                + SAFETY_NOTE,
                "fallback",
            )

    return (
        "A gentle place to start is to choose one small, manageable step—such as taking a short "
        "walk, drinking some water, or making time for a calming activity. For advice about your "
        "personal health, consider speaking with your care team. "
        + SAFETY_NOTE,
        "guided",
    )
