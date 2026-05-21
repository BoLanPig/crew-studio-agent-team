from __future__ import annotations

# ruff: noqa: RUF001
import argparse
import email.utils
from email.parser import BytesParser
from email.policy import default as email_policy_default
import hashlib
import hmac
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
import ipaddress
import json
import os
import datetime
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import urlparse
import uuid
import webbrowser

import tomllib


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = Path(__file__).resolve().parent
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"
STATE_PATH = ROOT / ".omx" / "crew_studio_state.json"
UPLOAD_DIR = ROOT / ".omx" / "crew_studio_uploads"
STATE_LOCK = threading.RLock()
CHAT_TURN_LOCKS: dict[str, threading.Lock] = {}
CSRF_TOKEN = secrets.token_hex(32)
API_CONTRACT_VERSION = 5
STATE_SCHEMA_VERSION = 5
STATUS_CATALOG = {
    "running": [
        "thinking",
        "assigning",
        "working",
        "agent_working",
        "tool_calling",
        "streaming",
        "synthesizing",
        "reviewing",
        "saving",
    ],
    "completed": ["completed"],
    "failed": ["failed", "error"],
    "blocked": ["blocked", "waiting_input"],
    "waiting": ["waiting", "queued"],
}
STATUS_CACHE_TTL_SECONDS = 20.0
STATUS_CACHE: dict[str, Any] = {"expiresAt": 0.0, "payload": None}
STATUS_LOCK = threading.RLock()
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_JSON_BODY_BYTES = 64 * 1024
MAX_UPLOAD_BODY_BYTES = 32 * 1024 * 1024
MAX_UPLOAD_FILE_BYTES = 30 * 1024 * 1024
MAX_STORED_RUNS = 50
MAX_STORED_ARTIFACTS = 50
MAX_STORED_CONVERSATIONS = 40
MAX_STORED_MESSAGES = 80
MAX_STORED_ATTACHMENTS = 200
LOCAL_EXECUTION_ENABLED = os.environ.get(
    "CREW_STUDIO_LOCAL_EXECUTION", "1"
).strip().lower() not in {"0", "false", "no", "off"}
try:
    LOCAL_CLI_TIMEOUT_SECONDS = int(
        os.environ.get("CREW_STUDIO_LOCAL_CLI_TIMEOUT", "240")
    )
