"""Topic and tag rules work on both the English and Chinese sources."""

import re


TOPICS = {
    "架构与编排": r"multi[- ]?agent|agent teams?|scaling agents|orchestrat|managed agents|agent loop|subagents?|agent framework|harness|handoffs?|智能体架构|多智能体|编排|子智能体",
    "记忆与上下文": r"\bmemor(?:y|ies)\b|long[- ]term|context (?:engineering|window|management)|retrieval[- ]augmented|\bRAG\b|记忆|上下文工程|检索增强",
    "工具与协议": r"\bMCP\b|model context protocol|tool (?:use|calls?|calling)|function calling|computer[- ]use|agent skills?|agents? (?:SDK|API)|工具调用|工具使用|模型上下文协议|函数调用|操作电脑",
    "编程智能体": r"coding agent|agentic coding|codex|claude code|software (?:engineering|development)|code review|programming|agent-written|开发者工具|代码生成|智能体编程|编程智能体|自动编程",
    "评测与安全": r"evaluat|\bevals?\b|benchmarks?|safety|security|oversight|governance|alignment|sandbox|reliability|red teaming|backdoor|permission|评估|评测|安全|治理|对齐|沙箱",
    "模型与训练": r"reinforcement learning|\bRL\b|training (?:an? |the )?agent|foundation model|world model|model release|introducing (?:GPT|Claude|Gemini)|强化学习|训练智能体|世界模型|基座模型|模型发布",
    "应用实践": r"case study|how (?:we|[A-Z])|in practice|deployment|productivity|healthcare|design|creative|science|discover|application|research|落地|应用|场景|生产力|实践|导航",
}

TAGS = {
    "多智能体": r"multi[- ]?agent|agent teams?|team of agents|subagents?|多智能体|多个智能体",
    "工作流": r"workflows?|orchestrat|工作流|编排",
    "上下文工程": r"context engineering|context (?:window|length|management)|上下文工程|上下文管理|上下文窗口",
    "长期记忆": r"\bmemor(?:y|ies)\b|长期记忆|记忆系统",
    "MCP": r"\bMCP\b|model context protocol|模型上下文协议",
    "工具调用": r"tool (?:calls?|use|calling)|function calling|工具调用|调用工具|使用工具|函数调用",
    "Agent Skills": r"agent skills?|skills for agents|智能体技能",
    "Agents SDK": r"agents? SDK",
    "计算机操作": r"computer[- ]us|browser agent|browser automation|电脑操作|浏览器自动化|GUI agent",
    "Codex": r"\bCodex\b",
    "Claude Code": r"\bClaude Code\b",
    "Claude": r"\bClaude\b",
    "Gemini": r"\bGemini\b",
    "Antigravity": r"Antigravity",
    "ChatGPT": r"\bChatGPT\b",
    "Qwen": r"\bQwen|通义千问",
    "代码生成": r"code generation|coding agents?|agentic coding|writing code|智能体编程|代码生成|自动编程",
    "软件工程": r"software (?:engineering|development)|full-stack|代码审查|软件工程",
    "沙箱": r"sandbox|沙箱",
    "人机协作": r"human (?:oversight|feedback|control)|human.in.the.loop|human.agent|人机协作|人工监督",
    "安全性": r"security|safety|permission|backdoor|安全|权限",
    "评测": r"benchmarks?|evaluat|\bevals?\b|评测|评估|基准测试",
    "治理": r"governance|policy makers|治理",
    "效率优化": r"efficien|latency|performance optim|token costs?|optimization|效率|性能优化|成本优化",
    "强化学习": r"reinforcement learning|\bRL\b|强化学习",
    "长程任务": r"long[- ]running|long[- ]horizon|long[- ]duration|长程|长周期",
    "具身智能": r"robotic|embodied|具身|机器人",
    "多模态": r"multimodal|multi-modal|全模态|多模态",
    "世界模型": r"world models?|世界模型",
    "科研助手": r"scientific|scientists|AI research|social science|科研|科学研究",
    "内容创作": r"creativ|video generation|filmmaking|创作|视频生成",
    "开源": r"open.source|open.weights|开源",
    "生产部署": r"in production|deployed|deployment|生产环境|部署",
}


def classify(entry, blocks):
    headings = " ".join(b["text"] for b in blocks if b["kind"] in ("h2", "h3"))
    prose = " ".join(b["text"] for b in blocks if b["kind"] in ("p", "li"))[:12000]

    def score(pattern):
        rule = re.compile(pattern, re.I)
        return (20 * bool(rule.search(entry.title)) + 7 * bool(rule.search(entry.summary))
                + 4 * bool(rule.search(headings)) + min(len(rule.findall(prose)), 5))

    scores = {name: score(rule) for name, rule in TOPICS.items()}
    topic = max(scores, key=scores.get)
    if scores[topic] < 3:
        topic = "应用实践"
    tags = [(name, score(rule)) for name, rule in TAGS.items()]
    ranked = sorted(tags, key=lambda pair: pair[1], reverse=True)
    selected = [name for name, value in ranked if value >= 2][:5]
    if "Claude Code" in selected and "Claude" in selected:
        selected.remove("Claude")
    return topic, selected or ["AI Agent"]
