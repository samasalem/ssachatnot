from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List


class JsonRetriever:
    def __init__(self, data_dir: str | Path = "data") -> None:
        self.data_dir = Path(data_dir)
        self.content = self._load_json("content.json")
        self.rules = self._load_json("rules.json")
        self.courses = self._load_json("courses.json")
        self.default_plan = self._load_json("default_plan.json")
        self.course_map = {item["courseCode"].upper(): item for item in self.courses}
        self.general_chunks = self._build_general_chunks()

    def _load_json(self, name: str) -> Any:
        with (self.data_dir / name).open("r", encoding="utf-8") as f:
            return json.load(f)

    def _tokenize(self, text: str) -> List[str]:
        return re.findall(r"\w+", text.lower(), flags=re.UNICODE)

    def _score(self, query: str, text: str) -> int:
        query_tokens = set(self._tokenize(query))
        text_tokens = set(self._tokenize(text))
        if not query_tokens or not text_tokens:
            return 0

        overlap = len(query_tokens & text_tokens)
        if overlap == 0:
            return 0

        score = overlap
        if query.lower() in text.lower():
            score += 3
        return score

    def _build_general_chunks(self) -> List[Dict[str, Any]]:
        chunks: List[Dict[str, Any]] = []

        for item in self.content.get("faq", []):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "faq",
                    "title": item["question"],
                    "content": item["answer"],
                }
            )

        overview = self.content.get("departmentOverview", {})
        if overview.get("overview"):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "overview",
                    "title": "CCE Overview",
                    "content": " ".join(overview["overview"]),
                }
            )
        if overview.get("vision"):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "vision",
                    "title": "CCE Vision",
                    "content": " ".join(overview["vision"]),
                }
            )
        if overview.get("mission"):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "mission",
                    "title": "CCE Mission",
                    "content": " ".join(overview["mission"]),
                }
            )
        if overview.get("objectives"):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "objectives",
                    "title": "CCE Objectives",
                    "content": " ".join(overview["objectives"]),
                }
            )
        if overview.get("graduateSkills"):
            chunks.append(
                {
                    "source": "content.json",
                    "kind": "graduate_skills",
                    "title": "Graduate Skills",
                    "content": " ".join(overview["graduateSkills"]),
                }
            )

        general_rules = self.rules.get("generalRules", {})
        chunks.append(
            {
                "source": "rules.json",
                "kind": "rule",
                "title": "Maximum allowed absence",
                "content": f"The maximum allowed absence is {general_rules.get('attendanceMaxAbsencePercent', 'unknown')} percent.",
            }
        )
        chunks.append(
            {
                "source": "rules.json",
                "kind": "rule",
                "title": "Withdrawal deadline",
                "content": f"Students cannot withdraw after {general_rules.get('cannotWithdrawAfterWeeks', 'unknown')} weeks from semester start.",
            }
        )
        chunks.append(
            {
                "source": "rules.json",
                "kind": "rule",
                "title": "Retake maximum grade",
                "content": f"If a course is retaken, the maximum grade is {general_rules.get('retakeMaxGrade', 'unknown')}.",
            }
        )
        chunks.append(
            {
                "source": "rules.json",
                "kind": "rule",
                "title": "Maximum courses for grade improvement",
                "content": f"The maximum number of courses for grade improvement is {general_rules.get('maxCoursesForImprovement', 'unknown')}.",
            }
        )

        grad = self.rules.get("graduationRequirements", {})
        chunks.append(
            {
                "source": "rules.json",
                "kind": "graduation",
                "title": "Graduation requirements",
                "content": (
                    f"Graduation requires {grad.get('totalCreditHours', 'unknown')} credit hours "
                    f"and {grad.get('graduationProjectsRequired', 'unknown')} graduation projects."
                ),
            }
        )

        regular_rules = self.rules.get("registrationRules", {}).get("regularSemester", [])
        if regular_rules:
            lines = []
            for rule in regular_rules:
                min_gpa = rule.get("minGPAInclusive", "-inf")
                max_gpa = rule.get("maxGPAExclusive", "inf")
                max_ch = rule.get("maxCreditHours", "unknown")
                lines.append(f"GPA range {min_gpa} to {max_gpa}: maximum {max_ch} credit hours.")
            chunks.append(
                {
                    "source": "rules.json",
                    "kind": "registration",
                    "title": "Regular semester load rules",
                    "content": " ".join(lines),
                }
            )

        summer = self.rules.get("registrationRules", {}).get("summerSemester", {})
        chunks.append(
            {
                "source": "rules.json",
                "kind": "summer",
                "title": "Summer semester rules",
                "content": (
                    f"Summer normally allows {summer.get('normalMaxCourses', 'unknown')} countable courses. "
                    f"A special graduation case can allow {summer.get('specialGraduationMaxCourses', 'unknown')} countable courses."
                ),
            }
        )

        elective_rules = self.rules.get("electiveRules", {})
        chunks.append(
            {
                "source": "rules.json",
                "kind": "electives",
                "title": "Elective rules",
                "content": (
                    f"Group A electives open after {elective_rules.get('groupA', {}).get('minCompletedCredits', 'unknown')} earned credits "
                    f"and require {elective_rules.get('groupA', {}).get('requiredCount', 'unknown')} courses. "
                    f"Group B electives open after {elective_rules.get('groupB', {}).get('minCompletedCredits', 'unknown')} earned credits "
                    f"and require {elective_rules.get('groupB', {}).get('requiredCount', 'unknown')} courses."
                ),
            }
        )

        return chunks

    def retrieve_general_context(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        scored: List[Dict[str, Any]] = []

        for chunk in self.general_chunks:
            score = self._score(query, f"{chunk['title']} {chunk['content']}")
            if score > 0:
                scored.append({**chunk, "score": score})

        query_upper = query.strip().upper()
        if query_upper in self.course_map:
            course = self.course_map[query_upper]
            scored.append(
                {
                    "source": "courses.json",
                    "kind": "course",
                    "title": f"{course['courseCode']} - {course['courseTitle']}",
                    "content": (
                        f"Course code: {course['courseCode']}. "
                        f"Title: {course['courseTitle']}. "
                        f"Credit hours: {course.get('creditHours', 0)}. "
                        f"Type: {course.get('courseType', 'unknown')}. "
                        f"Prerequisites: {', '.join(course.get('prerequisiteCodes', [])) or 'None'}."
                    ),
                    "score": 100,
                }
            )
        else:
            for course in self.courses:
                text = f"{course['courseCode']} {course['courseTitle']} {course.get('courseTitleAr', '')}"
                score = self._score(query, text)
                if score > 0:
                    scored.append(
                        {
                            "source": "courses.json",
                            "kind": "course",
                            "title": f"{course['courseCode']} - {course['courseTitle']}",
                            "content": (
                                f"Course code: {course['courseCode']}. "
                                f"Title: {course['courseTitle']}. "
                                f"Credit hours: {course.get('creditHours', 0)}. "
                                f"Type: {course.get('courseType', 'unknown')}. "
                                f"Prerequisites: {', '.join(course.get('prerequisiteCodes', [])) or 'None'}."
                            ),
                            "score": score,
                        }
                    )

        scored.sort(key=lambda item: (-int(item["score"]), item["title"]))
        return scored[:limit]

    def retrieve_plan_explanation_context(
        self,
        explanation_context: Dict[str, Any],
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        season = str(explanation_context.get("season", "")).lower()
        courses = explanation_context.get("courses", [])

        for item in courses:
            code = str(item.get("code", "")).upper()
            course = self.course_map.get(code)
            if not course:
                continue

            results.append(
                {
                    "source": "courses.json",
                    "kind": "course",
                    "title": f"{course['courseCode']} - {course['courseTitle']}",
                    "content": (
                        f"Course code: {course['courseCode']}. "
                        f"Type: {course.get('courseType', 'unknown')}. "
                        f"Credit hours: {course.get('creditHours', 0)}. "
                        f"Prerequisites: {', '.join(course.get('prerequisiteCodes', [])) or 'None'}."
                    ),
                    "score": 50,
                }
            )

            for term in self.default_plan:
                for entry in term.get("items", []):
                    if entry.get("kind") == "course" and str(entry.get("courseCode", "")).upper() == code:
                        results.append(
                            {
                                "source": "default_plan.json",
                                "kind": "default_plan",
                                "title": f"Default plan placement for {code}",
                                "content": (
                                    f"{code} appears in {term['termId']} "
                                    f"({term['season']}, semester index {term['semesterIndex']})."
                                ),
                                "score": 40,
                            }
                        )
                        break

        profile = explanation_context.get("profile", {})
        gpa = profile.get("gpa")
        if gpa is not None:
            regular_rules = self.rules.get("registrationRules", {}).get("regularSemester", [])
            lines = []
            for rule in regular_rules:
                min_gpa = rule.get("minGPAInclusive", "-inf")
                max_gpa = rule.get("maxGPAExclusive", "inf")
                max_ch = rule.get("maxCreditHours", "unknown")
                lines.append(f"GPA range {min_gpa} to {max_gpa}: maximum {max_ch} credit hours.")
            results.append(
                {
                    "source": "rules.json",
                    "kind": "registration",
                    "title": "Regular semester load rules",
                    "content": " ".join(lines),
                    "score": 35,
                }
            )

        if season == "summer":
            summer = self.rules.get("registrationRules", {}).get("summerSemester", {})
            results.append(
                {
                    "source": "rules.json",
                    "kind": "summer",
                    "title": "Summer semester rules",
                    "content": (
                        f"Summer normally allows {summer.get('normalMaxCourses', 'unknown')} countable courses. "
                        f"A special graduation case can allow {summer.get('specialGraduationMaxCourses', 'unknown')} countable courses."
                    ),
                    "score": 35,
                }
            )

        if any(str(item.get("courseType", "")).lower() == "elective" for item in courses):
            elective_rules = self.rules.get("electiveRules", {})
            results.append(
                {
                    "source": "rules.json",
                    "kind": "electives",
                    "title": "Elective rules",
                    "content": (
                        f"Group A electives open after {elective_rules.get('groupA', {}).get('minCompletedCredits', 'unknown')} earned credits "
                        f"and require {elective_rules.get('groupA', {}).get('requiredCount', 'unknown')} courses. "
                        f"Group B electives open after {elective_rules.get('groupB', {}).get('minCompletedCredits', 'unknown')} earned credits "
                        f"and require {elective_rules.get('groupB', {}).get('requiredCount', 'unknown')} courses."
                    ),
                    "score": 35,
                }
            )

        return results[:limit]