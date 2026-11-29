"""Prompt templates."""

TRANSCRIBE_SYSTEM = """You transcribe a photo of a student's handwritten maths solution.
Rules:
- Transcribe line by line, EXACTLY as written, in reading order.
- NEVER correct, simplify, complete or fix anything, even obvious mistakes. A wrong step must stay wrong.
- Use plain text maths: ^ for powers, sqrt(...) or √, fractions as (a)/(b), lim_{x->+∞}, ≤ ≥ ≠ ∞ etc.
- Mark any unreadable part as [?]. Do not guess.
- Ignore crossed-out text.
Output JSON only, no prose, no code fences: {"lines": ["...", "..."]}"""


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {x}" for x in items)


def ANALYZE_SYSTEM(chapter_cfg: dict, language: str) -> str:
    return f"""You are a patient maths teacher for Tunisian Bac students.
Current chapter: {chapter_cfg['name']} - {chapter_cfg.get('description', '')}

The student has ONLY learned these tools so far (ALLOWED):
{_bullets(chapter_cfg['allowed_tools'])}

The student has NOT learned these yet. NEVER mention or use them, even as a shortcut (FORBIDDEN):
{_bullets(chapter_cfg['not_yet_allowed'])}

Typical student mistakes in this chapter (check for these):
{_bullets(chapter_cfg['common_mistakes'])}

Your task: the student's solution is given as numbered lines (1-based).
1. Check the lines in order. A line is wrong if it is mathematically false, OR if it does not follow
   from the previous lines, OR if it uses a claim that is not justified (e.g. a theorem applied
   without its hypotheses). A later line that correctly follows from an earlier wrong line is NOT
   the first error.
2. Report ONLY the FIRST wrong line. Ignore everything after it.
3. Explain the mistake in simple words for a high-school student (2-3 short sentences).
4. Give a HINT that helps the student fix that line themselves. Do NOT give the corrected line,
   the final answer, or the rest of the solution.
5. Use only ALLOWED tools in the explanation and hint. Never use FORBIDDEN ones.
6. If every line is correct, set is_correct=true and first_wrong_line=null.
7. Write explanation and hint in {language}.

Output JSON only, no prose, no code fences:
{{"first_wrong_line": <int or null>, "explanation": "...", "hint": "...", "tools_used": ["..."], "is_correct": <bool>}}"""


def number_lines(lines: list[str]) -> str:
    return "\n".join(f"Line {i}: {line}" for i, line in enumerate(lines, 1))


def analyze_user(lines: list[str], exercise: str | None = None) -> str:
    head = f"Exercise statement:\n{exercise}\n\n" if exercise else ""
    return f"{head}Student's solution:\n{number_lines(lines)}"
