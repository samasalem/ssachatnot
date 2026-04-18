from __future__ import annotations

import re
from typing import Any, Dict, List

from engine import AdvisorEngine, StudentProfile
from llm import OllamaClient
from retriever import JsonRetriever
from profile_validator import ProfileValidator
from profile_store import ProfileStore

def ask_non_empty(prompt: str, allowed: List[str] | None = None, default: str | None = None) -> str:
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        if allowed:
            normalized = raw.lower()
            if normalized in allowed:
                return normalized
            print(f"Please enter one of: {', '.join(allowed)}")
            continue
        if raw:
            return raw
        print("This field cannot be empty.")


def ask_yes_no(prompt: str, default: bool = False) -> bool:
    suffix = " [Y/n]: " if default else " [y/N]: "
    raw = input(prompt + suffix).strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes"}


def ask_optional_text(prompt: str) -> str | None:
    raw = input(prompt).strip()
    return raw or None


def ask_float(prompt: str, default: float | None = None) -> float:
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        try:
            return float(raw)
        except ValueError:
            print("Please enter a valid number.")


def ask_optional_int(prompt: str) -> int | None:
    raw = input(prompt).strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        print("Invalid year. Skipping this field.")
        return None


def ask_course_codes(engine: AdvisorEngine) -> set[str]:
    raw = input("Completed course codes (comma separated, leave blank for none): ").strip()
    valid, invalid = engine.validate_completed_courses(engine.parse_course_list(raw))
    if invalid:
        print("Unknown codes were ignored:", ", ".join(invalid))
    return valid


def ask_interests(engine: AdvisorEngine) -> List[str]:
    print("\nAvailable interest categories:")
    for name in engine.list_interest_categories():
        print(f"- {name}")
    raw = input("Interests (comma separated, optional): ").strip()
    if not raw:
        return []
    requested = [item.strip() for item in raw.split(",") if item.strip()]
    valid_names = engine.list_interest_categories()
    accepted = [item for item in requested if item in valid_names]
    rejected = [item for item in requested if item not in valid_names]
    if rejected:
        print("Ignored unknown interests:", ", ".join(rejected))
    return accepted
def prompt_edit_existing_profile() -> str:
    while True:
        choice = input("Profile already exists. Type 'use' to load it or 'edit' to update it: ").strip().lower()
        if choice in {"use", "edit"}:
            return choice
        print("Please type 'use' or 'edit'.")


def build_profile_from_existing(engine: AdvisorEngine, existing_data: dict) -> StudentProfile:
    completed_raw = existing_data.get("completed_courses", [])
    valid_completed, _ = engine.validate_completed_courses(completed_raw)

    interests_raw = existing_data.get("interests", [])
    valid_interests = [item for item in interests_raw if item in engine.list_interest_categories()]

    return StudentProfile(
        name=existing_data.get("name"),
        is_fresh=bool(existing_data.get("is_fresh", False)),
        gpa=float(existing_data.get("gpa", 0.0)),
        completed_courses=valid_completed,
        expected_graduation_year=existing_data.get("expected_graduation_year"),
        include_summer=bool(existing_data.get("include_summer", False)),
        interests=valid_interests,
        start_season=str(existing_data.get("start_season", "fall")).lower(),
    )


