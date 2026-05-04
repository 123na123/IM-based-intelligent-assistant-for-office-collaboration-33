from app.skills.builtin_lark_skills import get_builtin_lark_skills
from app.skills.schemas import Skill


class SkillRegistry:
    """In-memory registry for first-stage built-in skills."""

    def __init__(self) -> None:
        self._skills = {skill.name: skill for skill in get_builtin_lark_skills()}

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def list_all(self) -> list[Skill]:
        return list(self._skills.values())

    def list_by_domain(self, domain: str) -> list[Skill]:
        return [skill for skill in self._skills.values() if skill.domain == domain]

    def validate_skill_name(self, name: str) -> bool:
        return name in self._skills

    def to_prompt_block(self, skills: list[Skill]) -> str:
        lines: list[str] = []
        for skill in skills:
            lines.append(
                "\n".join(
                    [
                        f"- name: {skill.name}",
                        f"  domain: {skill.domain}",
                        f"  risk: {skill.risk_level}, requires_confirmation: {skill.requires_confirmation}",
                        f"  when_to_use: {skill.when_to_use}",
                        f"  input_schema: {skill.input_schema}",
                    ]
                )
            )
        return "\n".join(lines)
