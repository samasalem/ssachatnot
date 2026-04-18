from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from engine import AdvisorEngine, StudentProfile


class ProfileValidator:
    def __init__(self, engine: AdvisorEngine) -> None:
        self.engine = engine

    def _estimate_completion_year(self, profile: StudentProfile) -> Optional[int]:
        """
        Build a roadmap using the current engine logic, then estimate the actual
        graduation year from that roadmap. Returns None if estimation is unavailable.
        """
        try:
            roadmap = self.engine.build_roadmap(profile)
            start_season, start_year, _ = self.engine._resolve_planning_start(
                profile.start_season.lower(),
                profile.include_summer,
            )
            _, estimated_year, _ = self.engine._estimate_roadmap_completion(
                roadmap,
                profile,
                start_season,
                start_year,
            )
            return estimated_year
        except Exception:
            return None

    def validate(self, profile: StudentProfile) -> Dict[str, Any]:
        warnings: List[str] = []
        rejected_fields: Dict[str, str] = {}

        # 1) Name validation
        if not profile.name or not profile.name.strip():
            rejected_fields["name"] = "Name is required."

        # 2) Fresh student rules
        if profile.is_fresh:
            if profile.completed_courses:
                rejected_fields["completed_courses"] = (
                    "Fresh student cannot have completed courses."
                )
            if float(profile.gpa) != 0.0:
                rejected_fields["gpa"] = (
                    "Fresh student must have GPA = 0.0 at registration."
                )

        # 3) GPA validation
        if profile.gpa < 0:
            rejected_fields["gpa"] = "GPA cannot be negative."
        elif profile.gpa > 4.0:
            warnings.append(
                "GPA is greater than 4.0. Please make sure your grading scale is correct."
            )

        if not profile.is_fresh and profile.gpa == 0.0:
            warnings.append(
                "Non-fresh student has GPA = 0.0. Please confirm that this is correct."
            )

        # 4) Season validation
        allowed_seasons = {"fall", "spring", "summer"}
        if profile.start_season not in allowed_seasons:
            rejected_fields["start_season"] = (
                "Start season must be one of: fall, spring, summer."
            )

        if profile.start_season == "summer" and not profile.include_summer:
            rejected_fields["start_season"] = (
                "Start season cannot be summer while summer terms are disabled."
            )

        # 5) Completed courses validation
        completed_list = sorted(set(profile.completed_courses))
        valid_courses, invalid_courses = self.engine.validate_completed_courses(completed_list)

        if invalid_courses:
            rejected_fields["completed_courses"] = (
                "Unknown course codes: " + ", ".join(invalid_courses)
            )

        profile.completed_courses = valid_courses

        if not profile.is_fresh and len(profile.completed_courses) == 0:
            warnings.append("Non-fresh student has no completed courses saved.")

        # 6) Interests validation
        valid_interest_names = set(self.engine.list_interest_categories())
        cleaned_interests: List[str] = []
        invalid_interests: List[str] = []

        for item in profile.interests:
            normalized = item.strip()
            if not normalized:
                continue
            if normalized in valid_interest_names:
                cleaned_interests.append(normalized)
            else:
                invalid_interests.append(normalized)

        if invalid_interests:
            rejected_fields["interests"] = (
                "Unknown interests: " + ", ".join(invalid_interests)
            )

        profile.interests = cleaned_interests

        if not profile.interests:
            warnings.append(
                "No interests are saved. Elective recommendations may be less personalized."
            )

        # 7) Expected graduation year validation
        current_year = datetime.now().year
        if profile.expected_graduation_year is not None:
            # Case A: target year is in the past -> reject
            if profile.expected_graduation_year < current_year:
                rejected_fields["expected_graduation_year"] = (
                    f"Expected graduation year cannot be in the past. Current year is {current_year}."
                )
            # very far future -> warning
            elif profile.expected_graduation_year > current_year + 10:
                warnings.append(
                    "Expected graduation year seems very far in the future. Please confirm it."
                )

        # 8) Helpful warnings based on earned credits
        earned = self.engine.earned_credits(profile.completed_courses)

        if profile.is_fresh and earned > 0:
            rejected_fields["is_fresh"] = (
                "Fresh student cannot already have earned credit hours."
            )

        if not profile.is_fresh and earned == 0:
            warnings.append(
                "This non-fresh profile currently has 0 earned credit hours."
            )

        # 9) Feasibility warning for expected graduation year
        # Only run if there is no hard rejection so far and the target year exists.
        if not rejected_fields and profile.expected_graduation_year is not None:
            estimated_year = self._estimate_completion_year(profile)
            if estimated_year is not None and estimated_year > profile.expected_graduation_year:
                warnings.append(
                    f"The current academic state does not support graduation by {profile.expected_graduation_year}. "
                    f"The earliest estimated graduation year is {estimated_year}."
                )

        accepted = len(rejected_fields) == 0

        if accepted:
            message = "Profile is valid and ready to be saved."
        else:
            message = "Profile has conflicts that must be fixed before saving."

        return {
            "accepted": accepted,
            "warnings": warnings,
            "rejected_fields": rejected_fields,
            "message": message,
        }