from __future__ import annotations

import json
import re
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

@dataclass
class StudentProfile:
    name: Optional[str] = None
    is_fresh: bool = False
    gpa: float = 0.0
    completed_courses: Set[str] = field(default_factory=set)
    expected_graduation_year: Optional[int] = None
    include_summer: bool = False
    interests: List[str] = field(default_factory=list)
    start_season: str = "fall"


@dataclass
class CourseChoice:
    code: str
    title: str
    credit_hours: int
    reason: str
    reason_facts: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TermPlan:
    label: str
    season: str
    total_credit_hours: int
    courses: List[CourseChoice]
    notes: List[str] = field(default_factory=list)


class AdvisorEngine:
    def __init__(self, data_dir: str | Path = "data") -> None:
        self.data_dir = Path(data_dir)
        self.courses = self._load_json("courses.json")
        self.default_plan = self._load_json("default_plan.json")
        self.rules = self._load_json("rules.json")
        self.content = self._load_json("content.json")

        self.course_map: Dict[str, Dict[str, Any]] = {item["courseCode"].upper(): item for item in self.courses}
        self.required_non_electives: Set[str] = {
            code for code, course in self.course_map.items() if course["courseType"] != "elective"
        }
        self.default_course_position = self._build_default_positions()
        self.downstream_map = self._build_downstream_map()
        self.interest_categories = self.content.get("interestCategories", {})
        self.faq_entries = self.content.get("faq", [])

    def _load_json(self, name: str) -> Any:
        with (self.data_dir / name).open("r", encoding="utf-8") as f:
            return json.load(f)

    def _build_default_positions(self) -> Dict[str, int]:
        positions: Dict[str, int] = {}
        for term in self.default_plan:
            for item in term["items"]:
                if item["kind"] == "course":
                    positions[item["courseCode"].upper()] = term["semesterIndex"]
        return positions

    def _build_downstream_map(self) -> Dict[str, Set[str]]:
        downstream: Dict[str, Set[str]] = {code: set() for code in self.course_map}
        for code, course in self.course_map.items():
            for prereq in course.get("prerequisiteCodes", []):
                prereq = prereq.upper()
                if prereq in downstream:
                    downstream[prereq].add(code)
        return downstream

    def validate_completed_courses(self, course_codes: List[str]) -> Tuple[Set[str], List[str]]:
        valid: Set[str] = set()
        invalid: List[str] = []
        for code in course_codes:
            normalized = code.strip().upper()
            if not normalized:
                continue
            if normalized in self.course_map:
                valid.add(normalized)
            else:
                invalid.append(normalized)
        return valid, invalid

    def list_interest_categories(self) -> List[str]:
        return list(self.interest_categories.keys())

    def get_course(self, course_code: str) -> Optional[Dict[str, Any]]:
        return self.course_map.get(course_code.strip().upper())

    def find_course(self, query: str) -> Optional[Dict[str, Any]]:
        normalized = query.strip().upper()
        if normalized in self.course_map:
            return self.course_map[normalized]

        lowered = query.strip().lower()
        for course in self.courses:
            if lowered == course["courseTitle"].lower():
                return course
            if lowered in course["courseTitle"].lower():
                return course
        return None

    def course_credit_hours(self, course_code: str) -> int:
        course = self.course_map[course_code]
        special = self.rules["specialCourseRules"].get(course_code, {})
        return int(special.get("creditHours", course.get("creditHours", 0)))

    def earned_credits(self, completed_courses: Set[str]) -> int:
        return sum(self.course_credit_hours(code) for code in completed_courses if code in self.course_map)

    def stage_name(self, earned_credits: int) -> str:
        stages = self.rules["academicStages"]
        for name, info in stages.items():
            if info["minCredits"] <= earned_credits < info["maxCredits"]:
                return name
        return "graduated" if earned_credits >= self.rules["graduationRequirements"]["totalCreditHours"] else "unknown"

    def elective_progress(self, completed_courses: Set[str]) -> Dict[str, int]:
        progress = {"a": 0, "b": 0}
        for code in completed_courses:
            course = self.course_map.get(code)
            if not course:
                continue
            if course.get("courseType") == "elective":
                group = course.get("electiveGroup")
                if group in progress:
                    progress[group] += 1
        return progress

    def missing_non_electives(self, completed_courses: Set[str]) -> List[str]:
        return sorted(self.required_non_electives - completed_courses, key=self._default_sort_key)

    def _default_sort_key(self, code: str) -> Tuple[int, str]:
        return (self.default_course_position.get(code, 999), code)

    def prereqs_met(self, course_code: str, completed_courses: Set[str]) -> bool:
        course = self.course_map[course_code]
        prereqs = [code.upper() for code in course.get("prerequisiteCodes", [])]
        return all(code in completed_courses for code in prereqs)

    def academically_eligible(self, course_code: str, completed_courses: Set[str]) -> Tuple[bool, List[str]]:
        course_code = course_code.upper()
        if course_code not in self.course_map:
            return False, [f"{course_code} is not a known course code."]
        if course_code in completed_courses:
            return False, [f"{course_code} is already completed."]

        reasons: List[str] = []
        course = self.course_map[course_code]

        if not self.prereqs_met(course_code, completed_courses):
            missing = [
                prereq for prereq in course.get("prerequisiteCodes", [])
                if prereq.upper() not in completed_courses
            ]
            reasons.append("Missing prerequisites: " + ", ".join(missing))

        special = self.rules["specialCourseRules"].get(course_code, {})
        min_credits = special.get("minEarnedCreditsToEnroll")
        if min_credits is not None:
            earned = self.earned_credits(completed_courses)
            if earned < int(min_credits):
                reasons.append(f"Needs at least {min_credits} earned credit hours.")

        return len(reasons) == 0, reasons

    def can_take_text(self, course_query: str, completed_courses: Set[str]) -> str:
        course = self.find_course(course_query)
        if not course:
            return f"I could not find a course that matches '{course_query}'."
        eligible, reasons = self.academically_eligible(course["courseCode"], completed_courses)
        if eligible:
            return f"Yes. You are currently eligible to take {course['courseCode']} - {course['courseTitle']}."
        return (
            f"No. You cannot take {course['courseCode']} - {course['courseTitle']} yet.\n"
            + "\n".join(f"- {reason}" for reason in reasons)
        )

    def max_regular_credit_hours(self, gpa: float) -> int:
        for rule in self.rules["registrationRules"]["regularSemester"]:
            min_gpa = rule.get("minGPAInclusive", float("-inf"))
            max_gpa = rule.get("maxGPAExclusive", float("inf"))
            if min_gpa <= gpa < max_gpa:
                return int(rule["maxCreditHours"])
        return 14

    def summer_special_exception_allowed(self, profile: StudentProfile, completed_courses: Set[str]) -> bool:
        summer_rule = self.rules["registrationRules"]["summerSemester"]["specialGraduationRule"]
        earned = self.earned_credits(completed_courses)
        remaining_credit_hours = max(
            0,
            self.rules["graduationRequirements"]["totalCreditHours"] - earned
        )
        return (
            profile.include_summer
            and earned >= int(summer_rule["minEarnedCredits"])
            and remaining_credit_hours <= int(summer_rule["maxRemainingCreditHours"])
        )

    def _elective_interest_score(self, course_code: str, interests: List[str]) -> int:
        if not interests:
            return 0
        score = 0
        for interest in interests:
            for entry in self.interest_categories.get(interest, []):
                if entry["code"].upper() == course_code.upper():
                    score += 40
        tags = self.course_map[course_code].get("tags", [])
        interest_words = " ".join(interests).lower()
        for tag in tags:
            if tag["tagId"].replace("_", " ") in interest_words:
                score += int(tag.get("score", 0))
        return score

    def recommended_electives(
        self,
        completed_courses: Set[str],
        interests: List[str],
        group: str,
        limit: int,
    ) -> List[CourseChoice]:
        group = group.lower()
        earned = self.earned_credits(completed_courses)
        progress = self.elective_progress(completed_courses)
        group_rule = self.rules["electiveRules"]["groupA" if group == "a" else "groupB"]
        if earned < int(group_rule["minCompletedCredits"]):
            return []
        if progress[group] >= int(group_rule["requiredCount"]):
            return []

        pool: List[Tuple[int, str]] = []
        for code, course in self.course_map.items():
            if course.get("courseType") != "elective" or course.get("electiveGroup") != group:
                continue
            if code in completed_courses:
                continue
            eligible, _ = self.academically_eligible(code, completed_courses)
            if not eligible:
                continue
            priority = self._elective_interest_score(code, interests)
            priority += max(0, 50 - self.default_course_position.get(code, 99))
            pool.append((priority, code))

        pool.sort(key=lambda item: (-item[0], self._default_sort_key(item[1])))
        results: List[CourseChoice] = []
        for _, code in pool[:limit]:
            course = self.course_map[code]
            results.append(
                CourseChoice(
                    code=code,
                    title=course["courseTitle"],
                    credit_hours=self.course_credit_hours(code),
                    reason="Elective recommendation based on your eligibility and interests.",
                )
            )
        return results

    def _priority_score(self, code: str, completed_courses: Set[str], interests: List[str], season: str) -> int:
        course = self.course_map[code]
        score = 0
        score += 1000 - (self.default_course_position.get(code, 999) * 20)
        score += len(self.downstream_map.get(code, set())) * 10

        if course["courseType"] == "mandatory":
            score += 100
        elif course["courseType"] == "training":
            score += 80
        elif course["courseType"] == "project":
            score += 90
        elif course["courseType"] == "elective":
            score += self._elective_interest_score(code, interests)

        if season == "summer":
            if course["courseType"] == "training":
                score += 120
            if code == "CCE171":
                score += 140
            if course["courseType"] == "elective":
                score -= 20

        return score

    def _required_elective_slots(self, completed_courses: Set[str]) -> Dict[str, int]:
        progress = self.elective_progress(completed_courses)
        a_required = int(self.rules["electiveRules"]["groupA"]["requiredCount"])
        b_required = int(self.rules["electiveRules"]["groupB"]["requiredCount"])
        return {
            "a": max(0, a_required - progress["a"]),
            "b": max(0, b_required - progress["b"]),
        }

    def _eligible_candidates(
        self,
        completed_courses: Set[str],
        profile: StudentProfile,
        season: str,
    ) -> List[str]:
        elective_needs = self._required_elective_slots(completed_courses)
        candidates: List[str] = []
        earned = self.earned_credits(completed_courses)

        for code, course in self.course_map.items():
            if code in completed_courses:
                continue
            eligible, _ = self.academically_eligible(code, completed_courses)
            if not eligible:
                continue

            if course["courseType"] == "elective":
                group = course.get("electiveGroup")
                group_rule_name = "groupA" if group == "a" else "groupB"
                min_credits = self.rules["electiveRules"][group_rule_name]["minCompletedCredits"]
                if earned < int(min_credits):
                    continue
                if elective_needs[group] <= 0:
                    continue
            candidates.append(code)

        return candidates

    def _default_fresh_term(self, profile: StudentProfile, completed_courses: Set[str], season: str) -> Optional[TermPlan]:
        season = season.lower()
        group_needs = self._required_elective_slots(completed_courses)
        for default_term in self.default_plan:
            if default_term["season"] != season:
                continue
            course_codes_in_term = [item["courseCode"].upper() for item in default_term["items"] if item["kind"] == "course"]
            if all(code in completed_courses for code in course_codes_in_term):
                continue

            chosen: List[CourseChoice] = []
            notes = ["Default-plan term for a fresh student."]
            temp_completed = set(completed_courses)

            for item in default_term["items"]:
                if item["kind"] == "course":
                    code = item["courseCode"].upper()
                    if code in temp_completed:
                        continue
                    eligible, reasons = self.academically_eligible(code, temp_completed)
                    if not eligible:
                        notes.append(f"{code} was skipped in this term because it is not yet eligible: {'; '.join(reasons)}")
                        continue
                    course = self.course_map[code]
                    reason_facts = self._build_reason_facts(code, temp_completed, profile, season)
                    reason = self._reason_text_from_facts(reason_facts)
                    chosen.append(
                        CourseChoice(
                            code=code,
                            title=course["courseTitle"],
                            credit_hours=self.course_credit_hours(code),
                            reason=reason,
                            reason_facts=reason_facts,
                        )
                    )
                    temp_completed.add(code)
                else:
                    group = item["group"].lower()
                    if group_needs[group] <= 0:
                        continue
                    recommendations = self.recommended_electives(temp_completed, profile.interests, group, limit=group_needs[group])
                    if not recommendations:
                        notes.append(f"No eligible Group {group.upper()} elective was available for slot {item['slot']}.")
                        continue
                    selected = recommendations[0]
                    chosen.append(
                        CourseChoice(
                            code=selected.code,
                            title=selected.title,
                            credit_hours=selected.credit_hours,
                            reason=f"Filled default plan elective slot {item['slot']} based on eligibility and interests.",
                        )
                    )
                    temp_completed.add(selected.code)
                    group_needs[group] -= 1

            total_hours = sum(item.credit_hours for item in chosen)
            return TermPlan(
                label=f"Next {season.capitalize()} Term",
                season=season,
                total_credit_hours=total_hours,
                courses=chosen,
                notes=notes,
            )
        return None
    
    def _build_reason_facts(
        self,
        code: str,
        completed_courses: Set[str],
        profile: StudentProfile,
        season: str,
    ) -> Dict[str, Any]:
        course = self.course_map[code]
        prerequisites = course.get("prerequisiteCodes", [])
        completed_prerequisites = [item for item in prerequisites if item in completed_courses]
        unlocks = sorted(self.downstream_map.get(code, set()))
        default_position = self.default_course_position.get(code, 999)
        current_position = max(1, (len(completed_courses) // 5) + 1)

        matched_interests: List[str] = []
        for interest in profile.interests:
            for entry in self.interest_categories.get(interest, []):
                if entry["code"].upper() == code.upper():
                    matched_interests.append(interest)
                    break

        return {
            "courseType": course["courseType"],
            "electiveGroup": course.get("electiveGroup"),
            "completedPrerequisites": completed_prerequisites,
            "defaultPosition": default_position,
            "overdueVsDefault": default_position < current_position,
            "unlockCount": len(unlocks),
            "unlockExamples": unlocks[:5],
            "matchedInterests": matched_interests,
            "season": season,
            "earnedCreditsNow": self.earned_credits(completed_courses),
            "isSummerException": season == "summer" and self.summer_special_exception_allowed(profile, completed_courses),
        }

    def _reason_text_from_facts(self, facts: Dict[str, Any]) -> str:
        parts: List[str] = []

        course_type = facts["courseType"]
        if course_type == "mandatory":
            parts.append("This is a required course")
        elif course_type == "project":
            parts.append("This is a graduation project requirement")
        elif course_type == "training":
            parts.append("This is a training requirement")
        elif course_type == "elective":
            group = (facts.get("electiveGroup") or "").upper()
            parts.append(f"This elective helps cover Group {group} requirements")

        completed_prereqs = facts.get("completedPrerequisites", [])
        if completed_prereqs:
            parts.append("its prerequisites are already completed")

        if facts.get("overdueVsDefault"):
            parts.append("it is later than its normal place in the default plan")

        unlock_count = int(facts.get("unlockCount", 0))
        unlock_examples = facts.get("unlockExamples", [])
        if unlock_count > 0:
            if unlock_examples:
                parts.append(
                    f"it unlocks later courses such as {', '.join(unlock_examples[:3])}"
                )
            else:
                parts.append("it unlocks later courses in the study path")

        matched_interests = facts.get("matchedInterests", [])
        if matched_interests:
            parts.append(f"it matches your interests: {', '.join(matched_interests)}")

        if facts.get("isSummerException"):
            parts.append("it also fits the special summer graduation exception")

        text = ". ".join(parts).strip()
        if not text.endswith("."):
            text += "."
        return text

    def plan_next_term(
        self,
        profile: StudentProfile,
        completed_override: Optional[Set[str]] = None,
        season_override: Optional[str] = None,
    ) -> TermPlan:
        completed_courses = set(completed_override if completed_override is not None else profile.completed_courses)
        season = (season_override or profile.start_season).lower()

        start_note: Optional[str] = None
        if season_override is None:
            resolved_season, _, start_note = self._resolve_planning_start(season, profile.include_summer)
            season = resolved_season

        if profile.is_fresh and season in {"fall", "spring"}:
            default_term = self._default_fresh_term(profile, completed_courses, season)
            if default_term is not None:
                if start_note:
                    default_term.notes.insert(0, start_note)
                return default_term

        candidates = self._eligible_candidates(completed_courses, profile, season)
        candidates.sort(
            key=lambda code: (
                -self._priority_score(code, completed_courses, profile.interests, season),
                self._default_sort_key(code),
            )
        )

        chosen: List[CourseChoice] = []
        notes: List[str] = []
        current_hours = 0
        remaining_group_slots = self._required_elective_slots(completed_courses)

        summer_rule = self.rules["registrationRules"]["summerSemester"]
        summer_count_limit = int(summer_rule["normalMaxCourses"])
        if season == "summer" and self.summer_special_exception_allowed(profile, completed_courses):
            summer_count_limit = int(summer_rule["specialGraduationMaxCourses"])
            notes.append("Special summer graduation exception is active, so up to 3 countable summer courses are allowed.")

        regular_hours_limit = self.max_regular_credit_hours(profile.gpa)
        if season != "summer":
            notes.append(f"Regular semester load is capped at {regular_hours_limit} credit hours for GPA {profile.gpa:.2f}.")
        else:
            notes.append(f"Summer countable course limit is {summer_count_limit}.")

        if start_note:
            notes.insert(0, start_note)

        countable_summer_courses = 0
        for code in candidates:
            course = self.course_map[code]
            credit_hours = self.course_credit_hours(code)
            special = self.rules["specialCourseRules"].get(code, {})
            countable_in_summer = special.get("summerCourseCountable", True)

            if course["courseType"] == "elective":
                group = course.get("electiveGroup")
                if remaining_group_slots[group] <= 0:
                    continue

            if season == "summer":
                if countable_in_summer and countable_summer_courses >= summer_count_limit:
                    continue
            else:
                if current_hours + credit_hours > regular_hours_limit:
                    continue

            reason_facts = self._build_reason_facts(code, completed_courses, profile, season)
            reason = self._reason_text_from_facts(reason_facts)

            chosen.append(
                CourseChoice(
                    code=code,
                    title=course["courseTitle"],
                    credit_hours=credit_hours,
                    reason=reason,
                    reason_facts=reason_facts,
                )
            )
            current_hours += credit_hours
            if season == "summer" and countable_in_summer:
                countable_summer_courses += 1
            if course["courseType"] == "elective":
                remaining_group_slots[course["electiveGroup"]] -= 1

        label = "Next " + season.capitalize() + " Term"
        return TermPlan(
            label=label,
            season=season,
            total_credit_hours=current_hours,
            courses=chosen,
            notes=notes,
        )

    def graduation_status(self, completed_courses: Set[str]) -> Dict[str, Any]:
        earned = self.earned_credits(completed_courses)
        electives = self.elective_progress(completed_courses)
        required_non_electives_done = self.required_non_electives.issubset(completed_courses)
        graduation_hours = int(self.rules["graduationRequirements"]["totalCreditHours"])
        elective_requirements = self.rules["electiveRules"]
        return {
            "earnedCredits": earned,
            "remainingCreditsTo160": max(0, graduation_hours - earned),
            "completedGroupA": electives["a"],
            "completedGroupB": electives["b"],
            "remainingGroupA": max(0, int(elective_requirements["groupA"]["requiredCount"]) - electives["a"]),
            "remainingGroupB": max(0, int(elective_requirements["groupB"]["requiredCount"]) - electives["b"]),
            "allRequiredNonElectivesDone": required_non_electives_done,
            "graduated": (
                earned >= graduation_hours
                and required_non_electives_done
                and electives["a"] >= int(elective_requirements["groupA"]["requiredCount"])
                and electives["b"] >= int(elective_requirements["groupB"]["requiredCount"])
            ),
        }

    def _next_season(self, current_season: str, include_summer: bool) -> str:
        if include_summer:
            order = ["fall", "spring", "summer"]
        else:
            order = ["fall", "spring"]
        idx = order.index(current_season.lower())
        return order[(idx + 1) % len(order)]

    def _current_term_from_date(self) -> Tuple[str, int]:
        now = datetime.now()
        if 1 <= now.month <= 5:
            return "spring", now.year
        if 6 <= now.month <= 8:
            return "summer", now.year
        return "fall", now.year

    def _future_terms_after_current(self, include_summer: bool, limit: int = 12) -> List[Tuple[str, int]]:
        current_season, current_year = self._current_term_from_date()
        season = self._next_season(current_season, include_summer)
        year = self._next_calendar_year(current_season, include_summer, current_year)

        terms: List[Tuple[str, int]] = []
        for _ in range(limit):
            terms.append((season, year))
            next_year = self._next_calendar_year(season, include_summer, year)
            season = self._next_season(season, include_summer)
            year = next_year
        return terms

    def _resolve_planning_start(self, requested_season: str, include_summer: bool) -> Tuple[str, int, Optional[str]]:
        requested = requested_season.lower().strip()
        current_season, current_year = self._current_term_from_date()

        future_terms = self._future_terms_after_current(include_summer, limit=12)
        next_available_season, next_available_year = future_terms[0]

        if requested == "summer" and not include_summer:
            note = (
                f"Summer is disabled, so planning begins from "
                f"{next_available_season.capitalize()} {next_available_year}."
            )
            return next_available_season, next_available_year, note

        if requested == current_season:
            note = (
                f"{current_season.capitalize()} {current_year} has already started, "
                f"so planning begins from {next_available_season.capitalize()} {next_available_year}."
            )
            return next_available_season, next_available_year, note

        for season, year in future_terms:
            if season == requested:
                return season, year, None

        return next_available_season, next_available_year, None

    def _season_start_month(self, season: str) -> int:
        mapping = {
            "spring": 2,
            "summer": 6,
            "fall": 9,
        }
        return mapping.get(season.lower(), 9)

    def _starting_calendar_year(self, season: str) -> int:
        now = datetime.now()
        season_month = self._season_start_month(season)
        if season_month >= now.month:
            return now.year
        return now.year + 1

    def _next_calendar_year(self, current_season: str, include_summer: bool, current_year: int) -> int:
        next_season = self._next_season(current_season, include_summer)
        if current_season.lower() == "fall" and next_season == "spring":
            return current_year + 1
        return current_year

    def _compact_course_line(self, code: str) -> str:
        course = self.course_map[code]
        prereqs = course.get("prerequisiteCodes", [])
        prereq_text = ", ".join(prereqs) if prereqs else "None"
        return (
            f"- {code} | {course['courseTitle']} | "
            f"{self.course_credit_hours(code)} CH | "
            f"Prereqs: {prereq_text}"
        )

    def _estimate_roadmap_completion(
        self,
        roadmap: List[TermPlan],
        profile: StudentProfile,
        start_season: str,
        start_year: int,
    ) -> Tuple[Optional[str], Optional[int], Dict[str, Any]]:
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        current_season = start_season
        current_year = start_year

        estimated_term: Optional[str] = None
        estimated_year: Optional[int] = None

        for term in roadmap:
            for item in term.courses:
                completed.add(item.code)

            status = self.graduation_status(completed)
            if status["graduated"]:
                estimated_term = current_season.capitalize()
                estimated_year = current_year
                return estimated_term, estimated_year, status

            next_year = self._next_calendar_year(current_season, profile.include_summer, current_year)
            current_season = self._next_season(current_season, profile.include_summer)
            current_year = next_year

        return None, None, self.graduation_status(completed)

    def build_roadmap(self, profile: StudentProfile) -> List[TermPlan]:
        completed_courses = set() if profile.is_fresh else set(profile.completed_courses)
        roadmap: List[TermPlan] = []

        current_season, current_year, _ = self._resolve_planning_start(
            profile.start_season.lower(),
            profile.include_summer,
        )

        max_terms = int(self.rules["roadmapRules"]["maxRoadmapTerms"])
        stagnant_turns = 0

        for _ in range(max_terms):
            status = self.graduation_status(completed_courses)
            if status["graduated"]:
                break

            term = self.plan_next_term(
                profile,
                completed_override=completed_courses,
                season_override=current_season,
            )
            term.label = f"{current_season.capitalize()} {current_year}"

            if not term.courses:
                stagnant_turns += 1
                term.notes.append("No eligible courses were found for this term.")
                roadmap.append(term)
                if stagnant_turns >= (3 if profile.include_summer else 2):
                    break
            else:
                stagnant_turns = 0
                roadmap.append(term)
                for course_choice in term.courses:
                    completed_courses.add(course_choice.code)

            next_year = self._next_calendar_year(current_season, profile.include_summer, current_year)
            current_season = self._next_season(current_season, profile.include_summer)
            current_year = next_year

        return roadmap

    def format_term_plan(self, term: TermPlan) -> str:
        lines = [f"{term.label}", "-" * len(term.label)]
        if term.notes:
            lines.extend(f"* {note}" for note in term.notes)
        if not term.courses:
            lines.append("No courses were selected for this term.")
            return "\n".join(lines)

        for idx, item in enumerate(term.courses, start=1):
            lines.append(f"{idx}. {item.code} - {item.title} ({item.credit_hours} CH)")
            lines.append(f"   Reason: {item.reason}")
        lines.append(f"Total credit hours in this term: {term.total_credit_hours}")
        return "\n".join(lines)

    def format_roadmap(self, roadmap: List[TermPlan], profile: StudentProfile) -> str:
        start_season, start_year, start_note = self._resolve_planning_start(
            profile.start_season.lower(),
            profile.include_summer,
        )

        estimated_term, estimated_year, final_status = self._estimate_roadmap_completion(
            roadmap,
            profile,
            start_season,
            start_year,
        )

        completed = set() if profile.is_fresh else set(profile.completed_courses)
        current_season = start_season
        current_year = start_year
        last_year: Optional[int] = None

        lines: List[str] = []
        lines.append("Roadmap Overview")
        lines.append("----------------")
        lines.append(f"Student: {profile.name or 'Not provided'}")
        lines.append(f"Expected graduation year: {profile.expected_graduation_year or 'Not provided'}")

        if estimated_term and estimated_year:
            lines.append(f"Earliest estimated graduation: {estimated_term} {estimated_year}")
            if profile.expected_graduation_year is not None:
                if estimated_year > profile.expected_graduation_year:
                    lines.append("Status: Target graduation year is not achievable with the current profile.")
                elif estimated_year < profile.expected_graduation_year:
                    lines.append("Status: You can graduate earlier than the expected graduation year.")
                else:
                    lines.append("Status: You are on track for the expected graduation year.")

        lines.append(f"Starting term: {start_season.capitalize()} {start_year}")
        if start_note:
            lines.append(start_note)
        lines.append("")

        for term in roadmap:
            if current_year != last_year:
                year_header = f"Year {current_year}"
                lines.append(year_header)
                lines.append("=" * len(year_header))
                last_year = current_year

            term_header = f"{current_season.capitalize()} {current_year}"
            lines.append(term_header)
            lines.append("-" * len(term_header))

            if not term.courses:
                lines.append("No courses selected for this term.")
            else:
                for item in term.courses:
                    lines.append(self._compact_course_line(item.code))

            for item in term.courses:
                completed.add(item.code)

            status_after_term = self.graduation_status(completed)
            lines.append(f"Term CH: {term.total_credit_hours}")
            lines.append(f"Remaining to graduation: {status_after_term['remainingCreditsTo160']}")
            lines.append("")

            next_year = self._next_calendar_year(current_season, profile.include_summer, current_year)
            current_season = self._next_season(current_season, profile.include_summer)
            current_year = next_year

        lines.append("Final Summary")
        lines.append("-------------")
        lines.append(f"Earned credits by the end of the roadmap: {final_status['earnedCredits']}")
        lines.append(f"Remaining credits to 160: {final_status['remainingCreditsTo160']}")
        lines.append(f"Completed Group A electives: {final_status['completedGroupA']}")
        lines.append(f"Completed Group B electives: {final_status['completedGroupB']}")
        lines.append(f"Graduation ready: {'Yes' if final_status['graduated'] else 'No'}")

        if estimated_term and estimated_year:
            lines.append(f"Estimated graduation term: {estimated_term} {estimated_year}")

        return "\n".join(lines).strip()

    def profile_summary(self, profile: StudentProfile) -> str:
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        earned = self.earned_credits(completed)
        stage = self.stage_name(earned)
        progress = self.elective_progress(completed)
        lines = [
            "Student Profile",
            "---------------",
            f"Name: {profile.name or 'Not provided'}",
            f"Fresh student: {'Yes' if profile.is_fresh else 'No'}",
            f"GPA: {profile.gpa:.2f}",
            f"Earned credits: {earned}",
            f"Stage: {stage}",
            f"Completed courses: {len(completed)}",
            f"Include summer: {'Yes' if profile.include_summer else 'No'}",
            f"Start season: {profile.start_season}",
            f"Expected graduation year: {profile.expected_graduation_year or 'Not provided'}",
            f"Interests: {', '.join(profile.interests) if profile.interests else 'None'}",
            f"Completed Group A electives: {progress['a']}",
            f"Completed Group B electives: {progress['b']}",
        ]
        return "\n".join(lines)
    
    def personal_profile_answer(self, question: str, profile: StudentProfile) -> Optional[str]:
        q = question.lower().strip()
        completed = set() if profile.is_fresh else set(profile.completed_courses)

        if "gpa" in q:
            return f"Your current GPA is {profile.gpa:.2f}."

        if "fresh" in q:
            return f"You are currently marked as {'a fresh student' if profile.is_fresh else 'not a fresh student'}."

        if "summer" in q and ("include" in q or "registered" in q or "enabled" in q or "roadmap" in q):
            return f"Summer terms are currently {'enabled' if profile.include_summer else 'disabled'} in your profile."

        if "start season" in q or ("season" in q and "start" in q):
            return f"Your current start season is {profile.start_season}."

        if "interest" in q:
            if profile.interests:
                return f"Your saved interests are: {', '.join(profile.interests)}."
            return "You do not have any saved interests yet."

        if "expected graduation year" in q or ("graduation year" in q and "expected" in q):
            if profile.expected_graduation_year is not None:
                return f"Your expected graduation year is {profile.expected_graduation_year}."
            return "You do not have an expected graduation year saved yet."

        if "completed courses" in q or "how many courses" in q or "completed how many" in q:
            return f"You currently have {len(completed)} completed course(s) saved in your profile."

        if "earned credits" in q or "credits do i have" in q:
            earned = self.earned_credits(completed)
            return f"You currently have {earned} earned credit hours based on your saved profile."

        if "my name" in q or "what is my name" in q:
            return f"Your saved name is {profile.name or 'not provided'}."

        return None

    def remaining_summary(self, profile: StudentProfile) -> str:
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        status = self.graduation_status(completed)
        missing_courses = self.missing_non_electives(completed)
        lines = [
            "Remaining Requirements",
            "----------------------",
            f"Earned credits: {status['earnedCredits']}",
            f"Remaining credits to 160: {status['remainingCreditsTo160']}",
            f"Remaining Group A electives: {status['remainingGroupA']}",
            f"Remaining Group B electives: {status['remainingGroupB']}",
            "",
            "Missing required non-elective courses:"
        ]
        if not missing_courses:
            lines.append("None")
        else:
            for code in missing_courses:
                course = self.course_map[code]
                lines.append(f"- {code} - {course['courseTitle']}")
        return "\n".join(lines)

    def eligible_courses_summary(self, profile: StudentProfile, season_override: Optional[str] = None) -> str:
        season = (season_override or profile.start_season).lower()
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        if profile.is_fresh and season in {"fall", "spring"}:
            fresh_term = self._default_fresh_term(profile, completed, season)
            if fresh_term:
                return self.format_term_plan(fresh_term)

        candidates = self._eligible_candidates(completed, profile, season)
        candidates.sort(key=lambda code: (-self._priority_score(code, completed, profile.interests, season), self._default_sort_key(code)))
        lines = [f"Eligible courses for {season.capitalize()}", "-" * (22 + len(season))]
        if not candidates:
            lines.append("No eligible courses found.")
            return "\n".join(lines)
        for code in candidates:
            course = self.course_map[code]
            lines.append(f"- {code} - {course['courseTitle']} ({self.course_credit_hours(code)} CH)")
        return "\n".join(lines)

    def course_details(self, query: str, profile: Optional[StudentProfile] = None) -> str:
        course = self.find_course(query)
        if not course:
            return f"I could not find a course matching '{query}'."
        completed = set()
        if profile and not profile.is_fresh:
            completed = set(profile.completed_courses)
        eligible, reasons = self.academically_eligible(course["courseCode"], completed)
        lines = [
            f"{course['courseCode']} - {course['courseTitle']}",
            "-" * (len(course["courseCode"]) + len(course["courseTitle"]) + 3),
            f"Arabic title: {course['courseTitleAr']}",
            f"Credit hours: {self.course_credit_hours(course['courseCode'])}",
            f"Type: {course['courseType']}",
            f"Prerequisites: {', '.join(course.get('prerequisiteCodes', [])) or 'None'}",
        ]
        if course.get("courseType") == "elective":
            lines.append(f"Elective group: {course.get('electiveGroup', '').upper()}")
        if profile:
            lines.append(f"Eligible now: {'Yes' if eligible else 'No'}")
            if reasons:
                lines.extend(f"- {reason}" for reason in reasons)
        return "\n".join(lines)

    def general_answer(self, question: str, profile: Optional[StudentProfile] = None) -> str:
        q = question.lower().strip()

        if "coding system" in q or "course code" in q:
            return self.content["courseCodingSystem"]["description"]

        if "overview" in q or "about cce" in q or "what is cce" in q:
            info = self.content["departmentOverview"]
            return (
                f"CCE overview: {info['overview'][0]}\n"
                f"Main industries: {', '.join(info['industries'])}"
            )

        if "vision" in q:
            return "CCE vision:\n- " + "\n- ".join(self.content["departmentOverview"]["vision"])

        if "mission" in q:
            return "CCE mission:\n- " + "\n- ".join(self.content["departmentOverview"]["mission"])

        if "objective" in q:
            return "CCE objectives:\n- " + "\n- ".join(self.content["departmentOverview"]["objectives"])

        if "graduate skill" in q or "skills" in q:
            return "Graduate skills:\n- " + "\n- ".join(self.content["departmentOverview"]["graduateSkills"])

        best_entry = None
        best_score = 0
        for entry in self.faq_entries:
            score = 0
            for token in set(re.findall(r"[a-zA-Z]+", q)):
                if token in entry["question"].lower() or token in entry["answer"].lower():
                    score += 1
            if score > best_score:
                best_entry = entry
                best_score = score

        if best_entry and best_score > 0:
            return best_entry["answer"]

        if "interest" in q or "elective" in q:
            categories = ", ".join(self.list_interest_categories())
            return f"Available interest categories are: {categories}"

        if profile:
            return self.profile_summary(profile)

        return "I did not find a direct answer in the built-in CCE content."

    def parse_course_list(self, raw: str) -> List[str]:
        raw = raw.replace(";", ",")
        return [item.strip().upper() for item in raw.split(",") if item.strip()]

    def add_completed_courses(self, profile: StudentProfile, raw: str) -> str:
        course_codes = self.parse_course_list(raw)
        valid, invalid = self.validate_completed_courses(course_codes)
        before = len(profile.completed_courses)
        profile.completed_courses.update(valid)
        added = len(profile.completed_courses) - before

        if added > 0 and profile.is_fresh:
            profile.is_fresh = False

        parts = [f"Added {added} course(s) to completed courses."]
        if invalid:
            parts.append("Unknown codes: " + ", ".join(invalid))
        return "\n".join(parts)

    def remove_completed_courses(self, profile: StudentProfile, raw: str) -> str:
        course_codes = self.parse_course_list(raw)
        removed = []
        for code in course_codes:
            if code in profile.completed_courses:
                profile.completed_courses.remove(code)
                removed.append(code)
        if not removed:
            return "No matching completed courses were removed."
        return "Removed: " + ", ".join(removed)

    def update_interests(self, profile: StudentProfile, raw: str) -> str:
        requested = [item.strip() for item in raw.split(",") if item.strip()]
        valid_names = self.list_interest_categories()
        accepted = [item for item in requested if item in valid_names]
        rejected = [item for item in requested if item not in valid_names]
        profile.interests = accepted
        lines = [f"Saved interests: {', '.join(accepted) if accepted else 'None'}"]
        if rejected:
            lines.append("Ignored unknown interests: " + ", ".join(rejected))
        return "\n".join(lines)
    
    def _profile_snapshot(self, profile: StudentProfile) -> Dict[str, Any]:
        completed = set() if profile.is_fresh else set(profile.completed_courses)
        return {
            "name": profile.name,
            "isFresh": profile.is_fresh,
            "gpa": profile.gpa,
            "earnedCredits": self.earned_credits(completed),
            "completedCoursesCount": len(completed),
            "includeSummer": profile.include_summer,
            "startSeason": profile.start_season,
            "expectedGraduationYear": profile.expected_graduation_year,
            "interests": list(profile.interests),
        }

    def _serialize_course_choice(self, item: CourseChoice) -> Dict[str, Any]:
        course = self.course_map.get(item.code, {})
        return {
            "code": item.code,
            "title": item.title,
            "creditHours": item.credit_hours,
            "reason": item.reason,
            "reasonFacts": item.reason_facts or {},
            "courseType": course.get("courseType"),
            "electiveGroup": course.get("electiveGroup"),
            "prerequisites": course.get("prerequisiteCodes", []),
            "defaultPlanSemesterIndex": self.default_course_position.get(item.code),
        }

    def build_plan_explanation_context(self, profile: StudentProfile, term: TermPlan) -> Dict[str, Any]:
        return {
            "type": "plan",
            "label": term.label,
            "season": term.season,
            "notes": list(term.notes),
            "totalCreditHours": term.total_credit_hours,
            "profile": self._profile_snapshot(profile),
            "courses": [self._serialize_course_choice(item) for item in term.courses],
        }

    def build_roadmap_explanation_context(
        self,
        profile: StudentProfile,
        roadmap: List[TermPlan],
    ) -> Dict[str, Any]:
        terms_payload = []
        completed = set() if profile.is_fresh else set(profile.completed_courses)

        for term in roadmap:
            terms_payload.append(
                {
                    "label": term.label,
                    "season": term.season,
                    "notes": list(term.notes),
                    "totalCreditHours": term.total_credit_hours,
                    "courses": [self._serialize_course_choice(item) for item in term.courses],
                }
            )
            for item in term.courses:
                completed.add(item.code)

        return {
            "type": "roadmap",
            "profile": self._profile_snapshot(profile),
            "terms": terms_payload,
            "finalStatus": self.graduation_status(completed),
        }

    def deterministic_general_answer(self, question: str, profile: Optional[StudentProfile] = None) -> Optional[str]:
        q = question.lower().strip()

        if "coding system" in q or "course code" in q:
            return self.content["courseCodingSystem"]["description"]

        if "overview" in q or "about cce" in q or "what is cce" in q:
            info = self.content["departmentOverview"]
            return (
                f"CCE overview: {info['overview'][0]}\n"
                f"Main industries: {', '.join(info['industries'])}"
            )

        if "vision" in q:
            return "CCE vision:\n- " + "\n- ".join(self.content["departmentOverview"]["vision"])

        if "mission" in q:
            return "CCE mission:\n- " + "\n- ".join(self.content["departmentOverview"]["mission"])

        if "objective" in q or "objectives" in q:
            return "CCE objectives:\n- " + "\n- ".join(self.content["departmentOverview"]["objectives"])

        if "graduate skill" in q or "skills" in q:
            return "Graduate skills:\n- " + "\n- ".join(self.content["departmentOverview"]["graduateSkills"])

        best_entry = None
        best_score = 0
        query_tokens = set(re.findall(r"\w+", q, flags=re.UNICODE))

        for entry in self.faq_entries:
            haystack = f"{entry['question']} {entry['answer']}".lower()
            haystack_tokens = set(re.findall(r"\w+", haystack, flags=re.UNICODE))
            score = len(query_tokens & haystack_tokens)
            if score > best_score:
                best_entry = entry
                best_score = score

        if best_entry and best_score > 0:
            return best_entry["answer"]

        if "interest" in q or "elective" in q:
            categories = ", ".join(self.list_interest_categories())
            return f"Available interest categories are: {categories}"

        return None

    def general_answer(self, question: str, profile: Optional[StudentProfile] = None) -> str:
        answer = self.deterministic_general_answer(question, profile)
        if answer:
            return answer
        return "I could not find a grounded answer in the current CCE dataset."