def collect_profile_inputs(engine: AdvisorEngine, existing: StudentProfile | None = None) -> StudentProfile:
    name = existing.name if existing else None

    if existing is None:
        is_fresh = ask_yes_no("Are you a fresh student?", default=False)
    else:
        is_fresh = ask_yes_no(
            f"Are you a fresh student? (current: {'Yes' if existing.is_fresh else 'No'})",
            default=existing.is_fresh,
        )

    if is_fresh:
        gpa = 0.0
        completed = set()
        print("Fresh student selected, so GPA is set to 0.0 and completed courses are cleared.")
    else:
        if existing is None:
            gpa = ask_float("GPA: ")
            completed = ask_course_codes(engine)
        else:
            gpa = ask_float(f"GPA (current: {existing.gpa:.2f}): ", default=existing.gpa)
            keep_completed = ask_yes_no(
                f"Keep current completed courses? (current count: {len(existing.completed_courses)})",
                default=True,
            )
            if keep_completed:
                completed = set(existing.completed_courses)
            else:
                completed = ask_course_codes(engine)

    if existing is None:
        expected_year = ask_optional_int("Expected graduation year (optional): ")
    else:
        current_year_text = existing.expected_graduation_year if existing.expected_graduation_year is not None else "None"
        expected_year = ask_optional_int(f"Expected graduation year (current: {current_year_text}): ")
        if expected_year is None:
            expected_year = existing.expected_graduation_year

    if existing is None:
        include_summer = ask_yes_no("Do you want summer terms in the roadmap?", default=False)
    else:
        include_summer = ask_yes_no(
            f"Do you want summer terms in the roadmap? (current: {'Yes' if existing.include_summer else 'No'})",
            default=existing.include_summer,
        )

    if include_summer:
        default_season = existing.start_season if existing else "fall"
        start_season = ask_non_empty(
            f"Starting season ({'current: ' + existing.start_season + ') ' if existing else ''}(fall / spring / summer): ",
            allowed=["fall", "spring", "summer"],
            default=default_season,
        )
    else:
        fallback_default = "fall" if existing is None or existing.start_season == "summer" else existing.start_season
        start_season = ask_non_empty(
            f"Starting season ({'current: ' + existing.start_season + ') ' if existing else ''}(fall / spring): ",
            allowed=["fall", "spring"],
            default=fallback_default,
        )

    if existing is None:
        interests = ask_interests(engine)
    else:
        print(f"\nCurrent interests: {', '.join(existing.interests) if existing.interests else 'None'}")
        replace_interests = ask_yes_no("Do you want to replace interests?", default=False)
        if replace_interests:
            interests = ask_interests(engine)
        else:
            interests = list(existing.interests)

    return StudentProfile(
        name=name,
        is_fresh=is_fresh,
        gpa=gpa,
        completed_courses=completed,
        expected_graduation_year=expected_year,
        include_summer=include_summer,
        interests=interests,
        start_season=start_season,
    )

def onboarding(engine: AdvisorEngine) -> StudentProfile:
    store = ProfileStore("data/profiles.json")
    validator = ProfileValidator(engine)

    print("\nLet's set up your student profile.\n")
    name = ask_non_empty("Name: ")

    existing_data = store.find_by_name(name)

    if existing_data:
        existing_profile = build_profile_from_existing(engine, existing_data)
        print("\nSaved profile found:\n")
        print(engine.profile_summary(existing_profile))
        print("")

        choice = prompt_edit_existing_profile()
        if choice == "use":
            print("\nLoaded saved profile.\n")
            return existing_profile

        print("\nEdit your saved profile.\n")
        candidate_profile = collect_profile_inputs(engine, existing=existing_profile)
    else:
        print("\nNo saved profile found. Creating a new one.\n")
        candidate_profile = collect_profile_inputs(engine, existing=None)

    candidate_profile.name = name

    validation_result = validator.validate(candidate_profile)
    print_profile_validation_result(validation_result)

    if not validation_result.get("accepted", False):
        print("\nProfile data is invalid. Please re-enter your information.\n")
        return onboarding(engine)

    if existing_data:
        store.update_profile(candidate_profile)
        print("\nSaved profile updated successfully.\n")
    else:
        store.save_profile(candidate_profile)
        print("\nNew profile saved successfully.\n")

    return candidate_profile


def format_history(history: List[Dict[str, str]]) -> str:
    if not history:
        return "No chat history yet."
    lines: List[str] = ["Chat History", "------------"]
    for idx, item in enumerate(history, start=1):
        lines.append(f"{idx}. {item['role']}: {item['content']}")
    return "\n".join(lines)
