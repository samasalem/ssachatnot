
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

from groq import Groq

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


class OllamaClient:
    def __init__(self) -> None:
        self.api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.2"))
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "700"))
        self.timeout = int(os.getenv("LLM_TIMEOUT", "120"))
        self.client = Groq(api_key=self.api_key) if self.api_key else None

    def is_available(self) -> bool:
        return self.client is not None and bool(self.api_key)

    def _chat(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        if not self.is_available():
            return ""

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=self.max_tokens if max_tokens is None else max_tokens,
            )
            content = response.choices[0].message.content
            return (content or "").strip()
        except Exception:
            return ""

    def rewrite_with_context(
        self,
        user_message: str,
        factual_answer: str,
        history: List[Dict[str, str]],
    ) -> str:
        if not factual_answer.strip():
            factual_answer = "I do not have a grounded answer for that yet."

        if not self.is_available():
            return factual_answer

        messages: List[Dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You are a CCE academic advisor assistant. "
                    "Use only the provided factual answer and recent chat context. "
                    "Do not invent rules, prerequisites, limits, or roadmap details. "
                    "If the user writes in Arabic, reply in Arabic. "
                    "Keep formatting readable. Preserve course codes exactly. "
                    "Do not output hidden reasoning or chain-of-thought."
                ),
            }
        ]

        recent_history = history[-8:] if len(history) > 8 else history
        for item in recent_history:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append(
                    {
                        "role": item["role"],
                        "content": item["content"],
                    }
                )

        messages.append(
            {
                "role": "user",
                "content": (
                    f"User message:\n{user_message}\n\n"
                    f"Grounded factual answer:\n{factual_answer}\n\n"
                    "Rewrite the grounded answer naturally for the user without adding new facts."
                ),
            }
        )

        content = self._chat(messages)
        return content or factual_answer

    def explain_with_context(
        self,
        user_message: str,
        explanation_context: Dict[str, Any],
        retrieved_context: List[Dict[str, Any]],
        history: List[Dict[str, str]],
    ) -> str:
        if not self.is_available():
            lines = [
                f"Explanation for {explanation_context.get('label', explanation_context.get('type', 'result'))}:"
            ]
            for course in explanation_context.get("courses", []):
                lines.append(
                    f"- {course['code']} - {course['title']}: {course.get('reason', 'No reason available.')}"
                )
            if explanation_context.get("notes"):
                lines.append("Notes:")
                lines.extend(f"- {note}" for note in explanation_context["notes"])
            return "\n".join(lines)

        payload = {
            "explanation_context": explanation_context,
            "retrieved_context": retrieved_context,
        }

        messages: List[Dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You are a CCE academic advisor assistant. "
                    "Explain the plan or roadmap using ONLY the provided structured explanation_context "
                    "and retrieved_context. "
                    "Do not invent prerequisites, credit limits, roadmap facts, or new policies. "
                    "If the user writes in Arabic, reply in Arabic. "
                    "Be concrete and cite reasons such as prerequisites already completed, "
                    "required-course status, course ordering, unlocks, interests, and load rules when present. "
                    "Do not mention hidden reasoning."
                ),
            }
        ]

        recent_history = history[-8:] if len(history) > 8 else history
        for item in recent_history:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append(
                    {
                        "role": item["role"],
                        "content": item["content"],
                    }
                )

        messages.append(
            {
                "role": "user",
                "content": (
                    f"User message:\n{user_message}\n\n"
                    f"Grounded payload:\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n\n"
                    "Explain clearly and naturally. "
                    "If it is a roadmap, explain the overall logic first, then key terms. "
                    "If it is a single plan, explain why each selected course makes sense."
                ),
            }
        )

        content = self._chat(messages, temperature=0.1, max_tokens=900)
        return content or "I could not generate a grounded explanation."

    def answer_grounded_general_question(
        self,
        user_message: str,
        retrieved_context: List[Dict[str, Any]],
        history: List[Dict[str, str]],
    ) -> str:
        if not retrieved_context:
            return "I could not find a grounded answer in the current CCE dataset."

        if not self.is_available():
            return retrieved_context[0]["content"]

        messages: List[Dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You are a CCE academic advisor assistant. "
                    "Answer the question using ONLY the provided retrieved_context. "
                    "Do not invent facts. "
                    "If the retrieved_context is insufficient, say that you could not find a grounded answer. "
                    "If the user writes in Arabic, reply in Arabic."
                ),
            }
        ]

        recent_history = history[-8:] if len(history) > 8 else history
        for item in recent_history:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append(
                    {
                        "role": item["role"],
                        "content": item["content"],
                    }
                )

        messages.append(
            {
                "role": "user",
                "content": (
                    f"User question:\n{user_message}\n\n"
                    f"Retrieved context:\n{json.dumps(retrieved_context, ensure_ascii=False, indent=2)}\n\n"
                    "Answer naturally and briefly, using only this context."
                ),
            }
        )

        content = self._chat(messages, temperature=0.1, max_tokens=500)
        return content or retrieved_context[0]["content"]

    def _extract_json_object(self, text: str) -> Dict[str, str]:
        if not text:
            return {}

        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return {}

        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except Exception:
            return {}

        return {}

    def classify_intent(self, user_message: str, history: List[Dict[str, str]]) -> Dict[str, str]:
        if not self.is_available():
            return {"intent": "general_question", "course_query": "", "value": ""}

        recent_history = history[-6:] if len(history) > 6 else history

        messages: List[Dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You classify the user's message into exactly one intent. "
                    "Return JSON only with keys: intent, course_query, value. "
                    "Do not explain. "
                    "Allowed intents are: "
                    "plan_next_term, roadmap_until_graduation, explain_last_plan, explain_last_roadmap, "
                    "can_take_course, course_details, elective_suggestions, eligible_courses, "
                    "remaining_requirements, profile_summary, general_question."
                ),
            }
        ]

        for item in recent_history:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                messages.append(
                    {
                        "role": item["role"],
                        "content": item["content"],
                    }
                )

        messages.append(
            {
                "role": "user",
                "content": (
                    f"Message: {user_message}\n\n"
                    "Examples:\n"
                    "- 'make me a plan for next semester' -> {\"intent\":\"plan_next_term\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'show roadmap till graduation' -> {\"intent\":\"roadmap_until_graduation\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'why did you choose these courses?' -> {\"intent\":\"explain_last_plan\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'why this roadmap?' -> {\"intent\":\"explain_last_roadmap\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'can I take CSE422?' -> {\"intent\":\"can_take_course\",\"course_query\":\"CSE422\",\"value\":\"\"}\n"
                    "- 'details about ECE331' -> {\"intent\":\"course_details\",\"course_query\":\"ECE331\",\"value\":\"\"}\n"
                    "- 'show electives for me' -> {\"intent\":\"elective_suggestions\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'what can I take next?' -> {\"intent\":\"eligible_courses\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'what do I still need to graduate?' -> {\"intent\":\"remaining_requirements\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- 'show my profile' -> {\"intent\":\"profile_summary\",\"course_query\":\"\",\"value\":\"\"}\n"
                    "- everything else -> general_question\n"
                ),
            }
        )

        raw = self._chat(messages, temperature=0.0, max_tokens=200)
        data = self._extract_json_object(raw)

        if not data:
            return {"intent": "general_question", "course_query": "", "value": ""}

        intent = data.get("intent", "general_question")
        allowed = {
            "plan_next_term",
            "roadmap_until_graduation",
            "explain_last_plan",
            "explain_last_roadmap",
            "can_take_course",
            "course_details",
            "elective_suggestions",
            "eligible_courses",
            "remaining_requirements",
            "profile_summary",
            "general_question",
        }

        if intent not in allowed:
            intent = "general_question"

        return {
            "intent": intent,
            "course_query": str(data.get("course_query", "")).strip(),
            "value": str(data.get("value", "")).strip(),
        }