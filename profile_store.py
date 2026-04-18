from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from engine import StudentProfile


class ProfileStore:
    def __init__(self, file_path: str | Path = "data/profiles.json") -> None:
        self.file_path = Path(file_path)
        self._ensure_file()

    def _ensure_file(self) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self._save_data({"profiles": {}})

    def _load_data(self) -> Dict[str, Any]:
        self._ensure_file()
        try:
            with self.file_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return {"profiles": {}}
            if "profiles" not in data or not isinstance(data["profiles"], dict):
                data["profiles"] = {}
            return data
        except Exception:
            return {"profiles": {}}

    def _save_data(self, data: Dict[str, Any]) -> None:
        with self.file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _normalize_name(self, name: str) -> str:
        return " ".join(name.strip().lower().split())

    def profile_to_dict(
        self,
        profile: StudentProfile,
        *,
        created_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        return {
            "name": profile.name,
            "is_fresh": profile.is_fresh,
            "gpa": profile.gpa,
            "completed_courses": sorted(profile.completed_courses),
            "expected_graduation_year": profile.expected_graduation_year,
            "include_summer": profile.include_summer,
            "interests": list(profile.interests),
            "start_season": profile.start_season,
            "created_at": created_at or now,
            "updated_at": now,
        }

    def dict_to_profile(self, data: Dict[str, Any]) -> StudentProfile:
        return StudentProfile(
            name=data.get("name"),
            is_fresh=bool(data.get("is_fresh", False)),
            gpa=float(data.get("gpa", 0.0)),
            completed_courses=set(data.get("completed_courses", [])),
            expected_graduation_year=data.get("expected_graduation_year"),
            include_summer=bool(data.get("include_summer", False)),
            interests=list(data.get("interests", [])),
            start_season=str(data.get("start_season", "fall")).lower(),
        )

    def find_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        key = self._normalize_name(name)
        data = self._load_data()
        return data["profiles"].get(key)

    def load_profile(self, name: str) -> Optional[StudentProfile]:
        raw = self.find_by_name(name)
        if not raw:
            return None
        return self.dict_to_profile(raw)

    def save_profile(self, profile: StudentProfile) -> None:
        if not profile.name or not profile.name.strip():
            raise ValueError("Profile name is required before saving.")

        data = self._load_data()
        key = self._normalize_name(profile.name)

        if key in data["profiles"]:
            raise ValueError(f"Profile '{profile.name}' already exists. Use update_profile instead.")

        data["profiles"][key] = self.profile_to_dict(profile)
        self._save_data(data)

    def update_profile(self, profile: StudentProfile) -> None:
        if not profile.name or not profile.name.strip():
            raise ValueError("Profile name is required before updating.")

        data = self._load_data()
        key = self._normalize_name(profile.name)

        existing = data["profiles"].get(key)
        created_at = existing.get("created_at") if isinstance(existing, dict) else None

        data["profiles"][key] = self.profile_to_dict(profile, created_at=created_at)
        self._save_data(data)

    def save_or_update_profile(self, profile: StudentProfile) -> None:
        if not profile.name or not profile.name.strip():
            raise ValueError("Profile name is required before saving.")

        data = self._load_data()
        key = self._normalize_name(profile.name)

        existing = data["profiles"].get(key)
        created_at = existing.get("created_at") if isinstance(existing, dict) else None

        data["profiles"][key] = self.profile_to_dict(profile, created_at=created_at)
        self._save_data(data)

    def list_profile_names(self) -> list[str]:
        data = self._load_data()
        return [item.get("name", key) for key, item in data["profiles"].items()]

    def delete_profile(self, name: str) -> bool:
        key = self._normalize_name(name)
        data = self._load_data()
        if key not in data["profiles"]:
            return False
        del data["profiles"][key]
        self._save_data(data)
        return True