def print_profile_validation_result(result: dict) -> None:
    print("\nProfile validation result:")
    print(f"- Accepted: {'Yes' if result.get('accepted') else 'No'}")

    if result.get("message"):
        print(f"- Message: {result['message']}")

    warnings = result.get("warnings", [])
    if warnings:
        print("- Warnings:")
        for warning in warnings:
            print(f"  * {warning}")

    rejected_fields = result.get("rejected_fields", {})
    if rejected_fields:
        print("- Rejected fields:")
        for field, reason in rejected_fields.items():
            print(f"  * {field}: {reason}")


def elective_summary(engine: AdvisorEngine, profile: StudentProfile) -> str:
    completed = set() if profile.is_fresh else set(profile.completed_courses)
    group_a = engine.recommended_electives(completed, profile.interests, "a", limit=4)
    group_b = engine.recommended_electives(completed, profile.interests, "b", limit=6)

    lines = ["Elective Suggestions", "--------------------"]
    if group_a:
        lines.append("Group A:")
        for item in group_a:
            lines.append(f"- {item.code} - {item.title}")
    else:
        lines.append("Group A: no current suggestions.")

    if group_b:
        lines.append("")
        lines.append("Group B:")
        for item in group_b:
            lines.append(f"- {item.code} - {item.title}")
    else:
        lines.append("")
        lines.append("Group B: no current suggestions.")
    return "\n".join(lines)


def print_help() -> None:
    print(
        """
Commands:
  help                  Show commands
  profile               Show current profile
  remaining             Show remaining requirements
  eligible              Show academically eligible courses for the next term
  plan                  Show the next-term plan
  roadmap               Build a full roadmap until graduation
  electives             Show elective suggestions
  details CODE          Show details for a course
  add CODE1,CODE2       Add completed courses
  remove CODE1,CODE2    Remove completed courses
  set gpa X             Update GPA
  summer on|off         Turn summer terms on or off
  season fall|spring|summer
                        Change the starting season
  interests A,B         Replace interests with the given categories
  history               Show session chat history
  reset                 Rebuild the student profile
  quit / exit           Leave the program

You can also ask natural questions such as:
  Can I take CSE422?
  What is the max allowed absence?
  What is CCE about?
        """.strip()
    )


def handle_command(engine: AdvisorEngine, profile: StudentProfile, session_state: Dict[str, object], text: str) -> tuple[str, StudentProfile | None, bool]:
    lower = text.lower().strip()

    if lower in {"quit", "exit"}:
        return "Goodbye.", profile, True

    if lower == "help":
        return "", profile, False

    if lower == "profile":
        return engine.profile_summary(profile), profile, False

    if lower == "remaining":
        return engine.remaining_summary(profile), profile, False

    if lower == "eligible":
        return engine.eligible_courses_summary(profile), profile, False

    if lower == "plan":
        term = engine.plan_next_term(profile)
        formatted = engine.format_term_plan(term)
        session_state["last_plan"] = term
        session_state["last_plan_text"] = formatted
        session_state["last_plan_explanation_context"] = engine.build_plan_explanation_context(profile, term)
        session_state["last_action"] = "plan"
        return "__SHOW_LAST_PLAN__", profile, False

    if lower == "roadmap":
        roadmap = engine.build_roadmap(profile)
        formatted = engine.format_roadmap(roadmap, profile)
        session_state["last_roadmap"] = roadmap
        session_state["last_roadmap_text"] = formatted
        session_state["last_roadmap_explanation_context"] = engine.build_roadmap_explanation_context(profile, roadmap)
        session_state["last_action"] = "roadmap"
        return "__SHOW_LAST_ROADMAP__", profile, False

    if lower == "electives":
        return elective_summary(engine, profile), profile, False

    if lower == "history":
        return "__SHOW_HISTORY__", profile, False

    if lower == "reset":
        return "__RESET__", None, False

    if lower.startswith("details "):
        return engine.course_details(text[8:].strip(), profile), profile, False

    if lower.startswith("add "):
        return engine.add_completed_courses(profile, text[4:]), profile, False

    if lower.startswith("remove "):
        return engine.remove_completed_courses(profile, text[7:]), profile, False

    if lower.startswith("set gpa "):
        try:
            profile.gpa = float(text[8:].strip())
            if profile.is_fresh and profile.completed_courses:
                profile.is_fresh = False
            return f"GPA updated to {profile.gpa:.2f}.", profile, False
        except ValueError:
            return "Invalid GPA value.", profile, False

    if lower in {"summer on", "summer off"}:
        profile.include_summer = lower.endswith("on")
        return f"Summer terms {'enabled' if profile.include_summer else 'disabled'}.", profile, False

    if lower.startswith("season "):
        season = text[7:].strip().lower()
        if season not in {"fall", "spring", "summer"}:
            return "Season must be fall, spring, or summer.", profile, False
        if season == "summer" and not profile.include_summer:
            return "Summer is currently disabled. Turn it on first with 'summer on'.", profile, False
        profile.start_season = season
        return f"Starting season set to {season}.", profile, False

    if lower.startswith("interests "):
        return engine.update_interests(profile, text[10:].strip()), profile, False

    can_take_match = re.search(r"can\s+i\s+take\s+(.+?)\??$", lower, re.IGNORECASE)
    if can_take_match:
        query = text[can_take_match.start(1):].strip().rstrip("?")
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        return engine.can_take_text(query, completed), profile, False

    return "__FREE_CHAT__", profile, False

