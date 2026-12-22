"""把采购合同里的数字找出来。规则只用于筛查，不给合同下法律结论。"""

import re
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from llm import complete

# 阈值来自演示用的内部采购规则，换一家公司要重设。
RULES = {
    "预付款": (["预付款", "预付比例", "首付款", "首期款"], "%", 30),
    "验收期": (["验收期", "验收期限", "验收时间", "验收应在"], "天", 10),
    "质保期": (["质保期", "保修期", "质量保证期"], "月", 12),
}


class State(TypedDict, total=False):
    lines: list
    evidence: dict
    draft: dict
    checked: dict
    conflicts: list
    report: list
    llm: bool
    summary: str


def search(lines, key, wide=False):
    terms, unit, _ = RULES[key]
    terms = terms if wide else terms[:2]
    units = {"%": "[%％]", "月": "个月|月|年", "天": "个工作日|日|天"}[unit]
    pattern = (
        "(?:"
        + "|".join(sorted(terms, key=len, reverse=True))
        + r")[^。；，,\d]{0,16}?(\d+(?:\.\d+)?)\s*("
        + units
        + ")"
    )
    hits = []
    for line in lines:
        for m in re.finditer(pattern, line["text"]):
            hits.append(
                dict(
                    **line,
                    value=float(m[1]) * (12 if m[2] == "年" else 1),
                    ambiguous=bool(
                        re.search(
                            "工作日|不超过|至少|不低于|以内|不高于|以上|以下|不少于",
                            m[0],
                        )
                    ),
                )
            )
    return hits


def retrieve(s):
    return {"evidence": {k: search(s["lines"], k) for k in RULES}}


def judge(key, hits):
    if not hits:
        return "未找到"
    if len({h["value"] for h in hits}) > 1:
        return "条款冲突"
    if any(h["ambiguous"] for h in hits):
        return "人工确认"
    value = hits[0]["value"]
    limit = RULES[key][-1]
    risk = value < limit if key == "质保期" else value > limit
    return "超出规则" if risk else "符合规则"


def analyze(s):
    draft = {k: judge(k, v[:1]) for k, v in s["evidence"].items()}
    if s["llm"]:
        import json

        sample = {k: v[:1] for k, v in s["evidence"].items()}
        reply = complete(
            "按预付款不超过30%、验收期不超过10天、质保期至少12个月初审。只输出 JSON，键为预付款、验收期、质保期，值为符合规则、超出规则、人工确认或未找到。",
            json.dumps(sample, ensure_ascii=False),
        )
        try:
            proposal = json.loads(reply)
            for k in draft:
                if isinstance(proposal, dict) and proposal.get(k) in (
                    "符合规则",
                    "超出规则",
                    "人工确认",
                    "未找到",
                ):
                    draft[k] = proposal[k]
        except ValueError:
            pass  # 模型偶尔把 JSON 包在代码块里，保持规则初判即可。
    return {"draft": draft}


def verify(s):
    # 附件里的“首付款”可能改掉正文的“预付款”，不能只核对第一个数。
    checked = {k: judge(k, search(s["lines"], k, True)) for k in RULES}
    return dict(
        checked=checked, conflicts=[k for k in RULES if checked[k] != s["draft"][k]]
    )


def arbitrate(s):
    evidence = s["evidence"].copy()
    checked = s["checked"].copy()
    for key in s["conflicts"]:
        hits = search(s["lines"], key, True)
        evidence[key] = hits
        checked[key] = judge(key, hits)
    return dict(evidence=evidence, checked=checked)


def summarize(s):
    report = []
    for key, (_, unit, limit) in RULES.items():
        hits = (
            s["evidence"][key]
            if key in s["conflicts"]
            else search(s["lines"], key, True)
        )
        report.append(
            dict(
                item=key,
                rule=("≥" if key == "质保期" else "≤") + str(limit) + unit,
                status=s["checked"][key],
                initial=s["draft"][key],
                review=key in s["conflicts"],
                sources=hits,
            )
        )
    text = ""
    if s["llm"]:
        text = complete(
            "用中文概括需要人工核对的数字。只复述审计结果，不做法律判断。",
            str(report)[:6000],
        )
    return dict(report=report, summary=text)


flow = StateGraph(State)
for node in (retrieve, analyze, verify, arbitrate, summarize):
    flow.add_node(node.__name__, node)
flow.add_edge(START, "retrieve")
flow.add_edge("retrieve", "analyze")
flow.add_edge("analyze", "verify")
flow.add_conditional_edges(
    "verify", lambda s: "arbitrate" if s["conflicts"] else "summarize"
)
flow.add_edge("arbitrate", "summarize")
flow.add_edge("summarize", END)
graph = flow.compile()
