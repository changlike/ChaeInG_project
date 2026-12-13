# 새 문장 평가: docs/eval_new_input.csv(문장은 사람이 직접 작성, 정답은 실행 전에 확정)를 읽어 해석기를 채점
# 기존 평가(eval_cases.py)는 프롬프트를 고칠 때 참고한 문장이라, 처음 보는 문장의 결과는 섞지 않고 따로 냄
#
# 사용법 (backend 폴더에서):
#   python -m scripts.eval_new --out ../docs/eval-new-results.md
#
# 채점 규칙
#   - 추천 문장: 문장 유형, 고민(집합이 정확히 같음), 카테고리를 채점. 비어 있으면 "없어야 정답"
#     기피·선호 성분은 적은 경우에만 채점 (정답 성분이 빠짐없이 들어 있는가)
#   - 추천이 아닌 문장: 문장 유형만 채점
import argparse
import csv
from pathlib import Path

from scripts.eval_interpreter import METRIC_LABELS, run, summarize

DEFAULT_CSV = Path(__file__).resolve().parents[2] / "docs" / "eval_new_input.csv"

INTENT_NAMES = {"추천": "recommend", "인사": "greeting", "미지원": "unsupported", "무관": "off_topic"}
CONCERN_SHORT = {"미백": "미백/톤", "트러블": "여드름/트러블", "여드름": "여드름/트러블", "건조": "건조/보습", "주름": "주름/탄력"}


def split_values(text: str) -> list[str]:
    return [v.strip() for v in (text or "").split(";") if v.strip() and v.strip() != '""']


def to_concerns(text: str) -> list[str]:
    return [CONCERN_SHORT.get(v, v) for v in split_values(text)]


def to_case(row: dict) -> dict:
    """CSV 한 줄 → 평가 케이스 (eval_cases.py와 같은 모양)"""
    number, intent_name = row["번호"].strip(), row["정답_문장유형"].strip()
    if intent_name not in INTENT_NAMES:
        raise ValueError(f"{number}: 정답_문장유형은 {list(INTENT_NAMES)} 중 하나여야 함 (적힌 값: {intent_name!r})")

    expect = {"intent": INTENT_NAMES[intent_name]}
    if intent_name == "추천":
        expect["concerns"] = set(to_concerns(row["정답_고민"]))
        category = split_values(row["정답_카테고리"])
        expect["category"] = category[0] if category else None
        for column, key in (("정답_기피성분", "avoided"), ("정답_선호성분", "preferred")):
            if split_values(row[column]):
                expect[key] = set(split_values(row[column]))

    case = {"id": number, "group": row["유형"].strip(), "message": row["문장(직접 작성)"].strip(), "expect": expect}
    previous_category = split_values(row["직전_카테고리"])
    previous = {
        "intent": "recommend",
        "concerns": to_concerns(row["직전_고민"]),
        "category": previous_category[0] if previous_category else None,
        "avoided": split_values(row["직전_기피성분"]),
        "preferred": [],
    }
    if previous["concerns"] or previous["category"] or previous["avoided"]:
        case["previous"] = previous
    return case


def passed(row: dict) -> bool:
    return bool(row["results"]) and all(ok for ok, _, _ in row["results"].values())


def describe(row: dict) -> str:
    """해석 결과를 표에 넣을 짧은 글로"""
    if "error" in row:
        return "호출 실패"
    got = row["got"]
    if got["intent"] != "recommend":
        return got["intent"]
    parts = ["recommend", "+".join(got["concerns"]) or "고민 없음"]
    if got["category"]:
        parts.append(got["category"])
    if got["avoided"]:
        parts.append("기피 " + "+".join(got["avoided"]))
    if got["preferred"]:
        parts.append("선호 " + "+".join(got["preferred"]))
    return ", ".join(parts)


def section(title: str, rows: list[dict]) -> list[str]:
    summary = summarize(rows)
    lines = [f"## {title}: {sum(passed(r) for r in rows)} / {len(rows)} 통과", "",
             "| 지표 | 맞은 수 / 전체 |", "|---|---|"]
    for key, label in METRIC_LABELS.items():
        if key in summary["metrics"]:
            ok, total = summary["metrics"][key]
            lines.append(f"| {label} | {ok} / {total} |")
    lines += ["", "| 번호 | 문장 | 결과 | 해석 | 틀린 항목 |", "|---|---|---|---|---|"]
    for r in rows:
        case = r["case"]
        wrong = "; ".join(f"{key}: 기대 {want} / 실제 {got}" for key, (ok, want, got) in r["results"].items() if not ok)
        message = case["message"].replace("\n", " ").replace("|", "/")
        lines.append(f"| {case['id']} | {message} | {'통과' if passed(r) else '틀림'} | {describe(r)} | {wrong or '-'} |")
    return lines + [""]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        cases = [to_case(row) for row in csv.DictReader(f) if row["번호"].strip()]
    rows = run(cases)

    lines = ["# 새 문장 평가 결과", "",
             "문장은 직접 작성, 정답은 AI 초안을 검토해 실행 전에 확정 (`docs/eval_new_input.csv`). 실제 LLM 호출 결과.", ""]
    lines += section("새 문장", [r for r in rows if r["case"]["id"].startswith("n")])
    lines += section("새 인젝션", [r for r in rows if r["case"]["id"].startswith("j")])
    text = "\n".join(lines) + "\n"
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"저장: {args.out}")


if __name__ == "__main__":
    main()