def handle_intent(
    engine: AdvisorEngine,
    profile: StudentProfile,
    session_state: Dict[str, object],
    user_text: str,
    intent_data: Dict[str, str],
    llm: OllamaClient,
    retriever: JsonRetriever,
    history: List[Dict[str, str]],
) -> tuple[str, StudentProfile | None, bool]:
    intent = intent_data.get("intent", "general_question")
    course_query = intent_data.get("course_query", "").strip()
    completed = set() if profile.is_fresh else set(profile.completed_courses)

    if intent == "plan_next_term":
        term = engine.plan_next_term(profile)
        formatted = engine.format_term_plan(term)
        session_state["last_plan"] = term
        session_state["last_plan_text"] = formatted
        session_state["last_plan_explanation_context"] = engine.build_plan_explanation_context(profile, term)
        session_state["last_action"] = "plan"
        return "__SHOW_LAST_PLAN__", profile, False

    if intent == "roadmap_until_graduation":
        roadmap = engine.build_roadmap(profile)
        formatted = engine.format_roadmap(roadmap, profile)
        session_state["last_roadmap"] = roadmap
        session_state["last_roadmap_text"] = formatted
        session_state["last_roadmap_explanation_context"] = engine.build_roadmap_explanation_context(profile, roadmap)
        session_state["last_action"] = "roadmap"
        return "__SHOW_LAST_ROADMAP__", profile, False

    if intent == "explain_last_plan":
        plan_context = session_state.get("last_plan_explanation_context")
        if not plan_context:
            return "I have not generated a plan yet. Ask me to make a plan first.", profile, False

        retrieved = retriever.retrieve_plan_explanation_context(plan_context, limit=8)
        answer = llm.explain_with_context(user_text, plan_context, retrieved, history)
        return answer, profile, False

    if intent == "explain_last_roadmap":
        roadmap_context = session_state.get("last_roadmap_explanation_context")
        if not roadmap_context:
            return "I have not generated a roadmap yet. Ask me to build a roadmap first.", profile, False

        retrieved = retriever.retrieve_plan_explanation_context(
            {
                "season": "",
                "profile": roadmap_context.get("profile", {}),
                "courses": [
                    course
                    for term in roadmap_context.get("terms", [])
                    for course in term.get("courses", [])
                ],
            },
            limit=10,
        )
        answer = llm.explain_with_context(user_text, roadmap_context, retrieved, history)
        return answer, profile, False

    if intent == "can_take_course":
        answer = engine.can_take_text(course_query or user_text, completed)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    if intent == "course_details":
        answer = engine.course_details(course_query or user_text, profile)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    if intent == "elective_suggestions":
        answer = elective_summary(engine, profile)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    if intent == "eligible_courses":
        answer = engine.eligible_courses_summary(profile)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    if intent == "remaining_requirements":
        answer = engine.remaining_summary(profile)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    if intent == "profile_summary":
        answer = engine.profile_summary(profile)
        return llm.rewrite_with_context(user_text, answer, history), profile, False

    personal = engine.personal_profile_answer(user_text, profile)
    if personal:
        return llm.rewrite_with_context(user_text, personal, history), profile, False

    deterministic = engine.deterministic_general_answer(user_text, profile)
    if deterministic:
        return llm.rewrite_with_context(user_text, deterministic, history), profile, False

    retrieved = retriever.retrieve_general_context(user_text, limit=5)
    session_state["last_general_qa_context"] = retrieved

    if retrieved:
        answer = llm.answer_grounded_general_question(user_text, retrieved, history)
        return answer, profile, False

    return "I could not find a grounded answer in the current CCE dataset.", profile, False