except ValueError:
    LOCAL_CLI_TIMEOUT_SECONDS = 240
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
DECORATIVE_LINE_RE = re.compile(r"^\s*([*_\-=#~·•●◆◇`]{3,}|[|/\\]{4,})\s*$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
CODE_TASK_RE = re.compile(
    r"\b(code|coding|repo|repository|bug|fix|debug|test|tests|pytest|unittest|"
    r"lint|typecheck|compile|build|api|backend|frontend|html|css|javascript|"
    r"typescript|python|shell|powershell|git|commit|diff|refactor|function|"
    r"class|module|package|sdk|cli|stack trace|exception|error)\b|"
    r"代码|编程|仓库|缺陷|修复|调试|测试|接口|前端|后端|重构|报错|脚本|命令行",
    re.IGNORECASE,
)
DESIGN_TASK_RE = re.compile(
    r"\b(design|aesthetic|visual|ui|ux|layout|style|brand|logo|mockup|figma|"
    r"typography|color|palette|prototype|wireframe|interaction)\b|"
    r"审美|设计|视觉|界面|配色|排版|品牌|原型|交互|美观|风格",
    re.IGNORECASE,
)
AUTOMATION_TASK_RE = re.compile(
    r"\b(automation|workflow|pipeline|ci|cd|github actions|workflow|mcp|server|mcp-server|deployment|deploy|orchestration|agentic workflow|agentic automation|self-healing|auto-fix|scripting|cron|job|task queue)\b|"
    r"自动化|流程|工作流|流水线|部署|编排|智能体编排|智能体自动化|脚本|自动修复",
    re.IGNORECASE,
)
NEGATED_ROUTING_TASK_RE = re.compile(
    r"\b(?:no|not|without|non)[ -]+"
    r"(?:(?:visual\s+design)|code|coding|repo|repository|bug|fix|debug|test|design|aesthetic|"
    r"visual|ui|ux|layout|style|brand|logo|mockup|figma|automation|workflow)"
    r"(?:\s+or\s+(?:(?:visual\s+design)|code|coding|design|aesthetic|visual|ui|ux|layout|style|brand|logo|mockup|figma|automation|workflow))*\b",
    re.IGNORECASE,
)
ROUTING_FILE_REFERENCE_RE = re.compile(r"\b[\w./\\:-]+\.[A-Za-z0-9]{1,8}\b")
CODE_FILE_EXTENSIONS = {
    ".bat",
    ".c",
    ".cmd",
    ".cpp",
    ".cs",
    ".css",
    ".go",
    ".h",
    ".html",
    ".java",
    ".js",
    ".json",
    ".jsx",
    ".mdx",
    ".mjs",
    ".php",
    ".ps1",
    ".py",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
    ".toml",
    ".ts",
    ".tsx",
    ".xml",
    ".yaml",
    ".yml",
}
DESIGN_FILE_EXTENSIONS = {
    ".ai",
    ".fig",
    ".gif",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".psd",
    ".sketch",
    ".svg",
    ".webp",
}
LOCAL_CLI_SPECS: dict[str, dict[str, str]] = {
    "claude": {
        "id": "claude",
        "name": "Claude Code",
        "command": "claude",
        "role": "code and code-related tasks",
    },
    "gemini": {
        "id": "gemini",
        "name": "Gemini CLI",
        "command": "gemini",
        "role": "aesthetic and design tasks",
    },
    "openclaw": {
        "id": "openclaw",
        "name": "OpenClaw",
        "command": "openclaw",
        "role": "automation and workflow tasks",
    },
    "codex": {
        "id": "codex",
        "name": "Codex CLI",
        "command": "codex",
        "role": "other general tasks",
    },
}


def is_loopback_address(value: str | None) -> bool:
    if not value:
        return False
    host = value.strip()
    parsed = urlparse(host if "://" in host else f"//{host}")
    hostname = (parsed.hostname or host).strip("[]").lower()
    if hostname in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def local_execution_bind_allowed(host: str) -> bool:
    return not LOCAL_EXECUTION_ENABLED or is_loopback_address(host)


STATUS_LABELS = {
    "waiting": "等待任务",
    "queued": "排队中",
    "thinking": "思考中",
    "assigning": "分配任务",
    "working": "执行中",
    "agent_working": "执行中",
    "tool_calling": "调用 Agent",
    "streaming": "流式输出",
    "synthesizing": "汇总中",
    "reviewing": "审查中",
    "saving": "归档中",
    "completed": "已完成",
    "failed": "失败",
    "error": "失败",
    "blocked": "受阻",
    "waiting_input": "等待确认",
}
EXECUTION_PHASES: list[dict[str, str]] = [
    {
        "id": "waiting",
        "label": "等待任务",
        "description": "控制台空闲，等待新目标、会话消息或协作运行。",
    },
    {
        "id": "thinking",
        "label": "思考中",
        "description": "理解目标、识别约束、选择 CrewAI 工作流入口。",
    },
    {
        "id": "assigning",
        "label": "分配任务",
        "description": "把目标拆给具体 agent、工具和验收负责人。",
    },
    {
        "id": "agent_working",
        "label": "Agent 执行",
        "description": "该 agent 正在进行被分配的任务，并持续写入事件时间线。",
    },
    {
        "id": "tool_calling",
        "label": "调用 Agent",
        "description": "agent 正在协同其他专家 Agent 或本地工具获取证据。",
    },
    {
        "id": "streaming",
        "label": "流式输出",
        "description": "长任务输出持续进入控制台，用户可以看到正在生成的内容。",
    },
    {
        "id": "synthesizing",
        "label": "汇总中",
        "description": "合并输出、报告、命令、证据和可复制文本。",
    },
    {
        "id": "reviewing",
        "label": "审查中",
        "description": "测试、风险、权限、可读性和交互体验检查。",
    },
    {
        "id": "saving",
        "label": "归档中",
        "description": "保存对话、运行事件、报告和可复用命令。",
    },
    {
        "id": "completed",
        "label": "已完成",
        "description": "归档运行、报告、事件和可复用建议。",
    },
]
LEGACY_EVENT_STATES = {
    "reference": ("thinking", "解析参考"),
    "plan": ("assigning", "规划任务"),
    "crew_kickoff_started": ("thinking", "接收目标"),
    "task_started": ("assigning", "启动工作流"),
    "skill_matrix": ("agent_working", "技能矩阵"),
    "tool_call": ("tool_calling", "工具调用"),
    "output_stream": ("streaming", "流式输出"),
    "handoff": ("assigning", "上下文交接"),
    "task_completed": ("synthesizing", "汇总可验收产物"),
    "verify": ("reviewing", "锁定合约"),
    "crew_kickoff_completed": ("completed", "归档报告"),
}

ACTIONS: dict[str, dict[str, Any]] = {
    "help": {
        "title": "查看 CLI",
        "description": "列出 CrewAI 当前可用命令。",
        "args": ["uv", "run", "crewai", "--help"],
        "timeout": 45,
    },
    "version": {
        "title": "版本检查",
        "description": "确认本地 CrewAI 和运行时版本。",
        "args": ["uv", "run", "crewai", "--version"],
        "timeout": 45,
    },
    "sync": {
        "title": "同步依赖",
        "description": "按 uv.lock 修复或更新本地虚拟环境。",
        "args": ["uv", "sync"],
        "timeout": 180,
    },
    "templates": {
        "title": "模板市场",
        "description": "查看 CrewAI 可用项目模板。",
        "args": ["uv", "run", "crewai", "template", "list"],
        "timeout": 60,
    },
    "dashboard-tests": {
        "title": "控制台测试",
        "description": "运行 dashboard 合约测试。",
        "args": [
            "uv",
            "run",
            "python",
            "-m",
            "unittest",
            "dashboard\\test_dashboard_contract.py",
        ],
        "timeout": 90,
    },
}

VIDEO_REFERENCE: dict[str, Any] = {
    "title": "CREW - AI创业团队协作平台",
    "author": "阳仔AI技术支持",
    "douyinId": "YangZaiAI",
    "canonicalUrl": "https://www.douyin.com/video/7588500039253757224",
    "shortUrl": "https://v.douyin.com/hEfoiSR35Xg/",
    "published": "2025-12-27",
    "duration": "31.9s",
    "shape": "1280x720 H.264/AAC",
    "access": "短链可解析到视频 ID；桌面页和媒体直链有反爬/时效限制，已用移动 SSR 元数据与抽帧结果提炼产品信号。",
    "signals": [
        "三栏工作台：左侧部门树，中间智能体卡片，右侧对话和报告。",
        "今日灵感中心：灵感轮播、进度计数、一键交给产品团队分析。",
        "部门包含产品部、设计部、工程部、市场部、项目部、运营部、测试部、特别组。",
        "角色卡包含头像、部门标签、职责说明和激活状态。",
        "支持多智能体同时对话、上下文交接、长报告输出和模型设置。",
        "模型设置展示 DeepSeek、Claude、GPT-4o、Auto 等选项。",
    ],
}

SKILLS: list[dict[str, Any]] = [
    {
        "id": "ultragoal",
        "name": "ultragoal",
        "kind": "large-workflow",
        "agency": False,
        "large": True,
        "mcp": True,
        "coverage": "durable multi-goal planning",
    },
    {
        "id": "team",
        "name": "team",
        "kind": "large-workflow",
        "agency": False,
        "large": True,
        "mcp": True,
        "coverage": "coordinated parallel execution",
    },
    {
        "id": "ralplan",
        "name": "ralplan",
        "kind": "large-workflow",
        "agency": False,
        "large": True,
        "mcp": True,
        "coverage": "consensus planning and test shaping",
    },
    {
        "id": "ai-agent-ml-studio",
        "name": "AI Agent ML Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "agent systems and model integration",
    },
    {
        "id": "frontend-product-studio",
        "name": "Frontend Product Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "browser-verified product UI",
    },
    {
        "id": "software-engineering-studio",
        "name": "Software Engineering Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "architecture and implementation quality",
    },
    {
        "id": "product-strategy-studio",
        "name": "Product Strategy Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "product strategy and prioritization",
    },
    {
        "id": "design-brand-studio",
        "name": "Design Brand Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "visual system and design QA",
    },
    {
        "id": "marketing-growth-studio",
        "name": "Marketing Growth Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "positioning, content, growth",
    },
    {
        "id": "project-delivery-studio",
        "name": "Project Delivery Studio",
        "kind": "agency",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "milestones and delivery cadence",
    },
    {
        "id": "evaluation-benchmark-studio",
        "name": "Evaluation Benchmark Studio",
        "kind": "quality",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "tests, evals, evidence",
    },
    {
        "id": "security-compliance-studio",
        "name": "Security Compliance Studio",
        "kind": "quality",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "security review and guardrails",
    },
    {
        "id": "data-analytics-studio",
        "name": "Data Analytics Studio",
        "kind": "ops",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "metrics and dashboards",
    },
    {
        "id": "research-knowledge-studio",
        "name": "Research Knowledge Studio",
        "kind": "knowledge",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "source extraction and knowledge distillation",
    },
    {
        "id": "devops-sre-delivery-studio",
        "name": "DevOps SRE Delivery Studio",
        "kind": "ops",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "local readiness and release checks",
    },
    {
        "id": "automation-governance-studio",
        "name": "Automation Governance Studio",
        "kind": "governance",
        "agency": True,
        "large": False,
        "mcp": True,
        "coverage": "agent identity, auditability, cost controls",
    },
]

DEPARTMENTS: list[dict[str, Any]] = [
    {
        "id": "product",
        "name": "产品部",
        "accent": "#2f6feb",
        "summary": "需求、优先级、趋势与路线图",
    },
    {
        "id": "design",
        "name": "设计部",
        "accent": "#8b5cf6",
        "summary": "原型、趣味、视觉系统与体验",
    },
    {
        "id": "engineering",
        "name": "工程部",
        "accent": "#0f8b8d",
        "summary": "前端、后端、DevOps 与集成",
    },
    {
        "id": "marketing",
        "name": "市场部",
        "accent": "#f97316",
        "summary": "内容、增长、ASO 与社区运营",
    },
    {
        "id": "project",
        "name": "项目部",
        "accent": "#16a34a",
        "summary": "里程碑、风险、资源与交付",
    },
    {
        "id": "operations",
        "name": "运营部",
        "accent": "#db2777",
        "summary": "素材、发布、用户反馈与复盘",
    },
    {
        "id": "testing",
        "name": "测试部",
        "accent": "#64748b",
        "summary": "API、性能、结果分析与工具评估",
    },
    {
        "id": "special",
        "name": "特别组",
        "accent": "#b45309",
        "summary": "治理、安全、知识与自动化",
    },
]

AGENTS: list[dict[str, Any]] = [
    {
        "id": "crew-lead",
        "name": "团队教练",
        "department": "special",
        "avatar": "CL",
        "model": "Auto",
        "intro": "拆目标、排依赖、协调上下文交接。",
        "skills": ["ultragoal", "team", "ralplan", "automation-governance-studio"],
    },
    {
        "id": "priority-planner",
        "name": "优先级规划师",
        "department": "product",
        "avatar": "PP",
        "model": "GPT-4o",
        "intro": "把想法转成目标、指标、路线图和验收标准。",
        "skills": ["product-strategy-studio", "ralplan", "evaluation-benchmark-studio"],
    },
    {
        "id": "feedback-analyst",
        "name": "反馈分析师",
        "department": "product",
        "avatar": "FA",
        "model": "DeepSeek",
        "intro": "聚合用户反馈，识别高价值机会。",
        "skills": ["product-strategy-studio", "data-analytics-studio"],
    },
    {
        "id": "trend-researcher",
        "name": "趋势研究员",
        "department": "product",
        "avatar": "TR",
        "model": "Claude",
        "intro": "做市场、竞品、趋势和机会窗口分析。",
        "skills": ["research-knowledge-studio", "marketing-growth-studio"],
    },
    {
        "id": "fun-injector",
        "name": "趣味注入师",
        "department": "design",
        "avatar": "FI",
        "model": "Claude",
        "intro": "把枯燥界面改成更容易参与的体验。",
        "skills": ["design-brand-studio", "frontend-product-studio"],
    },
    {
        "id": "prototype-designer",
        "name": "原型设计师",
        "department": "design",
        "avatar": "PD",
        "model": "Auto",
        "intro": "规划页面结构、交互状态和信息层级。",
        "skills": ["design-brand-studio", "frontend-product-studio"],
    },
    {
        "id": "frontend-dev",
        "name": "前端开发",
        "department": "engineering",
        "avatar": "FE",
        "model": "GPT-4o",
        "intro": "实现可验证的本地 Web 控制台。",
        "skills": ["frontend-product-studio", "software-engineering-studio"],
    },
    {
        "id": "devops-engineer",
        "name": "DevOps工程师",
        "department": "engineering",
        "avatar": "DO",
        "model": "DeepSeek",
        "intro": "负责本地启动、命令、日志和交付检查。",
        "skills": ["devops-sre-delivery-studio", "security-compliance-studio"],
    },
    {
        "id": "toolsmith",
        "name": "集成工具匠",
        "department": "engineering",
        "avatar": "IT",
        "model": "Auto",
        "intro": "把 MCP、CrewAI Tools、CLI 和文件系统连成工具层。",
        "skills": [
            "ai-agent-ml-studio",
            "software-engineering-studio",
            "automation-governance-studio",
        ],
    },
    {
        "id": "content-creator",
        "name": "内容创作者",
        "department": "marketing",
        "avatar": "CC",
        "model": "Claude",
        "intro": "输出短视频脚本、标题、钩子和发布素材。",
        "skills": ["marketing-growth-studio", "research-knowledge-studio"],
    },
    {
        "id": "growth-hacker",
        "name": "增长黑客",
        "department": "marketing",
        "avatar": "GH",
        "model": "GPT-4o",
        "intro": "设计获客实验、漏斗指标和增长复盘。",
        "skills": ["marketing-growth-studio", "data-analytics-studio"],
    },
    {
        "id": "tiktok-strategist",
        "name": "TikTok策略师",
        "department": "marketing",
        "avatar": "TK",
        "model": "Auto",
        "intro": "把产品能力改写成平台化传播策略。",
        "skills": ["marketing-growth-studio", "design-brand-studio"],
    },
    {
        "id": "delivery-manager",
        "name": "交付经理",
        "department": "project",
        "avatar": "DM",
        "model": "Auto",
        "intro": "跟踪里程碑、风险、负责人和验收。",
        "skills": ["project-delivery-studio", "team"],
    },
    {
        "id": "studio-operator",
        "name": "素材运营",
        "department": "operations",
        "avatar": "SO",
        "model": "DeepSeek",
        "intro": "整理素材、发布检查清单和复盘档案。",
        "skills": ["marketing-growth-studio", "research-knowledge-studio"],
    },
    {
        "id": "api-tester",
        "name": "API测试员",
        "department": "testing",
        "avatar": "AT",
        "model": "DeepSeek",
        "intro": "验证接口、错误路径和本地合约。",
        "skills": ["evaluation-benchmark-studio", "software-engineering-studio"],
    },
    {
        "id": "perf-benchmark",
        "name": "性能基准测试员",
        "department": "testing",
        "avatar": "PB",
        "model": "Auto",
        "intro": "记录启动、接口耗时、回归和瓶颈。",
        "skills": ["evaluation-benchmark-studio", "data-analytics-studio"],
    },
    {
        "id": "reviewer",
        "name": "审查官",
        "department": "special",
        "avatar": "RV",
        "model": "Claude",
        "intro": "做安全、质量、架构和证据审查。",
        "skills": [
            "security-compliance-studio",
            "evaluation-benchmark-studio",
            "software-engineering-studio",
        ],
    },
]

INSPIRATIONS: list[dict[str, Any]] = [
    {
        "id": "startup-crew",
        "title": "把一个创业想法交给一家公司 AI 来执行",
        "body": "从需求、市场、原型、开发、测试、发布到复盘，自动拆给专业部门并保留证据链。",
        "handoff": "priority-planner",
        "progress": "1/20",
    },
    {
        "id": "market-report",
        "title": "一键生成市场调研报告",
        "body": "趋势研究员先做机会判断，再把用户画像、竞品、渠道和阶段计划交给市场部。",
        "handoff": "trend-researcher",
        "progress": "4/20",
    },
    {
        "id": "mcp-tool-team",
        "title": "给 Agent 团队接入 MCP 工具层",
        "body": "让工具匠为每个角色绑定 MCP、CLI、文件、搜索、测试与本地知识库能力。",
        "handoff": "toolsmith",
        "progress": "9/20",
    },
    {
        "id": "ship-ready",
        "title": "从灵感到可验收交付",
        "body": "项目部驱动里程碑，测试部做验收，审查官给出上线风险和剩余缺口。",
        "handoff": "delivery-manager",
        "progress": "16/20",
    },
]

WORKFLOWS: list[dict[str, Any]] = [
    {
        "id": "goal-to-plan",
        "name": "Goal to Plan",
        "type": "Flow + Crew",
        "stages": [
            "捕获目标",
            "拆任务图",
            "分配角色",
            "绑定技能",
            "生成验收标准",
            "风险审查",
        ],
        "owner": "crew-lead",
    },
    {
        "id": "trend-to-report",
        "name": "趋势分析到市场报告",
        "type": "Sequential Crew",
        "stages": [
            "趋势扫描",
            "竞品切片",
            "用户机会",
            "渠道实验",
            "阶段计划",
            "报告归档",
        ],
        "owner": "trend-researcher",
    },
    {
        "id": "design-to-build",
        "name": "原型到实现",
        "type": "Flow Template",
        "stages": [
            "信息架构",
            "交互状态",
            "前端实现",
            "本地 API",
            "浏览器验证",
            "回归修复",
        ],
        "owner": "prototype-designer",
    },
    {
        "id": "verify-and-ship",
        "name": "验证与交付",
        "type": "Quality Gate",
        "stages": [
            "合约测试",
            "静态检查",
            "浏览器烟测",
            "安全审查",
            "交付摘要",
            "复盘记忆",
        ],
        "owner": "reviewer",
    },
]

MODEL_OPTIONS: list[dict[str, str]] = [
    {"id": "auto", "name": "Auto", "note": "按任务自动路由"},
    {"id": "deepseek", "name": "DeepSeek", "note": "高性价比推理与中文任务"},
    {"id": "claude", "name": "Claude", "note": "长文档、审查、研究综合"},
    {"id": "gpt4o", "name": "GPT-4o", "note": "多模态与通用执行"},
    {"id": "local-claude-code", "name": "Claude Code", "note": "Local code and repository execution"},
    {"id": "local-gemini-cli", "name": "Gemini CLI", "note": "Local design, aesthetics and visual review"},
    {"id": "local-openclaw", "name": "OpenClaw", "note": "Local automation and workflow tasks"},
    {"id": "local-codex-cli", "name": "Codex CLI", "note": "Local general task execution"},
]


def codex_model_config() -> dict[str, Any]:
    config: dict[str, Any] = {}
    if CODEX_CONFIG.exists():
        try:
            config = tomllib.loads(CODEX_CONFIG.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            config = {}

    provider_id = str(config.get("model_provider") or "openai")
    providers = config.get("model_providers") or {}
    provider = providers.get(provider_id) or {}
    env_key = str(provider.get("env_key") or "OPENAI_API_KEY")
    base_url = str(
        provider.get("base_url")
        or os.environ.get("OPENAI_BASE_URL")
        or "https://api.openai.com/v1"
    )
    model = str(config.get("model") or os.environ.get("OPENAI_MODEL") or "gpt-5.5")
    wire_api = str(provider.get("wire_api") or "responses")
    api_key = os.environ.get(env_key) or os.environ.get("OPENAI_API_KEY") or ""

    return {
        "providerId": provider_id,
        "providerName": str(provider.get("name") or provider_id),
        "baseUrl": base_url.rstrip("/"),
        "model": model,
        "wireApi": wire_api,
        "envKey": env_key,
        "apiKey": api_key,
        "apiKeyConfigured": bool(api_key),
        "reasoningEffort": str(config.get("model_reasoning_effort") or "medium"),
    }


def public_model_config() -> dict[str, Any]:
    config = codex_model_config()
    return {key: value for key, value in config.items() if key != "apiKey"}


def local_cli_availability() -> dict[str, dict[str, Any]]:
    availability: dict[str, dict[str, Any]] = {}
    for provider_id, spec in LOCAL_CLI_SPECS.items():
        source = shutil.which(spec["command"])
        availability[provider_id] = {
            **spec,
            "available": source is not None,
            "source": source or "",
        }
    return availability


def local_execution_payload() -> dict[str, Any]:
    return {
        "enabled": LOCAL_EXECUTION_ENABLED,
        "permissionMode": "local-full-access",
        "timeoutSeconds": LOCAL_CLI_TIMEOUT_SECONDS,
        "uploadDir": str(UPLOAD_DIR),
        "routing": {
            "code": "claude",
            "design": "gemini",
            "automation": "openclaw",
            "default": "codex",
        },
        "providers": local_cli_availability(),
    }


def cli_delivery_assessment(provider_id: str, cli_result: dict[str, Any]) -> dict[str, Any]:
    if not cli_result.get("ok"):
        return {
            "state": "failed",
            "verified": False,
            "label": "执行失败",
            "message": str(cli_result.get("output") or cli_result.get("stderr") or ""),
        }

    if provider_id == "gemini":
        return {
            "state": "response_only",
            "verified": False,
            "label": "已回复，未验证交付",
            "message": (
                "Gemini CLI 设计路由当前禁用工具调用；Crew Studio 只能确认收到回复，"
                "不能据此确认文件已修改、测试已通过或页面已刷新。"
            ),
        }

    return {
        "state": "unverified",
        "verified": False,
        "label": "已回复，需验证",
        "message": (
            "本地 CLI 返回了内容，但 Crew Studio 尚未收到 diff、测试或截图证据；"
            "工程交付以文件变化和验证结果为准。"
        ),
    }


def response_delivery_assessment(result: dict[str, Any]) -> dict[str, Any]:
    delivery = result.get("delivery")
    if isinstance(delivery, dict):
        return delivery
    if result.get("ok") is False:
        return {
            "state": "failed",
            "verified": False,
            "label": "执行失败",
            "message": str(result.get("error") or ""),
        }
    return {
        "state": "unverified",
        "verified": False,
        "label": "已回复，需验证",
        "message": "Crew Studio 收到了回复，但没有收到文件变化、测试或截图证据。",
    }


def clean_model_output(text: str) -> str:
    """Keep model prose readable while removing transport/control noise."""
    normalized = ANSI_ESCAPE_RE.sub("", str(text or ""))
    normalized = CONTROL_CHAR_RE.sub("", normalized)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = strip_cli_transport_logs(normalized)
    normalized = "\n".join(line.rstrip() for line in normalized.split("\n"))

    kept_lines: list[str] = []
    previous_blank = False
    for line in normalized.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```") or DECORATIVE_LINE_RE.match(stripped):
            continue
        if not stripped:
            if previous_blank:
                continue
            previous_blank = True
            kept_lines.append("")
            continue
        previous_blank = False
        kept_lines.append(line)

    return "\n".join(kept_lines).strip()


CLI_TRANSPORT_LOG_RE = re.compile(
    r"^(?:\[log_[0-9a-f]+\]\s+(?:sending request|post |response start|response parsed)"
    r"|response\s+\d{3}\s+https?://.*\bHeaders\s*\{)"
)
CLI_PROMPT_NOISE_LINES = {"Ready. Waiting for instructions."}


def brace_delta_outside_strings(line: str) -> int:
    delta = 0
    quote = ""
    escaped = False
    for char in line:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char == "{":
            delta += 1
        elif char == "}":
            delta -= 1
    return delta


def strip_cli_transport_logs(text: str) -> str:
    """Remove debug transport blocks that some local CLIs print to stdout."""
    kept: list[str] = []
    transport_depth = 0
    for line in text.split("\n"):
        stripped = line.strip()
        if CLI_TRANSPORT_LOG_RE.match(stripped):
            transport_depth = max(0, brace_delta_outside_strings(stripped))
            continue
        if transport_depth > 0:
            transport_depth += brace_delta_outside_strings(line)
            if transport_depth > 0:
                continue
            continue
        if stripped in CLI_PROMPT_NOISE_LINES:
            continue
        kept.append(line)
    return "\n".join(kept)


def iter_cli_json_payloads(text: str) -> list[dict[str, Any]]:
    decoder = json.JSONDecoder()
    source = str(text or "")
    payloads: list[dict[str, Any]] = []
    for match in re.finditer(r"\{", source):
        try:
            payload, _ = decoder.raw_decode(source[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            payloads.append(payload)
    return payloads


def cli_payload_text(payload: dict[str, Any]) -> str:
    for key in ("result", "response", "output_text", "reply", "message", "text"):
        if isinstance(payload.get(key), str):
            return clean_model_output(payload[key])
    return ""


def extract_cli_result_text(text: str) -> str:
    """Prefer structured CLI result payloads, then fall back to cleaned text."""
    payloads = iter_cli_json_payloads(text)
    for payload in reversed(payloads):
        if result := cli_payload_text(payload):
            return result
    if payloads:
        return ""
    return clean_model_output(text)


def extract_response_text(payload: dict[str, Any]) -> str:
    if isinstance(payload.get("output_text"), str):
        return clean_model_output(payload["output_text"])

    output = payload.get("output")
    if isinstance(output, list):
        chunks: list[str] = []
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            chunks.extend(
                part["text"]
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        if chunks:
            return clean_model_output("\n".join(chunks))

    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        message = first.get("message") if isinstance(first, dict) else None
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return clean_model_output(message["content"])

    return clean_model_output(json.dumps(payload, ensure_ascii=False, indent=2))


def agent_by_id(agent_id: str | None) -> dict[str, Any]:
    for agent in AGENTS:
        if agent["id"] == agent_id:
            return agent
    return AGENTS[0]


def attachment_extension(attachment: dict[str, Any]) -> str:
    return Path(str(attachment.get("originalName") or "")).suffix.lower()


def public_attachment_metadata(attachment: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(attachment.get("id") or ""),
        "conversationId": str(attachment.get("conversationId") or ""),
        "originalName": str(attachment.get("originalName") or "upload.bin"),
        "contentType": str(
            attachment.get("contentType") or "application/octet-stream"
        ),
        "size": int(attachment.get("size") or 0),
        "sha256": str(attachment.get("sha256") or ""),
        "path": str(attachment.get("path") or ""),
        "createdAt": str(attachment.get("createdAt") or ""),
    }


def select_local_cli(
    message: str,
    agent_id: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    attachments = attachments or []
    text = " ".join(
        [message, *(str(item.get("originalName") or "") for item in attachments)]
    )
    routing_text = NEGATED_ROUTING_TASK_RE.sub("", text)
    keyword_text = ROUTING_FILE_REFERENCE_RE.sub("", routing_text)
    agent = agent_by_id(agent_id)
    attachment_exts = {attachment_extension(item) for item in attachments}
    code_score = (
        (3 if CODE_TASK_RE.search(keyword_text) is not None else 0)
        + (3 if agent.get("department") in {"engineering", "testing"} else 0)
        + (2 if attachment_exts & CODE_FILE_EXTENSIONS else 0)
    )
    design_score = (
        (4 if DESIGN_TASK_RE.search(keyword_text) is not None else 0)
        + (3 if agent.get("department") == "design" else 0)
        + (2 if attachment_exts & DESIGN_FILE_EXTENSIONS else 0)
    )
    automation_score = (4 if AUTOMATION_TASK_RE.search(keyword_text) is not None else 0)
    if design_score and design_score >= max(code_score, automation_score):
        return {
            **LOCAL_CLI_SPECS["gemini"],
            "reason": f"design/aesthetic task ({design_score}:{code_score}:{automation_score})",
        }

    if code_score and code_score >= automation_score:
        return {
            **LOCAL_CLI_SPECS["claude"],
            "reason": f"code-related task ({code_score}:{design_score}:{automation_score})",
        }

    if automation_score:
        return {
            **LOCAL_CLI_SPECS["openclaw"],
            "reason": f"automation/workflow task ({automation_score}:{code_score}:{design_score})",
        }

    return {**LOCAL_CLI_SPECS["codex"], "reason": "general task"}


def attachment_context_lines(attachments: list[dict[str, Any]]) -> list[str]:
    if not attachments:
        return ["Attachments: none"]
    lines = ["Attachments:"]
    for attachment in attachments:
        public = public_attachment_metadata(attachment)
        lines.append(
            "- "
            f"{public['originalName']} | {public['contentType']} | "
            f"{public['size']} bytes | {public['path']}"
        )
    return lines


def build_local_cli_prompt(
    message: str,
    agent: dict[str, Any],
    route: dict[str, str],
    attachments: list[dict[str, Any]],
) -> str:
    lines = [
        "You are being invoked by Crew Studio as a local CLI worker.",
        "Complete the user task in this invocation now.",
        "Do not ask for more instructions or say you are ready.",
        "Return only the final answer for the user.",
        "Reply in Chinese unless the user explicitly asks for another language.",
        "Local execution is enabled for this trusted loopback workspace.",
        f"Workspace: {ROOT}",
        f"Provider route: {route['name']} ({route.get('reason', 'manual route')})",
        f"Agent: {agent['name']}",
        f"Agent role: {agent['intro']}",
        "",
        *attachment_context_lines(attachments),
        "",
        "User task:",
        message,
    ]
    return "\n".join(lines)


def local_cli_invocation(provider_id: str, prompt: str) -> dict[str, Any]:
    if provider_id == "claude":
        return {
            "args": [
                "claude",
                "--add-dir",
                str(ROOT),
                "--print",
                "--output-format",
                "json",
                "--permission-mode",
                "bypassPermissions",
            ],
            "displayArgs": [
                "claude",
                "--add-dir",
                str(ROOT),
                "--print",
                "--output-format",
                "json",
                "--permission-mode",
                "bypassPermissions",
                "<stdin-prompt>",
            ],
            "stdin": prompt,
        }
    if provider_id == "gemini":
        return {
            "args": [
                "gemini",
                "--include-directories",
                str(ROOT),
                "--skip-trust",
                "--approval-mode",
                "yolo",
                "--allowed-mcp-server-names",
                "__none__",
                "--allowed-tools",
                "none",
                "--output-format",
                "json",
            ],
            "displayArgs": [
                "gemini",
                "--include-directories",
                str(ROOT),
                "--skip-trust",
                "--approval-mode",
                "yolo",
                "--allowed-mcp-server-names",
                "__none__",
                "--allowed-tools",
                "none",
                "--output-format",
                "json",
                "<stdin-prompt>",
            ],
            "stdin": prompt,
        }
    if provider_id == "openclaw":
        return {
            "args": [
                "openclaw",
                "agent",
                "--local",
                "--json",
                "--timeout",
                str(LOCAL_CLI_TIMEOUT_SECONDS),
                "--message",
                prompt,
            ],
            "displayArgs": [
                "openclaw",
                "agent",
                "--local",
                "--json",
                "--timeout",
                str(LOCAL_CLI_TIMEOUT_SECONDS),
                "--message",
                "<stdin-prompt>",
            ],
            "stdin": "",
        }
    output_handle = tempfile.NamedTemporaryFile(
        prefix="crew-studio-codex-", suffix=".txt", delete=False
    )
    output_file = output_handle.name
    output_handle.close()
    return {
        "args": [
            "codex",
            "exec",
            "--cd",
            str(ROOT),
            "--sandbox",
            "danger-full-access",
            "--dangerously-bypass-approvals-and-sandbox",
            "--color",
            "never",
            "--output-last-message",
            output_file,
            "-",
        ],
        "displayArgs": [
            "codex",
            "exec",
            "--cd",
            str(ROOT),
            "--sandbox",
            "danger-full-access",
            "--dangerously-bypass-approvals-and-sandbox",
            "--color",
            "never",
            "--output-last-message",
            "<last-message-file>",
            "-",
        ],
        "stdin": prompt,
        "outputFile": output_file,
    }


def run_local_cli(provider_id: str, prompt: str) -> dict[str, Any]:
    spec = LOCAL_CLI_SPECS[provider_id]
    executable = shutil.which(spec["command"])
    if executable is None:
        return {
            "ok": False,
            "command": spec["command"],
            "stdout": "",
            "stderr": f"{spec['command']} was not found on PATH.",
            "output": f"{spec['command']} was not found on PATH.",
            "returnCode": 127,
            "durationMs": 0,
        }

    invocation = local_cli_invocation(provider_id, prompt)
    invocation["args"][0] = executable
    output_file_value = invocation.get("outputFile")
    output_file = Path(str(output_file_value)) if output_file_value else None
    started = time.perf_counter()
    try:
        result = subprocess.run(  # noqa: S603
            invocation["args"],
            cwd=ROOT,
            input=invocation["stdin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=LOCAL_CLI_TIMEOUT_SECONDS,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        if output_file:
            output_file.unlink(missing_ok=True)
        return {
            "ok": False,
            "command": " ".join(invocation["displayArgs"]),
            "stdout": "",
            "stderr": f"Timed out after {LOCAL_CLI_TIMEOUT_SECONDS}s.",
            "output": f"Timed out after {LOCAL_CLI_TIMEOUT_SECONDS}s.",
            "returnCode": 124,
            "durationMs": round((time.perf_counter() - started) * 1000),
        }
    except OSError as error:
        if output_file:
            output_file.unlink(missing_ok=True)
        return {
            "ok": False,
            "command": " ".join(invocation["displayArgs"]),
            "stdout": "",
            "stderr": str(error),
            "output": str(error),
            "returnCode": 127,
            "durationMs": round((time.perf_counter() - started) * 1000),
        }

    stdout = extract_cli_result_text(result.stdout.strip())
    if output_file and output_file.exists():
        stdout = clean_model_output(output_file.read_text(encoding="utf-8", errors="replace"))
        output_file.unlink(missing_ok=True)
    stderr = clean_model_output(result.stderr.strip())
    recovered_gemini_answer = (
        provider_id == "gemini"
        and bool(stdout)
        and result.returncode == 3221226505
        and "Assertion failed" in result.stderr
    )
    ok = (result.returncode == 0 and bool(stdout)) or recovered_gemini_answer
    if ok:
        display_output = stdout or stderr
    else:
        display_output = "\n".join(part for part in [stdout, stderr] if part).strip()
    return {
        "ok": ok,
        "command": " ".join(invocation["displayArgs"]),
        "stdout": stdout,
        "stderr": stderr,
        "output": display_output,
        "returnCode": result.returncode,
        "durationMs": round((time.perf_counter() - started) * 1000),
    }


def call_codex_model(
    message: str,
    agent_id: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    agent = agent_by_id(agent_id)
    attachments = attachments or []
    route = select_local_cli(message, agent_id, attachments)
    if not LOCAL_EXECUTION_ENABLED:
        fallback = chat_reply_local(message, agent, attachments)
        fallback["ok"] = False
        fallback["source"] = "local-fallback"
        fallback["model"] = route["command"]
        fallback["provider"] = route["name"]
        fallback["route"] = route
        fallback["attachments"] = [
            public_attachment_metadata(item) for item in attachments
        ]
        fallback["error"] = "Crew Studio local execution is disabled"
        return fallback

    cli_result = run_local_cli(
        route["id"], build_local_cli_prompt(message, agent, route, attachments)
    )
    delivery = cli_delivery_assessment(route["id"], cli_result)
    if not cli_result["ok"]:
        fallback = chat_reply_local(message, agent, attachments)
        fallback["ok"] = False
        fallback["source"] = "local-fallback"
        fallback["model"] = route["command"]
        fallback["provider"] = route["name"]
        fallback["route"] = route
        fallback["attachments"] = [
            public_attachment_metadata(item) for item in attachments
        ]
        fallback["error"] = cli_result["output"] or cli_result["stderr"]
        fallback["suggestedCommand"] = cli_result["command"]
        fallback["delivery"] = delivery
        return fallback

    return {
        "ok": True,
        "reply": cli_result["output"],
        "suggestedCommand": cli_result["command"],
        "source": "local-cli",
        "model": route["command"],
        "provider": route["name"],
        "route": route,
        "attachments": [public_attachment_metadata(item) for item in attachments],
        "agent": agent,
        "delivery": delivery,
    }


def chat_reply_local(
    message: str,
    agent: dict[str, Any],
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    attachments = attachments or []
    cleaned = " ".join(message.strip().split())
    if not cleaned:
        return {
            "ok": False,
            "reply": "先输入一个目标，例如：帮我做一个能自动调研、原型、开发、验证和发布的 CrewAI 团队。",
            "suggestedCommand": "uv run crewai --help",
        }

    related_agents = [item for item in AGENTS if item["id"] != agent["id"]][:4]
    skills = ", ".join(agent.get("skills", [])[:4])
    lines = [
        f"结论：我会以「{agent['name']}」身份处理这个目标，并把上下文交给其他部门协作。",
        "",
        f"目标：{cleaned}",
        f"当前角色职责：{agent['intro']}",
        f"已绑定技能：{skills}",
    ]
    if attachments:
        lines.extend(["", "附件："])
        lines.extend(
            f"- {item['originalName']} ({item['size']} bytes): {item['path']}"
            for item in (
                public_attachment_metadata(attachment)
                for attachment in attachments
            )
        )
    lines.extend(["", "协作分工："])
    lines.extend(f"- {item['name']}：{item['intro']}" for item in related_agents)
    lines.extend(
        [
            "",
            "建议下一步：",
            "1. 在灵感中心选择一个入口，或点击“启动协作运行”。",
            "2. 让团队教练生成任务图，再交给测试部补验收标准。",
            "3. 用 dashboard 合约测试确认本地控制台仍可运行。",
        ]
    )
    return {
        "ok": True,
        "reply": clean_model_output("\n".join(lines)),
        "suggestedCommand": "uv run python -m unittest dashboard\\test_dashboard_contract.py",
        "agent": agent,
        "departments": [department["name"] for department in DEPARTMENTS],
    }


def run_command(args: list[str], timeout: int = 20) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        result = subprocess.run(  # noqa: S603
            args,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        return {
            "ok": False,
            "command": " ".join(args),
            "stdout": "",
            "stderr": f"{args[0]} was not found on PATH.",
            "output": f"{args[0]} was not found on PATH.",
            "returnCode": 127,
            "durationMs": round((time.perf_counter() - started) * 1000),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "command": " ".join(args),
            "stdout": "",
            "stderr": f"Timed out after {timeout}s.",
            "output": f"Timed out after {timeout}s.",
            "returnCode": 124,
            "durationMs": round((time.perf_counter() - started) * 1000),
        }

    output = (result.stdout or result.stderr or "").strip()
    stdout = result.stdout.strip()
    stderr = result.stderr.strip()
    display_output = "\n".join(part for part in [stdout, stderr] if part).strip()
    return {
        "ok": result.returncode == 0,
        "command": " ".join(args),
        "stdout": stdout,
        "stderr": stderr,
        "output": display_output or output,
        "returnCode": result.returncode,
        "durationMs": round((time.perf_counter() - started) * 1000),
    }


def local_crewai_version() -> str:
    try:
        return metadata.version("crewai")
    except metadata.PackageNotFoundError:
        init_path = ROOT / "lib" / "crewai" / "src" / "crewai" / "__init__.py"
        if not init_path.exists():
            return "unknown"
        match = re.search(
            r'__version__\s*=\s*["\']([^"\']+)["\']',
            init_path.read_text(encoding="utf-8"),
        )
        return match.group(1) if match else "unknown"


def internal_check(command: str, output: str, ok: bool = True) -> dict[str, Any]:
    return {
        "ok": ok,
        "command": command,
        "stdout": output,
        "stderr": "",
        "output": output,
        "returnCode": 0 if ok else 1,
        "durationMs": 0,
    }


def crewai_capabilities() -> dict[str, Any]:
    storage_dir = os.environ.get("CREWAI_STORAGE_DIR") or str(ROOT / ".crewai")
    recommended_commands = [
        "uv run crewai --help",
        "uv run crewai create crew crew_studio_team",
        "uv run crewai create flow crew_studio_flow",
        "uv run crewai flow --help",
        "uv run python -m unittest dashboard\\test_dashboard_contract.py",
        "uv run python -m py_compile dashboard\\server.py dashboard\\test_dashboard_contract.py",
        "node --check dashboard\\app.js",
    ]
    optimization_lanes = [
        {
            "id": "planning",
            "title": "规划前置",
            "status": "ready",
            "action": "Use Crew(planning=True) for multi-step work before kickoff.",
            "impact": "减少返工，先得到任务图、上下文和验收标准。",
            "evidence": "CrewAI planning mode adds a planning step before task execution.",
        },
        {
            "id": "memory",
            "title": "本地记忆",
            "status": "ready",
            "action": f"Keep scoped memory under {storage_dir}.",
            "impact": "让跨轮对话、角色上下文和复盘可以被复用。",
            "evidence": "CrewAI memory and Flow state should stay scoped and explicit.",
        },
        {
            "id": "events",
            "title": "事件驱动",
            "status": "active",
            "action": "Map CrewAI listener events to dashboard status timeline.",
            "impact": "把思考、分配、执行、汇总、审查变成可观察状态。",
            "evidence": "Event listeners provide the bridge from runtime events to UI timelines.",
        },
        {
            "id": "async-kickoff",
            "title": "异步执行",
            "status": "recommended",
            "action": "Use kickoff_async/akickoff for long-running crew execution.",
            "impact": "避免本地 HTTP 请求被真实 agent 团队长任务阻塞。",
            "evidence": "官方文档建议长任务使用 async kickoff；高并发优先 akickoff。",
        },
        {
            "id": "streaming",
            "title": "流式可见",
            "status": "recommended",
            "action": "Enable Crew(stream=True) and map chunks to streaming/task/tool states.",
            "impact": "用户不必等最终报告，能看到 agent、task、tool 与内容片段。",
            "evidence": "Streaming Crew Execution exposes task, agent, chunk type and tool call context.",
        },
        {
            "id": "flow-persistence",
            "title": "Flow 持久化",
            "status": "recommended",
            "action": "Wrap real crews in Flow state and persist resumable run metadata.",
            "impact": "长任务、人工确认和异常恢复都有稳定状态锚点。",
            "evidence": "Production Architecture recommends Flow-first state, control and observability.",
        },
        {
            "id": "structured-output",
            "title": "结构化输出",
            "status": "ready",
            "action": "Use output_pydantic/output_json for handoff data before rendering reports.",
            "impact": "减少解析失败，让报告、状态和复制内容更稳定。",
            "evidence": "CrewAI production guidance recommends structured outputs between tasks.",
        },
        {
            "id": "guardrails",
            "title": "任务护栏",
            "status": "ready",
            "action": "Attach task guardrails for minimum report quality and required evidence fields.",
            "impact": "在报告进入 dashboard 之前拦截过短、无证据或格式错乱的输出。",
            "evidence": "Task guardrails validate task outputs before acceptance.",
        },
        {
            "id": "tooling",
            "title": "工具层",
            "status": "ready",
            "action": "Expose MCP, CLI, file, test and diagnostics entry points as agent skills.",
            "impact": "让每个角色知道能调用什么工具、何时验证。",
            "evidence": "MCP tools belong behind explicit local control and security boundaries.",
        },
        {
            "id": "telemetry",
            "title": "本地基准",
            "status": "guarded",
            "action": "Set OTEL_SDK_DISABLED=true for local benchmark/diagnostic runs.",
            "impact": "降低本地测速和诊断时的外部噪声。",
            "evidence": "Telemetry should be explicit during local diagnostics and benchmarks.",
        },
        {
            "id": "state-observability",
            "title": "状态可观测",
            "status": "active",
            "action": "Expose thinking/assigning/agent_working/synthesizing/reviewing in every run.",
            "impact": "让你看到 agent team 现在在想、在分配，还是某个 agent 正在执行具体任务。",
            "evidence": "The dashboard status contract is shared by strip, matrix and timeline.",
        },
        {
            "id": "readable-output",
            "title": "输出可读性",
            "status": "active",
            "action": "Strip ANSI/control dividers, preserve headings/lists, keep copy buttons near every output.",
            "impact": "Agent 输出、命令日志、报告和建议命令都可以直接阅读和一键复制。",
            "evidence": "LLM hooks can sanitize request/response surfaces before user rendering.",
        },
        {
            "id": "conversation-lifecycle",
            "title": "对话生命周期",
            "status": "active",
            "action": "Persist create/select/delete/chat flows under the local state file.",
            "impact": "新对话、删除历史、消息归档和删除后的 fallback 都可预测。",
            "evidence": "Local state normalization repairs legacy conversation shape on read.",
        },
        {
            "id": "mcp-security",
            "title": "MCP 安全边界",
            "status": "guarded",
            "action": "Keep MCP/tool execution loopback-only with CSRF, content-type and size checks.",
            "impact": "本地控制面可用但不暴露跨站或远程写入入口。",
            "evidence": "CrewAI MCP docs include security considerations for tool exposure.",
        },
    ]
    capabilities = [
        {
            "id": "planning",
            "name": "Planning",
            "status": "available",
            "detail": "Crew(planning=True) adds step-by-step task planning before execution.",
        },
        {
            "id": "memory",
            "name": "Unified memory",
            "status": "available",
            "detail": "CrewAI Memory can recall scoped project, agent, and flow context.",
        },
        {
            "id": "events",
            "name": "Event listener",
            "status": "available",
            "detail": "CrewAI events can drive the dashboard task timeline and trace panel.",
        },
        {
            "id": "async-kickoff",
            "name": "Async kickoff",
            "status": "available",
            "detail": "akickoff/kickoff_async keep long work out of the UI request path.",
        },
        {
            "id": "streaming",
            "name": "Streaming chunks",
            "status": "available",
            "detail": "Crew(stream=True) can expose agent, task, chunk type and tool call context.",
        },
        {
            "id": "flow-persistence",
            "name": "Flow state",
            "status": "available",
            "detail": "Flow-first orchestration keeps state, control paths and observability together.",
        },
        {
            "id": "llm-hooks",
            "name": "LLM hooks",
            "status": "available",
            "detail": "Response sanitation can run before text reaches the dashboard copy surfaces.",
        },
        {
            "id": "local-control-plane",
            "name": "Local control plane",
            "status": "active",
            "detail": "Dashboard keeps chat/status fast and reserves real CrewAI for explicit execution.",
        },
        {
            "id": "readable-output",
            "name": "Readable output",
            "status": "active",
            "detail": "Model responses are cleaned and rendered with copyable markdown-lite surfaces.",
        },
    ]
    scorecard = [
        {
            "id": "startup",
            "label": "本地启动",
            "score": 95,
            "detail": "Python stdlib server + port fallback wrapper; no frontend build step required.",
        },
        {
            "id": "execution",
            "label": "任务执行",
            "score": 90,
            "detail": "Run creation records phase events, current status, agent, task, progress and artifacts.",
        },
        {
            "id": "observability",
            "label": "状态可观测",
            "score": 92,
            "detail": "Status strip, activity matrix, timeline and output log share the same status contract.",
        },
        {
            "id": "readability",
            "label": "输出可读性",
            "score": 94,
            "detail": "Responses remove transport noise and expose copy controls on messages, commands and reports.",
        },
        {
            "id": "safety",
            "label": "本地安全",
            "score": 88,
            "detail": "Loopback host/origin checks, CSRF token, JSON size cap and escaped rendering are enforced.",
        },
        {
            "id": "verification",
            "label": "验证闭环",
            "score": 90,
            "detail": "Contract tests, ruff, py_compile and JS syntax checks are listed as first-class commands.",
        },
        {
            "id": "docs",
            "label": "官方实践",
            "score": 88,
            "detail": "Flow-first、async kickoff、streaming、guardrails and MCP safety are mapped into the dashboard contract.",
        },
    ]
    return {
        "version": local_crewai_version(),
        "storageDir": storage_dir,
        "telemetryHint": "Set OTEL_SDK_DISABLED=true for local benchmark/diagnostic runs.",
        "capabilities": capabilities,
        "recommendedCommands": recommended_commands,
        "optimization": {
            "summary": "本地 CrewAI 优化以控制面为核心：快速状态、明确命令、异步长任务、事件可观测、记忆可复用、诊断可验证。",
            "lanes": optimization_lanes,
            "scorecard": scorecard,
            "executionPhases": EXECUTION_PHASES,
            "recommendedCommands": recommended_commands,
        },
    }


def diagnostics_payload() -> dict[str, Any]:
    return {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "checks": {
            "git": run_command(["git", "status", "--short", "--branch"]),
            "remote": run_command(["git", "remote", "-v"]),
            "python": run_command(["uv", "run", "python", "--version"]),
            "crewai": run_command(["uv", "run", "crewai", "--version"], timeout=45),
        },
        "maintenance": {
            "sync": "Run uv sync only as an explicit maintenance action; it can mutate the local environment.",
            "telemetry": "Diagnostics are local-first; benchmark runs should disable telemetry when timing matters.",
        },
    }


def skill_coverage() -> dict[str, Any]:
    selected = SKILLS
    agency_count = sum(1 for skill in selected if skill["agency"])
    large_count = sum(1 for skill in selected if skill["large"])
    mcp_count = sum(1 for skill in selected if skill["mcp"])
    return {
        "total": len(selected),
        "agency": agency_count,
        "large": large_count,
        "mcp": mcp_count,
        "passes": len(selected) >= 10 and agency_count >= 3 and large_count >= 1,
        "requirements": {
            "totalSkills": 10,
            "agencySkills": 3,
            "largeSkills": 1,
        },
    }


def default_team() -> dict[str, Any]:
    return {
        "id": "crew-ai-startup-company",
        "name": "AI创业公司 Team",
        "description": "复刻视频里的 CREW：一个人也能调度产品、设计、工程、市场、项目、运营、测试和特别组。",
        "processes": [
            "Flow lifecycle",
            "Sequential Crew",
            "Hierarchical Crew",
            "Human gate",
        ],
        "agents": [agent["id"] for agent in AGENTS],
        "skills": [skill["id"] for skill in SKILLS],
        "coverage": skill_coverage(),
    }


def initial_state() -> dict[str, Any]:
    seed_conversation_id = "conversation-welcome"
    return {
        "schemaVersion": STATE_SCHEMA_VERSION,
        "runs": [
            {
                "id": "seed-video-replica",
                "name": "视频复刻基线",
                "goal": "复刻 CREW - AI创业团队协作平台的部门树、智能体卡片、灵感中心、一键委派、对话和报告工作台。",
                "workflowId": "goal-to-plan",
                "mode": "simulated-control-plane",
                "status": "completed",
                "createdAt": "2026-05-20 04:00:00",
                "updatedAt": "2026-05-20 04:00:29",
                "owner": "crew-lead",
                "progress": 100,
                "currentStatus": {
                    "state": "completed",
                    "label": "已完成",
                    "agent": "审查官",
                    "task": "归档基线分析",
                    "detail": "视频复刻基线已形成报告和验证证据。",
                },
                "artifactIds": ["artifact-video-synthesis"],
            }
        ],
        "events": {
            "seed-video-replica": [
                {
                    "time": "04:00:01",
                    "type": "thinking",
                    "state": "thinking",
                    "agent": "趋势研究员",
                    "task": "解析参考视频",
                    "message": "解析抖音短链，确认视频主题、作者、时长和 UI 信号。",
                },
                {
                    "time": "04:00:08",
                    "type": "assigning",
                    "state": "assigning",
                    "agent": "团队教练",
                    "task": "拆分部门模型",
                    "message": "建立产品、设计、工程、市场、项目、运营、测试、特别组八部门模型。",
                },
                {
                    "time": "04:00:18",
                    "type": "agent_working",
                    "state": "working",
                    "agent": "优先级规划师",
                    "task": "生成任务图",
                    "message": "将灵感中心 CTA 交给产品团队生成任务图。",
                },
                {
                    "time": "04:00:29",
                    "type": "reviewing",
                    "state": "reviewing",
                    "agent": "API测试员",
                    "task": "锁定合约",
                    "message": "锁定 dashboard API 合约：status/config/chat/run。",
                },
            ]
        },
        "artifacts": [
            {
                "id": "artifact-video-synthesis",
                "runId": "seed-video-replica",
                "title": "逐帧理解摘要",
                "kind": "research-report",
                "owner": "趋势研究员",
                "content": "\n".join(VIDEO_REFERENCE["signals"]),
            }
        ],
        "conversations": [
            {
                "id": seed_conversation_id,
                "title": "欢迎使用 Crew Studio",
                "agentId": "crew-lead",
                "createdAt": "2026-05-20 04:00:00",
                "updatedAt": "2026-05-20 04:00:00",
                "messageCount": 1,
            }
        ],
        "messages": {
            seed_conversation_id: [
                {
                    "id": "msg-welcome",
                    "role": "assistant",
                    "agentId": "crew-lead",
                    "agentName": "Crew Studio",
                    "text": "选择左侧角色，或者从今日灵感开始委派任务。运行时状态会显示在顶部状态条和事件时间线里。",
                    "createdAt": "2026-05-20 04:00:00",
                    "meta": {"source": "system"},
                }
            ]
        },
        "attachments": {},
    }


def _read_state_unlocked() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return initial_state()
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return initial_state()
    seed = initial_state()
    data.setdefault("runs", seed["runs"])
    data.setdefault("events", seed["events"])
    data.setdefault("artifacts", seed["artifacts"])
    data.setdefault("conversations", seed["conversations"])
    data.setdefault("messages", seed["messages"])
    data.setdefault("attachments", seed["attachments"])
    data.setdefault("schemaVersion", STATE_SCHEMA_VERSION)
    return normalize_state(data)


def normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(event)
    event_type = str(normalized.get("type") or "")
    if event_type in LEGACY_EVENT_STATES:
        state, task = LEGACY_EVENT_STATES[event_type]
        normalized["state"] = normalized.get("state") or state
        normalized["task"] = normalized.get("task") or task
        normalized["type"] = "completed" if state == "completed" else state
    elif event_type in STATUS_LABELS:
        normalized["state"] = normalized.get("state") or event_type
    state = str(normalized.get("state") or normalized.get("type") or "waiting")
    normalized["state"] = state
    normalized["label"] = normalized.get("label") or STATUS_LABELS.get(state, state)
    agent_id = normalized.get("agentId")
    if not agent_id:
        agent_name = str(normalized.get("agent") or "")
        matched_agent = next(
            (item for item in AGENTS if item["name"] == agent_name),
            None,
        )
        if matched_agent:
            normalized["agentId"] = matched_agent["id"]
    normalized["task"] = normalized.get("task") or event_type or "协调任务"
    normalized["tool"] = normalized.get("tool") or ""
    normalized["progress"] = normalized.get("progress", 0)
    normalized["time"] = normalized.get("time") or ""
    return normalized


def normalize_run_status(
    run: dict[str, Any], events: list[dict[str, Any]]
) -> dict[str, Any]:
    normalized = dict(run)
    status = normalized.get("currentStatus")
    if isinstance(status, dict):
        state = (
            "completed"
            if status.get("state") == "crew_kickoff_completed"
            else status.get("state")
        )
        normalized["currentStatus"] = {
            **status,
            "state": state,
            "label": STATUS_LABELS.get(str(state), str(status.get("label") or state)),
        }
        return normalized
    if events:
        normalized["currentStatus"] = status_from_event(
            events[-1], str(normalized.get("status") or "running")
        )
    elif normalized.get("status"):
        state = str(normalized["status"])
        normalized["currentStatus"] = {
            "state": state,
            "label": STATUS_LABELS.get(state, state),
            "agent": "Crew Studio",
            "task": "运行状态",
            "detail": "",
            "time": normalized.get("updatedAt") or normalized.get("createdAt") or "",
        }
    return normalized


def normalize_conversation(conversation: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(conversation)
    conversation_id = str(
        normalized.get("id") or f"conversation-{uuid.uuid4().hex[:10]}"
    )
    normalized["id"] = conversation_id
    normalized["title"] = clean_model_output(str(normalized.get("title") or "新对话"))[
        :80
    ]
    normalized["agentId"] = agent_by_id(str(normalized.get("agentId") or "crew-lead"))[
        "id"
    ]
    normalized["createdAt"] = str(normalized.get("createdAt") or "")
    normalized["updatedAt"] = str(
        normalized.get("updatedAt") or normalized.get("createdAt") or ""
    )
    normalized["messageCount"] = int(normalized.get("messageCount") or 0)
    return normalized


def normalize_message(
    message: dict[str, Any], fallback_agent_id: str = "crew-lead"
) -> dict[str, Any]:
    agent = agent_by_id(str(message.get("agentId") or fallback_agent_id))
    return {
        "id": str(message.get("id") or f"msg-{uuid.uuid4().hex[:10]}"),
        "role": "assistant" if message.get("role") == "assistant" else "user",
        "agentId": agent["id"],
        "agentName": str(message.get("agentName") or agent["name"]),
        "text": clean_model_output(str(message.get("text") or "")),
        "createdAt": str(message.get("createdAt") or ""),
        "meta": message.get("meta") if isinstance(message.get("meta"), dict) else {},
    }


def normalize_attachment(attachment: dict[str, Any]) -> dict[str, Any]:
    attachment_id = str(attachment.get("id") or f"file-{uuid.uuid4().hex[:10]}")
    return {
        "id": attachment_id,
        "conversationId": str(attachment.get("conversationId") or ""),
        "originalName": clean_model_output(
            str(attachment.get("originalName") or "upload.bin")
        )[:180],
        "storedName": str(attachment.get("storedName") or ""),
        "contentType": str(
            attachment.get("contentType") or "application/octet-stream"
        ),
        "size": int(attachment.get("size") or 0),
        "sha256": str(attachment.get("sha256") or ""),
        "path": str(attachment.get("path") or ""),
        "createdAt": str(attachment.get("createdAt") or ""),
    }


def normalize_state(data: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(data)
    normalized["schemaVersion"] = STATE_SCHEMA_VERSION
    events_by_run: dict[str, list[dict[str, Any]]] = {}
    for run_id, events in normalized.get("events", {}).items():
        if not isinstance(events, list):
            continue
        events_by_run[str(run_id)] = [
            normalize_event(event) for event in events if isinstance(event, dict)
        ]
    normalized["events"] = events_by_run
    normalized["runs"] = [
        normalize_run_status(run, events_by_run.get(str(run.get("id")), []))
        for run in normalized.get("runs", [])
        if isinstance(run, dict)
    ]
    normalized["artifacts"] = [
        artifact
        for artifact in normalized.get("artifacts", [])
        if isinstance(artifact, dict)
    ][:MAX_STORED_ARTIFACTS]
    conversations = [
        normalize_conversation(conversation)
        for conversation in normalized.get("conversations", [])
        if isinstance(conversation, dict)
    ][:MAX_STORED_CONVERSATIONS]
    messages_by_conversation: dict[str, list[dict[str, Any]]] = {}
    raw_messages = normalized.get("messages", {})
    if isinstance(raw_messages, dict):
        for conversation in conversations:
            conversation_id = conversation["id"]
            raw_items = raw_messages.get(conversation_id, [])
            if not isinstance(raw_items, list):
                raw_items = []
            items = [
                normalize_message(
                    message, str(conversation.get("agentId") or "crew-lead")
                )
                for message in raw_items[-MAX_STORED_MESSAGES:]
                if isinstance(message, dict)
            ]
            messages_by_conversation[conversation_id] = items
            conversation["messageCount"] = len(items)
    if not conversations:
        conversations = initial_state()["conversations"]
        messages_by_conversation = initial_state()["messages"]
    normalized["conversations"] = conversations
    normalized["messages"] = messages_by_conversation
    raw_attachments = normalized.get("attachments", {})
    if isinstance(raw_attachments, dict):
        normalized["attachments"] = {
            str(attachment_id): normalize_attachment(attachment)
            for attachment_id, attachment in raw_attachments.items()
            if isinstance(attachment, dict)
        }
    else:
        normalized["attachments"] = {}
    return normalized


def read_state() -> dict[str, Any]:
    with STATE_LOCK:
        return _read_state_unlocked()


def _write_state_unlocked(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = STATE_PATH.with_name(f"{STATE_PATH.name}.tmp")
    temp_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temp_path, STATE_PATH)


def write_state(state: dict[str, Any]) -> None:
    with STATE_LOCK:
        _write_state_unlocked(state)


def safe_filename(filename: str) -> str:
    name = Path(filename or "upload.bin").name.strip().strip(".")
    name = SAFE_FILENAME_RE.sub("_", name)
    name = "_".join(part for part in name.split() if part)
    if not name:
        name = "upload.bin"
    return name[:180]


def upload_path_is_safe(path: Path) -> bool:
    try:
        resolved = path.resolve()
        root = UPLOAD_DIR.resolve()
    except OSError:
        return False
    return resolved == root or root in resolved.parents


def parse_multipart_upload(
    content_type: str, body: bytes
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    header = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n"
    ).encode("utf-8")
    message = BytesParser(policy=email_policy_default).parsebytes(header + body)
    if not message.is_multipart():
        return {}, []

    fields: dict[str, str] = {}
    files: list[dict[str, Any]] = []
    for part in message.iter_parts():
        disposition = part.get_content_disposition()
        if disposition != "form-data":
            continue
        name = str(part.get_param("name", header="content-disposition") or "")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            files.append(
                {
                    "field": name,
                    "filename": filename,
                    "contentType": part.get_content_type()
                    or "application/octet-stream",
                    "content": payload,
                }
            )
        elif name:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def store_upload_file(
    *,
    conversation_id: str,
    filename: str,
    content_type: str,
    content: bytes,
) -> dict[str, Any]:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    attachment_id = f"file-{uuid.uuid4().hex[:12]}"
    stored_name = (
        f"{time.strftime('%Y%m%d-%H%M%S')}-{attachment_id}-{safe_filename(filename)}"
    )
    path = UPLOAD_DIR / stored_name
    if not upload_path_is_safe(path):
        raise ValueError("Unsafe upload path")
    path.write_bytes(content)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    return {
        "id": attachment_id,
        "conversationId": conversation_id,
        "originalName": safe_filename(filename),
        "storedName": stored_name,
        "contentType": content_type or "application/octet-stream",
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "path": str(path),
        "createdAt": now,
    }


def prune_attachments_unlocked(state: dict[str, Any]) -> None:
    attachments = state.setdefault("attachments", {})
    if len(attachments) <= MAX_STORED_ATTACHMENTS:
        return
    ordered = sorted(
        attachments.values(),
        key=lambda item: str(item.get("createdAt") or ""),
        reverse=True,
    )
    retained = {item["id"] for item in ordered[:MAX_STORED_ATTACHMENTS]}
    removed = [
        item for item in ordered[MAX_STORED_ATTACHMENTS:] if item.get("id") not in retained
    ]
    state["attachments"] = {
        attachment_id: attachment
        for attachment_id, attachment in attachments.items()
        if attachment_id in retained
    }
    for attachment in removed:
        path = Path(str(attachment.get("path") or ""))
        if upload_path_is_safe(path) and path.exists() and path.is_file():
            path.unlink()


def claim_attachments_unlocked(
    state: dict[str, Any], attachment_ids: list[str], conversation_id: str
) -> tuple[list[dict[str, Any]], list[str]]:
    attachments = state.setdefault("attachments", {})
    active_conversation_ids = {
        str(item.get("id") or "")
        for item in state.get("conversations", [])
        if isinstance(item, dict)
    }
    claimed: list[dict[str, Any]] = []
    missing: list[str] = []
    for attachment_id in attachment_ids:
        attachment = attachments.get(attachment_id)
        if not isinstance(attachment, dict):
            missing.append(attachment_id)
            continue
        current_conversation = str(attachment.get("conversationId") or "")
        if (
            current_conversation
            and current_conversation != conversation_id
            and current_conversation in active_conversation_ids
        ):
            missing.append(attachment_id)
            continue
        attachment["conversationId"] = conversation_id
        claimed.append(attachment)
    return claimed, missing


def purge_conversation_attachments_unlocked(
    state: dict[str, Any], conversation_id: str
) -> tuple[list[str], list[dict[str, str]]]:
    attachments = state.setdefault("attachments", {})
    purged: list[str] = []
    failed_deletes: list[dict[str, str]] = []
    for attachment_id, attachment in list(attachments.items()):
        if str(attachment.get("conversationId") or "") != conversation_id:
            continue
        path = Path(str(attachment.get("path") or ""))
        if upload_path_is_safe(path) and path.exists() and path.is_file():
            try:
                path.unlink()
            except OSError as error:
                failed_deletes.append(
                    {"id": str(attachment_id), "error": str(error)}
                )
        attachments.pop(attachment_id, None)
        purged.append(str(attachment_id))
    return purged, failed_deletes


def attachments_by_ids(attachment_ids: list[str]) -> list[dict[str, Any]]:
    state = read_state()
    attachments = state.get("attachments", {})
    return [
        attachment
        for attachment_id in attachment_ids
        if isinstance((attachment := attachments.get(attachment_id)), dict)
    ]


def resolve_run_attachments(
    attachment_ids: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    state = read_state()
    attachments = state.get("attachments", {})
    resolved: list[dict[str, Any]] = []
    missing: list[str] = []
    for attachment_id in attachment_ids:
        attachment = attachments.get(attachment_id)
        if isinstance(attachment, dict):
            resolved.append(attachment)
        else:
            missing.append(attachment_id)
    return resolved, missing


def build_report(goal: str, workflow: dict[str, Any], owner: dict[str, Any]) -> str:
    stages = "\n".join(f"- {stage}" for stage in workflow["stages"])
    skills = "\n".join(
        f"- {skill['name']}：{skill['coverage']}" for skill in SKILLS[:12]
    )
    return (
        f"# {workflow['name']} 协作报告\n\n"
        f"目标：{goal}\n\n"
        f"负责人：{owner['name']}（{owner['intro']}）\n\n"
        "## 当前状态可读性\n"
        "- 顶部状态条显示思考中、分配任务、Agent 执行、调用工具、流式输出、汇总中、审查中、归档中、已完成。\n"
        "- 每条事件都带 agent、task、tool、progress 和 message，方便追踪 agent team 正在做什么。\n"
        "- 报告、对话、命令和日志都保留一键复制入口。\n\n"
        "## Flow 阶段\n"
        f"{stages}\n\n"
        "## 默认技能矩阵\n"
        f"{skills}\n\n"
        "## CrewAI 映射\n"
        "- Agent.role/goal/backstory 对应角色卡。\n"
        "- Task.description/expected_output/context 对应任务图。\n"
        "- Flow 负责确定性生命周期和人类确认点。\n"
        "- Event timeline 记录 task、agent、tool、memory、skill 与 checkpoint 事件。\n"
    )


def status_from_event(
    event: dict[str, Any], fallback_state: str = "running"
) -> dict[str, Any]:
    state = str(event.get("state") or event.get("type") or fallback_state)
    return {
        "state": state,
        "label": STATUS_LABELS.get(state, state),
        "agent": event.get("agent") or "Crew Studio",
        "task": event.get("task") or event.get("type") or "协调任务",
        "detail": event.get("message") or "",
        "tool": event.get("tool") or "",
        "progress": event.get("progress"),
        "time": event.get("time") or time.strftime("%H:%M:%S"),
    }


def agent_activity_snapshot(
    runs: list[dict[str, Any]], events_by_run: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    latest_by_agent: dict[str, dict[str, Any]] = {}
    for run in runs:
        run_id = str(run.get("id") or "")
        latest_in_run: dict[str, dict[str, Any]] = {}
        for event in events_by_run.get(run_id, []):
            agent_name = str(event.get("agent") or "")
            if not agent_name:
                continue
            latest_in_run[agent_name] = {
                "runId": run_id,
                "runName": run.get("name") or "",
                "goal": run.get("goal") or "",
                "state": event.get("state") or event.get("type") or "waiting",
                "label": STATUS_LABELS.get(
                    str(event.get("state") or event.get("type") or "waiting"),
                    str(event.get("state") or event.get("type") or "waiting"),
                ),
                "task": event.get("task") or "等待任务",
                "detail": event.get("message") or "",
                "tool": event.get("tool") or "",
                "progress": event.get("progress") or run.get("progress") or 0,
                "time": event.get("time") or "",
            }
        for agent_name, latest in latest_in_run.items():
            latest_by_agent.setdefault(agent_name, latest)

    activity: list[dict[str, Any]] = []
    for agent in AGENTS:
        latest = latest_by_agent.get(agent["name"])
        activity.append(
            {
                "agentId": agent["id"],
                "agentName": agent["name"],
                "department": agent["department"],
                "avatar": agent["avatar"],
                "model": agent["model"],
                "state": latest["state"] if latest else "waiting",
                "label": latest["label"] if latest else STATUS_LABELS["waiting"],
                "task": latest["task"] if latest else "等待分配",
                "detail": latest["detail"] if latest else agent["intro"],
                "tool": latest["tool"] if latest else "",
                "progress": latest["progress"] if latest else 0,
                "time": latest["time"] if latest else "",
                "runId": latest["runId"] if latest else "",
                "runName": latest["runName"] if latest else "",
            }
        )
    return activity


def run_events_for(
    goal: str, workflow: dict[str, Any], owner: dict[str, Any]
) -> list[dict[str, Any]]:
    clock = time.strftime("%H:%M:%S")
    reviewer = agent_by_id("reviewer")
    tester = agent_by_id("api-tester")
    toolsmith = agent_by_id("toolsmith")
    planner = agent_by_id("priority-planner")

    def event(
        *,
        state: str,
        agent: dict[str, Any],
        task: str,
        message: str,
        progress: int,
        tool: str = "Crew Studio",
    ) -> dict[str, Any]:
        return {
            "time": clock,
            "type": state,
            "state": state,
            "label": STATUS_LABELS.get(state, state),
            "agent": agent["name"],
            "agentId": agent["id"],
            "task": task,
            "message": message,
            "progress": progress,
            "tool": tool,
        }

    return [
        event(
            state="thinking",
            agent=agent_by_id("crew-lead"),
            task="理解目标",
            message=f"思考中：正在理解目标「{goal}」，并匹配 CrewAI Flow、Crew、Memory 与事件监听能力。",
            progress=12,
        ),
        event(
            state="assigning",
            agent=agent_by_id("crew-lead"),
            task="分配任务",
            message=f"分配任务：将「{workflow['name']}」交给 {owner['name']} 主导，测试与审查并行跟进。",
            progress=26,
            tool="CrewAI process router",
        ),
        event(
            state="agent_working",
            agent=planner,
            task="拆任务图",
            message=f"{planner['name']} 正在把目标拆成阶段、负责人、输入、输出和验收条件。",
            progress=40,
            tool="Planning matrix",
        ),
        event(
            state="agent_working",
            agent=owner,
            task=workflow["stages"][0],
            message=f"{owner['name']} 正在进行「{workflow['stages'][0]}」，并把上下文写入本地运行记录。",
            progress=55,
            tool="CrewAI task context",
        ),
        event(
            state="agent_working",
            agent=toolsmith,
            task="CrewAI 控制面映射",
            message="集成工具匠正在检查 planning、memory、async kickoff、event listener 与 CLI 诊断入口。",
            progress=70,
            tool="MCP + CLI bridge",
        ),
        event(
            state="tool_calling",
            agent=toolsmith,
            task="调用工具",
            message="集成工具匠正在调用本地命令、MCP 入口和测试工具，为当前任务补齐可验证证据。",
            progress=76,
            tool="Local MCP / CLI tools",
        ),
        event(
            state="streaming",
            agent=owner,
            task="流式输出",
            message=f"{owner['name']} 正在把阶段性结果写入可读报告，输出可随时复制。",
            progress=82,
            tool="Crew(stream=True) pattern",
        ),
        event(
            state="synthesizing",
            agent=tester,
            task="汇总可验收产物",
            message="API测试员正在汇总事件、报告、复制入口和合约测试建议。",
            progress=88,
            tool="Dashboard contract",
        ),
        event(
            state="reviewing",
            agent=reviewer,
            task="质量审查",
            message="审查官正在检查输出是否可复制、状态是否可追踪、是否保留本地优先与安全边界。",
            progress=96,
            tool="Quality gate",
        ),
        event(
            state="saving",
            agent=agent_by_id("crew-lead"),
            task="保存运行状态",
            message="团队教练正在保存对话、事件、报告和下一次可复用的推荐命令。",
            progress=99,
            tool="State archive",
        ),
        event(
            state="completed",
            agent=reviewer,
            task="归档报告",
            message="运行完成：结构化报告、事件时间线和当前状态已经归档。",
            progress=100,
            tool="State archive",
        ),
    ]


def create_run(payload: dict[str, Any]) -> dict[str, Any]:
    goal = str(payload.get("goal") or "启动一个 CrewAI Agent Team 协作运行").strip()
    workflow_id = str(payload.get("workflowId") or "goal-to-plan")
    owner_id = str(payload.get("agentId") or "crew-lead")
    attachment_ids = [
        str(item)
        for item in payload.get("attachmentIds", [])
        if isinstance(item, str)
    ]
    attachments, missing_attachments = resolve_run_attachments(attachment_ids)
    if missing_attachments:
        return {
            "ok": False,
            "error": f"Unknown attachment ids: {', '.join(missing_attachments)}",
        }
    execute_local = bool(payload.get("localExecution")) and LOCAL_EXECUTION_ENABLED
    workflow = next(
        (item for item in WORKFLOWS if item["id"] == workflow_id), WORKFLOWS[0]
    )
    owner = agent_by_id(owner_id or workflow["owner"])
    run_id = f"run-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    artifact_id = f"artifact-{uuid.uuid4().hex[:10]}"
    execution_result: dict[str, Any] | None = None
    if execute_local:
        execution_result = call_codex_model(goal, owner["id"], attachments)

    completed = execution_result is None or bool(execution_result.get("ok", True))
    run = {
        "id": run_id,
        "name": workflow["name"],
        "goal": goal,
        "workflowId": workflow["id"],
        "mode": "local-cli" if execute_local else "simulated-control-plane",
        "status": "completed" if completed else "failed",
        "createdAt": now,
        "updatedAt": now,
        "owner": owner["id"],
        "progress": 100 if completed else 0,
        "artifactIds": [artifact_id],
        "attachments": [public_attachment_metadata(item) for item in attachments],
    }
    events = run_events_for(goal, workflow, owner)
    if execute_local and execution_result is not None:
        route = execution_result.get("route") or select_local_cli(
            goal, owner["id"], attachments
        )
        events.insert(
            -1,
            {
                "time": time.strftime("%H:%M:%S"),
                "type": "tool_calling",
                "state": "tool_calling",
                "label": STATUS_LABELS["tool_calling"],
                "agent": owner["name"],
                "agentId": owner["id"],
                "task": "Local CLI execution",
                "message": f"Routed to {route['name']} for {route.get('reason', 'local execution')}.",
                "progress": 94 if completed else 0,
                "tool": execution_result.get("suggestedCommand") or route["command"],
            },
        )
        if not completed:
            events.append(
                {
                    "time": time.strftime("%H:%M:%S"),
                    "type": "failed",
                    "state": "failed",
                    "label": STATUS_LABELS["failed"],
                    "agent": owner["name"],
                    "agentId": owner["id"],
                    "task": "Local CLI failed",
                    "message": str(execution_result.get("error") or "Local CLI failed"),
                    "progress": 0,
                    "tool": execution_result.get("suggestedCommand") or route["command"],
                }
            )
    run["currentStatus"] = status_from_event(
        events[-1], "completed" if completed else "failed"
    )
    content = build_report(goal, workflow, owner)
    if execution_result is not None:
        attachment_lines = "\n".join(
            f"- {item['originalName']}: {item['path']}"
            for item in (public_attachment_metadata(attachment) for attachment in attachments)
        )
        result_text = str(
            execution_result.get("reply") or execution_result.get("error") or ""
        )
        if not completed and execution_result.get("error"):
            result_text = "\n\n".join(
                [
                    f"Error: {execution_result.get('error')}",
                    result_text,
                ]
            ).strip()
        content = "\n\n".join(
            [
                f"# {workflow['name']} Local Execution",
                f"Provider: {execution_result.get('provider')}",
                f"Command: {execution_result.get('suggestedCommand')}",
                "## Attachments",
                attachment_lines or "- none",
                "## Result",
                result_text,
            ]
        )
    artifact = {
        "id": artifact_id,
        "runId": run_id,
        "title": f"{workflow['name']} 报告",
        "kind": "markdown-report",
        "owner": owner["name"],
        "content": content,
    }
    with STATE_LOCK:
        state = _read_state_unlocked()
        state["runs"].insert(0, run)
        state.setdefault("events", {})[run_id] = events
        state["artifacts"].insert(0, artifact)
        state["runs"] = state["runs"][:MAX_STORED_RUNS]
        retained_run_ids = {item["id"] for item in state["runs"]}
        state["events"] = {
            retained_run_id: run_events
            for retained_run_id, run_events in state.get("events", {}).items()
            if retained_run_id in retained_run_ids
        }
        state["artifacts"] = [
            item for item in state["artifacts"] if item.get("runId") in retained_run_ids
        ][:MAX_STORED_ARTIFACTS]
        _write_state_unlocked(state)
    return {"ok": completed, "run": run, "events": events, "artifact": artifact}


def workspace_status() -> dict[str, Any]:
    files = ["pyproject.toml", "uv.lock", ".python-version", "README.md", "LICENSE"]
    lib_dir = ROOT / "lib"
    packages = (
        sorted(path.name for path in lib_dir.iterdir() if path.is_dir())
        if lib_dir.exists()
        else []
    )
    crewai = crewai_capabilities()

    checks = {
        "workspace": internal_check(
            "internal:workspace-files", f"{len(packages)} local packages"
        ),
        "python": internal_check("internal:python-version", sys.version.split()[0]),
        "crewai": internal_check(
            "internal:crewai-version", crewai["version"], crewai["version"] != "unknown"
        ),
    }
    for provider_id, spec in local_cli_availability().items():
        checks[provider_id] = internal_check(
            f"internal:{spec['command']}-path",
            spec["source"] or f"{spec['command']} not found",
            bool(spec["available"]),
        )

    return {
        "root": str(ROOT),
        "dashboardDir": str(DASHBOARD_DIR),
        "statePath": str(STATE_PATH),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": [{"name": name, "exists": (ROOT / name).exists()} for name in files],
        "packages": packages,
        "checks": checks,
        "crewai": crewai,
        "optimization": crewai["optimization"],
        "modelConfig": public_model_config(),
        "localExecution": local_execution_payload(),
        "quickCommands": [
            "uv run crewai --help",
            "uv run crewai create crew crew_studio_team",
            "uv run crewai create flow crew_studio_flow",
            "uv run crewai flow --help",
            "uv run python -m unittest dashboard\\test_dashboard_contract.py",
            "uv run python -m py_compile dashboard\\server.py",
            "uv run crewai memory",
        ],
        "diagnosticsPath": "/api/diagnostics",
        "actions": [
            {
                "id": key,
                "title": action["title"],
                "description": action["description"],
                "command": " ".join(action["args"]),
            }
            for key, action in ACTIONS.items()
        ],
        "coverage": skill_coverage(),
    }


def cached_workspace_status() -> dict[str, Any]:
    now = time.monotonic()
    with STATUS_LOCK:
        payload = STATUS_CACHE.get("payload")
        if payload is not None and now < float(STATUS_CACHE.get("expiresAt") or 0.0):
            return payload

        payload = workspace_status()
        STATUS_CACHE["payload"] = payload
        STATUS_CACHE["expiresAt"] = now + STATUS_CACHE_TTL_SECONDS
        return payload


def create_conversation(payload: dict[str, Any]) -> dict[str, Any]:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    agent = agent_by_id(str(payload.get("agentId") or "crew-lead"))
    title = clean_model_output(
        str(payload.get("title") or f"与{agent['name']}的新对话")
    ).strip()
    if not title:
        title = f"与{agent['name']}的新对话"
    conversation = {
        "id": f"conversation-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}",
        "title": title[:80],
        "agentId": agent["id"],
        "createdAt": now,
        "updatedAt": now,
        "messageCount": 0,
    }
    with STATE_LOCK:
        state = _read_state_unlocked()
        state["conversations"].insert(0, conversation)
        state.setdefault("messages", {})[conversation["id"]] = []
        state["conversations"] = state["conversations"][:MAX_STORED_CONVERSATIONS]
        retained_ids = {item["id"] for item in state["conversations"]}
        state["messages"] = {
            conversation_id: messages
            for conversation_id, messages in state.get("messages", {}).items()
            if conversation_id in retained_ids
        }
        _write_state_unlocked(state)
    return {"conversation": conversation, "messages": []}


def conversation_detail(conversation_id: str) -> dict[str, Any] | None:
    state = read_state()
    conversation = next(
        (
            item
            for item in state.get("conversations", [])
            if item["id"] == conversation_id
        ),
        None,
    )
    if conversation is None:
        return None
    messages = state.get("messages", {}).get(conversation_id, [])
    detail = dict(conversation)
    detail["messageCount"] = len(messages)
    detail["messages"] = messages
    return {"conversation": detail, "messages": messages}


def delete_conversation(conversation_id: str) -> dict[str, Any] | None:
    with STATE_LOCK:
        state = _read_state_unlocked()
        before = len(state.get("conversations", []))
        state["conversations"] = [
            item
            for item in state.get("conversations", [])
            if item["id"] != conversation_id
        ]
        if len(state["conversations"]) == before:
            return None
        state.setdefault("messages", {}).pop(conversation_id, None)
        purged_attachments, failed_attachment_deletes = (
            purge_conversation_attachments_unlocked(state, conversation_id)
        )
        if not state["conversations"]:
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            replacement_id = (
                f"conversation-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
            )
            state["conversations"].append(
                {
                    "id": replacement_id,
                    "title": "新对话",
                    "agentId": "crew-lead",
                    "createdAt": now,
                    "updatedAt": now,
                    "messageCount": 0,
                }
            )
            state.setdefault("messages", {})[replacement_id] = []
        _write_state_unlocked(state)
    return {
        "deletedId": conversation_id,
        "deletedAttachmentIds": purged_attachments,
        "attachmentDeleteErrors": failed_attachment_deletes,
        "conversations": read_state()["conversations"],
    }


def append_conversation_message(
    state: dict[str, Any],
    conversation_id: str,
    *,
    role: str,
    text: str,
    agent: dict[str, Any],
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    message = {
        "id": f"msg-{uuid.uuid4().hex[:10]}",
        "role": role,
        "agentId": agent["id"],
        "agentName": agent["name"],
        "text": clean_model_output(text),
        "createdAt": now,
        "meta": meta or {},
    }
    messages = state.setdefault("messages", {}).setdefault(conversation_id, [])
    messages.append(message)
    state["messages"][conversation_id] = messages[-MAX_STORED_MESSAGES:]
    for conversation in state.get("conversations", []):
        if conversation["id"] == conversation_id:
            conversation["agentId"] = agent["id"]
            conversation["updatedAt"] = now
            conversation["messageCount"] = len(state["messages"][conversation_id])
            break
    state["conversations"].sort(
        key=lambda item: str(item.get("updatedAt", "")), reverse=True
    )
    return message


def chat_turn_lock(conversation_id: str) -> threading.Lock:
    with STATE_LOCK:
        return CHAT_TURN_LOCKS.setdefault(conversation_id, threading.Lock())


def app_contract() -> dict[str, Any]:
    return {
        "version": API_CONTRACT_VERSION,
        "stateSchemaVersion": STATE_SCHEMA_VERSION,
        "statusCatalog": {
            "labels": STATUS_LABELS,
            "classes": STATUS_CATALOG,
        },
        "taskStatusSequence": [
            phase["id"] for phase in EXECUTION_PHASES
        ],
        "executionPhases": EXECUTION_PHASES,
        "statusDetailFields": [
            "state",
            "label",
            "agent",
            "task",
            "detail",
            "tool",
            "progress",
            "time",
        ],
        "copySurfaces": [
            "chat-message",
            "chat-attachment",
            "suggested-command",
            "run-report",
            "workspace-log",
            "command-row",
            "output-card",
            "conversation-copy",
        ],
        "endpoints": {
            "app": "/api/app",
            "status": "/api/status",
            "diagnostics": "/api/diagnostics",
            "runs": "/api/runs",
            "runDetail": "/api/runs/{id}",
            "conversations": "/api/conversations",
            "conversationDetail": "/api/conversations/{id}",
            "chat": "/api/chat",
            "uploads": "/api/uploads",
        },
        "limits": {
            "jsonBodyBytes": MAX_JSON_BODY_BYTES,
            "uploadBodyBytes": MAX_UPLOAD_BODY_BYTES,
            "uploadFileBytes": MAX_UPLOAD_FILE_BYTES,
            "storedRuns": MAX_STORED_RUNS,
            "storedArtifacts": MAX_STORED_ARTIFACTS,
            "storedConversations": MAX_STORED_CONVERSATIONS,
            "storedMessages": MAX_STORED_MESSAGES,
            "storedAttachments": MAX_STORED_ATTACHMENTS,
        },
        "localExecution": local_execution_payload(),
    }


def app_payload() -> dict[str, Any]:
    state = read_state()
    return {
        "contract": app_contract(),
        "csrfToken": CSRF_TOKEN,
        "reference": VIDEO_REFERENCE,
        "departments": DEPARTMENTS,
        "agents": AGENTS,
        "skills": SKILLS,
        "team": default_team(),
        "inspirations": INSPIRATIONS,
        "workflows": WORKFLOWS,
        "models": MODEL_OPTIONS,
        "localExecution": local_execution_payload(),
        "executionPhases": EXECUTION_PHASES,
        "runs": state["runs"],
        "artifacts": state["artifacts"],
        "conversations": state["conversations"],
        "attachments": [
            public_attachment_metadata(item)
            for item in state.get("attachments", {}).values()
        ],
        "agentActivity": agent_activity_snapshot(
            state["runs"], state.get("events", {})
        ),
        "coverage": skill_coverage(),
    }


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(DASHBOARD_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stdout.write(f"{self.log_date_time_string()} - {format % args}\n")

    def send_head(self):
        if self.path.startswith("/api/"):
            return super().send_head()

        path = self.translate_path(self.path)
        if os.path.isdir(path):
            parts = urlparse(self.path)
            if not parts.path.endswith("/"):
                self.send_response(HTTPStatus.MOVED_PERMANENTLY)
                new_url = parts._replace(path=f"{parts.path}/").geturl()
                self.send_header("Location", new_url)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return None
            for index in ("index.html", "index.htm"):
                index_path = os.path.join(path, index)
                if os.path.isfile(index_path):
                    path = index_path
                    break
            else:
                return self.list_directory(path)

        if path.endswith("/"):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None

        try:
            f = open(path, "rb")  # noqa: SIM115
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None

        try:
            fs = os.fstat(f.fileno())
            if "If-Modified-Since" in self.headers and "If-None-Match" not in self.headers:
                try:
                    ims = email.utils.parsedate_to_datetime(
                        self.headers["If-Modified-Since"]
                    )
                except (TypeError, IndexError, OverflowError, ValueError):
                    pass
                else:
                    if ims.tzinfo is None:
                        ims = ims.replace(tzinfo=datetime.UTC)
                    if ims.tzinfo is datetime.UTC:
                        last_modified = datetime.datetime.fromtimestamp(
                            fs.st_mtime, datetime.UTC
                        ).replace(microsecond=0)
                        if last_modified <= ims:
                            self.send_response(HTTPStatus.NOT_MODIFIED)
                            self.send_header("Cache-Control", "no-store")
                            self.end_headers()
                            f.close()
                            return None

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-type", self.guess_type(path))
            self.send_header("Content-Length", str(fs[6]))
            self.send_header("Last-Modified", self.date_time_string(fs.st_mtime))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return f
        except Exception:
            f.close()
            raise

    def is_loopback_host(self, value: str | None) -> bool:
        return is_loopback_address(value)

    def is_loopback_peer(self) -> bool:
        return is_loopback_address(str(self.client_address[0]))

    def validate_loopback_request(self) -> bool:
        if not self.is_loopback_peer():
            self.send_error(HTTPStatus.FORBIDDEN, "Client must be loopback")
            return False
        if not self.is_loopback_host(self.headers.get("Host")):
            self.send_error(HTTPStatus.FORBIDDEN, "Host must be loopback")
            return False
        return True

    def validate_post_request(self) -> bool:
        if not self.validate_loopback_request():
            return False

        origin = self.headers.get("Origin")
        if origin:
            if not self.is_loopback_host(origin):
                self.send_error(HTTPStatus.FORBIDDEN, "Origin must be loopback")
                return False

        content_type = (
            (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        )
        if content_type != "application/json":
            self.send_error(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                "Content-Type must be application/json",
            )
            return False

        token = self.headers.get("X-Crew-Studio-Token") or ""
        if not hmac.compare_digest(token, CSRF_TOKEN):
            self.send_error(HTTPStatus.FORBIDDEN, "Invalid Crew Studio token")
            return False

        return True

    def validate_mutation_request(self, *, require_json: bool) -> bool:
        if not self.validate_loopback_request():
            return False

        origin = self.headers.get("Origin")
        if origin:
            if not self.is_loopback_host(origin):
                self.send_error(HTTPStatus.FORBIDDEN, "Origin must be loopback")
                return False

        if require_json:
            content_type = (
                (self.headers.get("Content-Type") or "")
                .split(";", 1)[0]
                .strip()
                .lower()
            )
            if content_type != "application/json":
                self.send_error(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    "Content-Type must be application/json",
                )
                return False

        token = self.headers.get("X-Crew-Studio-Token") or ""
        if not hmac.compare_digest(token, CSRF_TOKEN):
            self.send_error(HTTPStatus.FORBIDDEN, "Invalid Crew Studio token")
            return False

        return True

    def validate_upload_request(self) -> bool:
        if not self.validate_mutation_request(require_json=False):
            return False
        content_type = (self.headers.get("Content-Type") or "").lower()
        if not content_type.startswith("multipart/form-data"):
            self.send_error(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                "Content-Type must be multipart/form-data",
            )
            return False
        return True

    def do_GET(self) -> None:
        if not self.validate_loopback_request():
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/api/status":
            self.send_json(cached_workspace_status())
            return
        if path == "/api/diagnostics":
            self.send_json(diagnostics_payload())
            return
        if path == "/api/config":
            self.send_json(public_model_config())
            return
        if path == "/api/app":
            self.send_json(app_payload())
            return
        if path == "/api/reference":
            self.send_json(VIDEO_REFERENCE)
            return
        if path == "/api/teams":
            self.send_json(
                {
                    "teams": [default_team()],
                    "departments": DEPARTMENTS,
                    "agents": AGENTS,
                }
            )
            return
        if path == "/api/workflows":
            self.send_json({"workflows": WORKFLOWS})
            return
        if path == "/api/skills":
            self.send_json({"skills": SKILLS, "coverage": skill_coverage()})
            return
        if path == "/api/inspirations":
            self.send_json({"inspirations": INSPIRATIONS})
            return
        if path == "/api/runs":
            self.send_json({"runs": read_state()["runs"]})
            return
        if path == "/api/artifacts":
            self.send_json({"artifacts": read_state()["artifacts"]})
            return
        if path == "/api/conversations":
            self.send_json({"conversations": read_state()["conversations"]})
            return
        if path.startswith("/api/conversations/"):
            self.handle_conversation_get(path)
            return
        if path.startswith("/api/runs/"):
            self.handle_run_get(path)
            return
        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def handle_run_get(self, path: str) -> None:
        parts = path.strip("/").split("/")
        if len(parts) < 3:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        run_id = parts[2]
        state = read_state()
        run = next((item for item in state["runs"] if item["id"] == run_id), None)
        if run is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown run")
            return
        if len(parts) == 4 and parts[3] == "events":
            self.send_json({"events": state.get("events", {}).get(run_id, [])})
            return
        self.send_json(
            {
                "run": run,
                "events": state.get("events", {}).get(run_id, []),
                "artifacts": [
                    item for item in state["artifacts"] if item.get("runId") == run_id
                ],
            }
        )

    def handle_conversation_get(self, path: str) -> None:
        parts = path.strip("/").split("/")
        if len(parts) != 3:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        detail = conversation_detail(parts[2])
        if detail is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown conversation")
            return
        self.send_json(detail)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/uploads":
            if not self.validate_upload_request():
                return
            self.handle_upload()
            return

        if not self.validate_post_request():
            return

        if parsed.path == "/api/chat":
            self.handle_chat()
            return
        if parsed.path == "/api/runs":
            payload = self.read_json_payload()
            if payload is None:
                return
            result = create_run(payload)
            if result.get("ok") is False and "run" not in result:
                self.send_error(
                    HTTPStatus.BAD_REQUEST,
                    str(result.get("error") or "Unable to create run"),
                )
                return
            self.send_json(result)
            return
        if parsed.path == "/api/conversations":
            payload = self.read_json_payload()
            if payload is None:
                return
            self.send_json(create_conversation(payload))
            return
        if parsed.path != "/api/run":
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        payload = self.read_json_payload()
        if payload is None:
            return

        action_id = payload.get("id")
        action = ACTIONS.get(action_id)
        if action is None:
            self.send_error(HTTPStatus.BAD_REQUEST, "Unknown action")
            return

        result = run_command(action["args"], timeout=action["timeout"])
        result["title"] = action["title"]
        self.send_json(result)

    def do_DELETE(self) -> None:
        if not self.validate_mutation_request(require_json=False):
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if not path.startswith("/api/conversations/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        parts = path.strip("/").split("/")
        if len(parts) != 3:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        deleted = delete_conversation(parts[2])
        if deleted is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown conversation")
            return
        self.send_json(deleted)

    def handle_upload(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid Content-Length")
            return
        if length <= 0:
            self.send_error(HTTPStatus.BAD_REQUEST, "Upload body is empty")
            return
        if length > MAX_UPLOAD_BODY_BYTES:
            self.rfile.read(min(length, MAX_UPLOAD_BODY_BYTES + 1))
            self.send_error(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Upload payload is too large"
            )
            return

        body = self.rfile.read(length)
        fields, files = parse_multipart_upload(
            self.headers.get("Content-Type") or "", body
        )
        if not files:
            self.send_error(HTTPStatus.BAD_REQUEST, "No files were uploaded")
            return
        if any(len(item["content"]) > MAX_UPLOAD_FILE_BYTES for item in files):
            self.send_error(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Uploaded file is too large"
            )
            return

        conversation_id = str(fields.get("conversationId") or "")
        stored: list[dict[str, Any]] = []
        try:
            with STATE_LOCK:
                state = _read_state_unlocked()
                attachments = state.setdefault("attachments", {})
                for item in files:
                    attachment = store_upload_file(
                        conversation_id=conversation_id,
                        filename=str(item.get("filename") or "upload.bin"),
                        content_type=str(
                            item.get("contentType")
                            or "application/octet-stream"
                        ),
                        content=bytes(item.get("content") or b""),
                    )
                    attachments[attachment["id"]] = attachment
                    stored.append(attachment)
                prune_attachments_unlocked(state)
                _write_state_unlocked(state)
        except OSError as error:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(error))
            return

        self.send_json(
            {
                "attachments": [
                    public_attachment_metadata(item) for item in stored
                ]
            }
        )

    def handle_chat(self) -> None:
        payload = self.read_json_payload()
        if payload is None:
            return

        message = payload.get("message")
        if not isinstance(message, str):
            self.send_error(HTTPStatus.BAD_REQUEST, "Message must be a string")
            return

        agent_id = payload.get("agentId")
        agent = agent_by_id(str(agent_id) if agent_id else None)
        conversation_id = str(payload.get("conversationId") or "")
        attachment_ids = [
            str(item)
            for item in payload.get("attachmentIds", [])
            if isinstance(item, str)
        ]
        with chat_turn_lock(conversation_id):
            with STATE_LOCK:
                state = _read_state_unlocked()
                if not conversation_id or not any(
                    item["id"] == conversation_id
                    for item in state.get("conversations", [])
                ):
                    now = time.strftime("%Y-%m-%d %H:%M:%S")
                    conversation_id = f"conversation-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
                    state.setdefault("conversations", []).insert(
                        0,
                        {
                            "id": conversation_id,
                            "title": clean_model_output(message)[:48] or "新对话",
                            "agentId": agent["id"],
                            "createdAt": now,
                            "updatedAt": now,
                            "messageCount": 0,
                        },
                    )
                    state.setdefault("messages", {})[conversation_id] = []
                attachments, missing_attachments = claim_attachments_unlocked(
                    state, attachment_ids, conversation_id
                )
                if missing_attachments:
                    self.send_error(
                        HTTPStatus.BAD_REQUEST,
                        f"Unknown attachment ids: {', '.join(missing_attachments)}",
                    )
                    return
                append_conversation_message(
                    state,
                    conversation_id,
                    role="user",
                    text=message,
                    agent=agent,
                    meta={
                        "attachments": [
                            public_attachment_metadata(item)
                            for item in attachments
                        ]
                    }
                    if attachments
                    else None,
                )
                _write_state_unlocked(state)

            result = call_codex_model(message, agent["id"], attachments)
            result["reply"] = clean_model_output(str(result.get("reply") or ""))
            result["delivery"] = response_delivery_assessment(result)

            with STATE_LOCK:
                state = _read_state_unlocked()
                append_conversation_message(
                    state,
                    conversation_id,
                    role="assistant",
                    text=str(result.get("reply") or ""),
                    agent=agent,
                    meta={
                        "source": result.get("source"),
                        "provider": result.get("provider"),
                        "model": result.get("model"),
                        "route": result.get("route"),
                        "suggestedCommand": result.get("suggestedCommand"),
                        "delivery": result.get("delivery"),
                        "error": result.get("error"),
                        "attachments": result.get("attachments") or [],
                    },
                )
                _write_state_unlocked(state)

        detail = conversation_detail(conversation_id)
        if detail:
            result.update(detail)
        self.send_json(result)

    def read_json_payload(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > MAX_JSON_BODY_BYTES:
                self.rfile.read(min(max(length, 0), MAX_JSON_BODY_BYTES + 1))
                self.send_error(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "JSON payload is too large"
                )
                return None
            return json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (ValueError, json.JSONDecodeError):
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid JSON payload")
            return None

    def send_json(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Start the local Crew Studio dashboard."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument(
        "--open", action="store_true", help="Open the dashboard in a browser."
    )
    args = parser.parse_args()
    if not local_execution_bind_allowed(args.host):
        parser.error(
            "Crew Studio local execution requires a loopback --host "
            "(127.0.0.1, localhost, or ::1)."
        )

    os.chdir(ROOT)
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    url = f"http://{args.host}:{args.port}"
    sys.stdout.write(f"Crew Studio dashboard: {url}\n")
    sys.stdout.write("Press Ctrl+C to stop.\n")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stdout.write("\nStopping dashboard.\n")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
