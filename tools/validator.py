"""
Shared constants, 30-section framework metadata, and Quality Control Validator
for NCERT Complete AI Notes (schema_version 1.0).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

MANDATORY_DISCLAIMER = (
    "These study notes, explanations, and answers are AI-generated using ChatGPT. "
    "They are provided for educational and revision purposes only. While efforts have been "
    "made to ensure accuracy, some information or answers may contain errors. Students are "
    "advised to verify answers with their NCERT textbooks and teachers. These notes are not "
    "an official NCERT publication."
)

ALLOWED_SECTION_TYPES = {
    "chapter_introduction",
    "learning_objectives",
    "detailed_explanation",
    "topic_wise_explanation",
    "important_definitions",
    "key_concepts",
    "important_points",
    "vocabulary_meanings",
    "textbook_questions_answers",
    "one_word_questions",
    "very_short_answer_questions",
    "short_answer_questions",
    "long_answer_questions",
    "fill_in_the_blanks",
    "multiple_choice_questions",
    "true_or_false",
    "match_the_following",
    "important_diagrams_labels",
    "tables_and_comparisons",
    "formulas_and_calculations",
    "solved_examples",
    "activities_and_experiments",
    "grammar_and_language_practice",
    "map_work_and_timeline",
    "application_based_questions",
    "higher_order_thinking_questions",
    "reading_comprehension",
    "chapter_revision_notes",
    "practice_worksheet",
    "chapter_quiz_answer_key",
}


class ValidationReport:
    def __init__(self, path: str = "") -> None:
        self.path = path
        self.errors: List[str] = []
        self.warnings: List[str] = []

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "valid": self.is_valid,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def slugify_subject(subject: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (subject or "general").strip().lower()).strip("-")
    return slug or "general"


def build_chapter_id(class_num: int, subject: str, chapter_num: int) -> str:
    return f"class-{int(class_num):02d}-{slugify_subject(subject)}-chapter-{int(chapter_num):02d}"


def check_simple_arithmetic_consistency(text: str) -> List[str]:
    """
    Lightweight sanity check for simple numeric equalities like '2 + 3 = 6' in maths notes.
    Only evaluates pure integer arithmetic on the left of '=' so algebraic formulas aren't flagged.
    """
    issues: List[str] = []
    for match in re.finditer(r"(?<![a-zA-Z0-9_])(\d+\s*[+\-*]\s*\d+)\s*=\s*(-?\d+)(?![a-zA-Z0-9_.])", text):
        expr, rhs = match.group(1), match.group(2)
        try:
            lhs_val = eval(expr, {"__builtins__": {}}, {})
            if int(lhs_val) != int(rhs):
                issues.append(f"Possible arithmetic mismatch: '{expr} = {rhs}' (expected {lhs_val})")
        except Exception:
            pass
    return issues


def validate_chapter_dict(data: Dict[str, Any], source_label: str = "") -> ValidationReport:
    report = ValidationReport(source_label)

    required_top = [
        "id", "schema_version", "class", "subject", "chapter_number",
        "chapter_title", "textbook", "language", "status", "verified",
        "content_version", "disclaimer", "source", "sections"
    ]
    for key in required_top:
        if key not in data:
            report.errors.append(f"Missing required top-level field: '{key}'")

    if data.get("schema_version") != "1.0":
        report.errors.append(f"schema_version must be '1.0', found '{data.get('schema_version')}'")

    cls = data.get("class")
    if not isinstance(cls, int) or not (1 <= cls <= 12):
        report.errors.append(f"'class' must be integer 1..12, found '{cls}'")

    ch_num = data.get("chapter_number")
    if not isinstance(ch_num, int) or ch_num < 1:
        report.errors.append(f"'chapter_number' must be integer >= 1, found '{ch_num}'")

    if not isinstance(data.get("chapter_title"), str) or len(data.get("chapter_title", "").strip()) < 2:
        report.errors.append("'chapter_title' must be a non-empty string")

    if not isinstance(data.get("subject"), str) or len(data.get("subject", "").strip()) < 2:
        report.errors.append("'subject' must be a non-empty string")

    if data.get("status") not in ("draft", "published"):
        report.errors.append("'status' must be 'draft' or 'published'")

    if not isinstance(data.get("verified"), bool):
        report.errors.append("'verified' must be boolean (false for unreviewed AI content)")

    cv = data.get("content_version")
    if not isinstance(cv, int) or cv < 1:
        report.errors.append("'content_version' must be integer >= 1")

    if data.get("disclaimer") != MANDATORY_DISCLAIMER:
        report.errors.append("Mandatory exact ChatGPT educational disclaimer is missing or modified")

    # Source reference validation
    source = data.get("source")
    if not isinstance(source, dict):
        report.errors.append("'source' must be an object with pdf_url, page_start, page_end")
    else:
        pdf_url = str(source.get("pdf_url", "") or "").strip()
        if not pdf_url:
            report.warnings.append("source.pdf_url is empty")
        elif not pdf_url.startswith(("http://", "https://")):
            report.errors.append(f"Invalid source.pdf_url: '{pdf_url}'")
        p_start, p_end = source.get("page_start"), source.get("page_end")
        if p_start is not None and p_end is not None and p_start > p_end:
            report.errors.append(f"source.page_start ({p_start}) cannot exceed page_end ({p_end})")

    # Sections validation
    sections = data.get("sections")
    if not isinstance(sections, list) or len(sections) == 0:
        report.errors.append("'sections' must be a non-empty array")
        return report

    seen_section_ids = set()
    seen_questions = set()

    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            report.errors.append(f"sections[{idx}] must be an object")
            continue

        sid = str(sec.get("section_id", "")).strip()
        stype = str(sec.get("section_type", "")).strip()
        stitle = str(sec.get("title", "")).strip()

        if not sid:
            report.errors.append(f"sections[{idx}] missing section_id")
        elif sid in seen_section_ids:
            report.errors.append(f"Duplicate section_id detected: '{sid}'")
        else:
            seen_section_ids.add(sid)

        if stype not in ALLOWED_SECTION_TYPES:
            report.errors.append(f"sections[{idx}] invalid section_type: '{stype}'")
        if not stitle:
            report.errors.append(f"sections[{idx}] missing title")

        # Validate Q&A items
        for q_idx, qa in enumerate(sec.get("qa_items") or []):
            q_txt = str(qa.get("question", "")).strip()
            a_txt = str(qa.get("answer", "")).strip()
            if not q_txt:
                report.errors.append(f"{sid}.qa_items[{q_idx}] missing question")
            if not a_txt:
                report.errors.append(f"{sid}.qa_items[{q_idx}] missing answer")
            q_norm = re.sub(r"\s+", " ", q_txt.lower())
            if q_norm:
                if q_norm in seen_questions:
                    report.warnings.append(f"Duplicate question across sections: '{q_txt[:60]}...'")
                seen_questions.add(q_norm)

        # Validate MCQs
        for m_idx, mcq in enumerate(sec.get("mcqs") or []):
            mq = str(mcq.get("question", "")).strip()
            opts = mcq.get("options")
            ans_idx = mcq.get("correct_index")
            exp = str(mcq.get("explanation", "")).strip()
            if not mq:
                report.errors.append(f"{sid}.mcqs[{m_idx}] missing question")
            if not isinstance(opts, list) or not (2 <= len(opts) <= 6) or any(not str(o).strip() for o in opts):
                report.errors.append(f"{sid}.mcqs[{m_idx}] must have 2..6 non-empty options")
            if not isinstance(ans_idx, int) or not (0 <= ans_idx < (len(opts) if isinstance(opts, list) else 0)):
                report.errors.append(f"{sid}.mcqs[{m_idx}] correct_index must match option index")
            if not exp:
                report.warnings.append(f"{sid}.mcqs[{m_idx}] missing explanation")
            if isinstance(cls, int) and cls <= 2 and len(mq.split()) > 32:
                report.warnings.append(f"{sid}.mcqs[{m_idx}] sentence may be too complex for Class {cls}")

        # Validate True/False
        for tf_idx, tf in enumerate(sec.get("true_false_items") or []):
            if not str(tf.get("statement", "")).strip():
                report.errors.append(f"{sid}.true_false_items[{tf_idx}] missing statement")
            if not isinstance(tf.get("is_true"), bool):
                report.errors.append(f"{sid}.true_false_items[{tf_idx}] is_true must be boolean")
            if not str(tf.get("explanation", "")).strip():
                report.warnings.append(f"{sid}.true_false_items[{tf_idx}] missing explanation")

        # Validate Match pairs
        for mp_idx, mp in enumerate(sec.get("match_pairs") or []):
            if not str(mp.get("left", "")).strip() or not str(mp.get("right", "")).strip():
                report.errors.append(f"{sid}.match_pairs[{mp_idx}] requires non-empty left and right")

        # Validate Diagrams
        for d_idx, diag in enumerate(sec.get("diagrams") or []):
            if not str(diag.get("title", "")).strip() or not str(diag.get("description", "")).strip():
                report.errors.append(f"{sid}.diagrams[{d_idx}] requires title and description")
            if not isinstance(diag.get("labels"), list) or len(diag["labels"]) == 0:
                report.warnings.append(f"{sid}.diagrams[{d_idx}] has no labels list")

        # Maths calculation consistency check
        for ex in (sec.get("solved_examples") or []):
            for line in (ex.get("steps") or []):
                for issue in check_simple_arithmetic_consistency(str(line)):
                    report.warnings.append(f"{sid}: {issue}")

    return report


def validate_file(file_path: Path) -> ValidationReport:
    report = ValidationReport(str(file_path))
    try:
        raw = file_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            report.errors.append("Root JSON must be an object")
            return report
        return validate_chapter_dict(data, str(file_path))
    except Exception as exc:
        report.errors.append(f"Invalid JSON: {exc}")
        return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate NCERT 30-Section Chapter Notes JSON files.")
    parser.add_argument("--file", help="Validate a single chapter JSON file")
    parser.add_argument("--repo-dir", help="Validate all class-*/**/*.json files in content repository")
    parser.add_argument("--fail-on-error", action="store_true", help="Exit with code 1 if any error is found")
    args = parser.parse_args()

    targets: List[Path] = []
    if args.file:
        targets.append(Path(args.file))
    elif args.repo_dir:
        repo = Path(args.repo_dir)
        targets.extend(sorted(repo.glob("class-*/*/*.json")))
    else:
        parser.error("Provide --file or --repo-dir")

    has_error = False
    for path in targets:
        res = validate_file(path)
        status = "PASS" if res.is_valid else "FAIL"
        print(f"[{status}] {path} (errors={len(res.errors)}, warnings={len(res.warnings)})")
        for err in res.errors:
            print(f"  ERROR: {err}")
        for warn in res.warnings:
            print(f"  WARN:  {warn}")
        if not res.is_valid:
            has_error = True

    if has_error and args.fail_on_error:
        sys.exit(1)


if __name__ == "__main__":
    main()