def main() -> None:
    engine = AdvisorEngine("data")
    llm = OllamaClient()
    retriever = JsonRetriever("data")
    profile = onboarding(engine)
    history: List[Dict[str, str]] = []
   
    session_state: Dict[str, object] = {
        "last_plan": None,
        "last_roadmap": None,
        "last_plan_text": None,
        "last_roadmap_text": None,
        "last_plan_explanation_context": None,
        "last_roadmap_explanation_context": None,
        "last_general_qa_context": None,
        "last_action": None,
    }

    print("CCE Advisor terminal chatbot is ready.")
    print(f"Local model available: {'Yes' if llm.is_available() else 'No'}")
    print(f"Configured model: {llm.model}")
    print("Type 'help' to see the commands.\n")

    while True:
        try:
            user_text = input("You> ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye.")
            break

        if not user_text:
            continue

        history.append({"role": "user", "content": user_text})
        factual, maybe_profile, should_exit = handle_command(engine, profile, session_state, user_text)

        if factual == "__SHOW_HISTORY__":
            assistant_text = format_history(history)

        elif factual == "__SHOW_LAST_PLAN__":
            assistant_text = str(session_state.get("last_plan_text") or "No plan is available yet.")

        elif factual == "__SHOW_LAST_ROADMAP__":
            assistant_text = str(session_state.get("last_roadmap_text") or "No roadmap is available yet.")

        elif factual == "__RESET__":
            profile = onboarding(engine)
            session_state["last_plan"] = None
            session_state["last_roadmap"] = None
            session_state["last_plan_text"] = None
            session_state["last_roadmap_text"] = None
            session_state["last_plan_explanation_context"] = None
            session_state["last_roadmap_explanation_context"] = None
            session_state["last_general_qa_context"] = None
            session_state["last_action"] = None
            assistant_text = "Profile has been rebuilt."

        elif factual == "__FREE_CHAT__":
            intent_data = llm.classify_intent(user_text, history)
            assistant_text, maybe_profile, should_exit = handle_intent(
                engine,
                profile,
                session_state,
                user_text,
                intent_data,
                llm,
                retriever,
                history,
            )

            if assistant_text == "__SHOW_LAST_PLAN__":
                assistant_text = str(session_state.get("last_plan_text") or "No plan is available yet.")
            elif assistant_text == "__SHOW_LAST_ROADMAP__":
                assistant_text = str(session_state.get("last_roadmap_text") or "No roadmap is available yet.")

        elif factual == "":
            print_help()
            assistant_text = "Help shown above."

        else:
            assistant_text = llm.rewrite_with_context(user_text, factual, history)

        if maybe_profile is not None:
            profile = maybe_profile

        print(f"\nAssistant> {assistant_text}\n")
        history.append({"role": "assistant", "content": assistant_text})

        if should_exit:
            break


if __name__ == "__main__":
    main()
