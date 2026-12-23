"""Demo Mock 引擎：无需 API Key，真实查询本地 SQLite 与 RAG，模拟完整 SSE 思考/工具/图表轨迹。

意图路由（按优先级匹配关键词）：
1. 统计 Top 场景 / 天气分布 → scenario_topn + 最终分析
2. 某 Trip 详情 + 运动学曲线 → takeover_detail + render_kinematics_chart
3. ODD 判定 + 创建工单 → takeover_detail + adas_spec_rag + create_sim_issue
4. 寒暄 / 能力咨询 / 未识别意图 → 不调用工具，直接回复能力说明与推荐问法
5. 纯规范问答 → adas_spec_rag
"""
import asyncio
import re
from typing import Any, AsyncIterator, Dict, List, Optional

from sqlalchemy.orm import Session

from .tools import execute_tool

# 兼容真实接入的 NHTSA 记录 ID（如 NHTSA-ADS-30270-16196-v1）与历史 TRIP 格式
TRIP_RE = re.compile(r"(NHTSA-(?:ADS|ADAS)-\d+-\d+-v\d+|TRIP-\d{8}-\d{2})", re.IGNORECASE)
GREETING_RE = re.compile(r"(你好|您好|嗨|哈喽|在吗|早上好|下午好|晚上好|\bhi\b|\bhello\b|\bhey\b)", re.IGNORECASE)
THANKS_RE = re.compile(r"(谢谢|感谢|多谢|辛苦|\bthanks?\b|\bthank you\b)", re.IGNORECASE)
BYE_RE = re.compile(r"(再见|拜拜|下次聊|\bbye\b)", re.IGNORECASE)
HELP_KEYWORDS = ["你是谁", "你叫什么", "你能做什么", "你会什么", "能干什么", "可以做什么", "怎么用", "使用说明", "帮助", "功能介绍", "介绍一下", "介绍下", "介绍你自己", "介绍自己", "自我介绍", "有什么用", "啥用", "能帮我做什么", "能做什么", "干啥的", "干什么的"]


def _extract_trip(text: str) -> Optional[str]:
    m = TRIP_RE.search(text)
    if not m:
        return None
    value = m.group(1)
    # NHTSA 记录 ID 需保留原始大小写（如 -v1），旧 TRIP 格式统一大写
    return value.upper() if value.lower().startswith("trip-") else value


def _classify_smalltalk(text: str) -> str:
    """区分寒暄 / 能力咨询 / 致谢告别 / 未识别意图。"""
    if any(k in text for k in HELP_KEYWORDS) or "help" in text.lower():
        return "help"
    if GREETING_RE.search(text):
        return "greeting"
    if THANKS_RE.search(text) or BYE_RE.search(text):
        return "thanks"
    return "fallback"


ISSUE_TYPE_KEYWORDS = [
    ("data_collection", "数据补采", ["数据补采", "补采", "采集数据", "补充数据", "数据采集"]),
    ("spec_revision", "规范修订", ["规范修订", "修订规范", "修改规范", "规范变更", "条款修订"]),
    ("model_training", "模型训练", ["模型训练", "训练模型", "训练样本", "加入训练", "标注训练"]),
    ("sim_regression", "仿真回归", ["仿真回归", "回归", "仿真"]),
]


def _extract_issue_type(text: str) -> tuple:
    """从用户输入识别工单处置类型，未命中时默认 sim_regression。"""
    for key, label, kws in ISSUE_TYPE_KEYWORDS:
        if any(k in text for k in kws):
            return key, label
    return "sim_regression", "仿真回归"


def issue_type_goal(issue_type: str, module: str) -> str:
    """按处置类型生成工单描述的处置目标句。"""
    from .tools.create_sim_issue import DEFAULT_ASSIGNEE, ISSUE_TYPE_BY_KEY, MODULE_TEAM

    meta = ISSUE_TYPE_BY_KEY.get(issue_type, ISSUE_TYPE_BY_KEY["sim_regression"])
    assignee = DEFAULT_ASSIGNEE.get(issue_type) or MODULE_TEAM.get(module, module)
    return f"请 {assignee}（{module} 模块）{meta['goal']}。"


async def _sleep(ms: int = 120) -> None:
    await asyncio.sleep(ms / 1000.0)


async def _stream_tokens(text: str, size: int = 20) -> AsyncIterator[Dict[str, Any]]:
    for i in range(0, len(text), size):
        yield {"event": "token", "data": {"delta": text[i:i + size]}}
        await _sleep(12)


class _Emitter:
    """统一收集事件、统计步数/工具数/tokens。"""

    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []
        self.step = 0
        self.tool_calls = 0
        self.completion_chars = 0
        self.last_observation: Dict[str, Any] = {}

    def emit(self, event: str, data: Dict[str, Any]) -> Dict[str, Any]:
        self.events.append({"event": event, "data": data})
        return {"event": event, "data": data}


async def _call_tool(em: _Emitter, db: Session, name: str, arguments: Dict[str, Any], summary: str) -> Dict[str, Any]:
    """模拟一次完整 tool_call → 执行 → tool_result（+ 领域事件）。"""
    call_id = f"call_mock_{em.step}_{em.tool_calls + 1}"
    yield em.emit("tool_call", {
        "step": em.step, "call_id": call_id, "tool": name, "arguments": arguments, "summary": summary,
    })
    await _sleep(180)
    observation, latency_ms = execute_tool(db, name, arguments)
    em.last_observation = observation if isinstance(observation, dict) else {}
    em.tool_calls += 1
    ok = not (isinstance(observation, dict) and "error" in observation)
    yield em.emit("tool_result", {
        "step": em.step, "call_id": call_id, "tool": name, "ok": ok,
        "latency_ms": latency_ms, "observation": observation,
        "error": observation.get("error") if not ok else None,
    })
    if name == "adas_spec_rag" and ok:
        yield em.emit("rag_hit", {
            "step": em.step, "call_id": call_id,
            "query": observation.get("query", ""), "hits": observation.get("hits", []),
        })
    elif name == "render_kinematics_chart" and ok:
        yield em.emit("chart", {
            "step": em.step, "call_id": call_id,
            "trip_id": observation.get("trip_id"), "title": observation.get("title"),
            "scenario_tag": observation.get("scenario_tag"), "takeover_level": observation.get("takeover_level"),
            "event_time_s": observation.get("event_time_s", 0.0),
            "annotations": observation.get("annotations", []),
            "summary": observation.get("summary", {}), "series": observation.get("series", {}),
        })
    elif name == "create_sim_issue" and ok:
        yield em.emit("sim_issue_created", {"issue": observation})


async def run_mock_engine(db: Session, history: List[Dict[str, str]], user_message: str) -> AsyncIterator[Dict[str, Any]]:
    """根据用户问题路由到预设演示剧本，所有数据真实查库。"""
    text = user_message.strip()
    trip_id = _extract_trip(text)
    wants_chart = any(k in text for k in ["曲线", "图表", "画", "趋势", "10 秒", "10秒", "运动学", "车速"])
    wants_odd = any(k in text for k in ["ODD", "odd", "设计运行域", "规范", "是否超出", "超出"])
    wants_issue = any(k in text for k in ["工单", "创建", "仿真回归", "指派", "create_sim_issue", "sim_issue", "数据补采", "补采", "规范修订", "模型训练", "训练样本"])
    wants_top = any(k in text for k in ["Top", "top", "TOP", "统计", "接管率最高", "排名", "主要集中在"])
    wants_rag_only = any(k in text for k in ["规范", "标准", "定级", "条款"]) and not trip_id
    has_task_intent = bool(trip_id) or wants_chart or wants_odd or wants_issue or wants_top or wants_rag_only
    wants_data = any(k in text for k in ["接管", "TTC", "ttc", "工况", "corner", "Corner", "案例"])

    em = _Emitter()

    # ---------- 剧本 0：寒暄 / 能力咨询 / 未识别意图 ----------
    if not has_task_intent and not wants_data:
        kind = _classify_smalltalk(text)
        thought_map = {
            "greeting": "用户在进行问候，无需调用任何工具，直接介绍我的能力与推荐问法。",
            "help": "用户在询问我的身份与能力，无需调用任何工具，直接说明支持的分析剧本与工具链。",
            "thanks": "用户在表达感谢/告别，无需调用工具，礼貌回应并提示可继续提问。",
            "fallback": f"用户输入「{text}」未匹配到路测接管分析关键词，无法路由到具体工具，直接说明能力边界与推荐问法。",
        }
        em.step = 1
        yield em.emit("thought", {"step": 1, "content": thought_map[kind]})
        await _sleep(180)
        md = _build_smalltalk_markdown(kind, text)
        em.step += 1
        async for ev in _stream_tokens(md):
            yield ev
        yield em.emit("done", _done_payload(em, md))
        return

    # ---------- 剧本 3：ODD 判定 + 创建工单 ----------
    if trip_id and (wants_odd or wants_issue):
        target_trip = trip_id
        em.step = 1
        yield em.emit("thought", {"step": 1, "content": f"用户要求对照 ODD 规范判断 {target_trip} 是否超出设计运行域，并视情况创建仿真回归工单。首先查询该 Trip 的接管详情与 CAN 摘要。"})
        await _sleep(200)
        async for ev in _call_tool(em, db, "roadtest_telemetry_sql", {"query_type": "takeover_detail", "trip_id": target_trip}, f"查询 {target_trip} 接管详情"):
            yield ev
        detail = em.last_observation.get("rows", [])
        row = detail[0] if detail else {}
        can = row.get("can_summary", {}) or {}
        is_nhtsa = can.get("source") == "NHTSA SGO"

        em.step = 2
        query = f"{row.get('weather', '')} {row.get('lighting', '')} {row.get('trigger_reason', '')} 可见距离 自车车速 是否超出 ODD 设计运行域"
        thought2 = (
            "接管详情已获取。需要检索规范知识库中关于天气、光照与弱势交通参与者（VRU）的 ODD 边界条款，并结合 NHTSA 上报的 Within ODD? 字段与事故严重度做综合判定。"
            if is_nhtsa
            else "接管详情已获取。需要检索规范知识库中关于天气、光照与弱势交通参与者（VRU）的 ODD 边界条款，据此判定是否超出设计运行域。"
        )
        yield em.emit("thought", {"step": 2, "content": thought2})
        await _sleep(200)
        async for ev in _call_tool(em, db, "adas_spec_rag", {"query": query, "top_k": 3}, "检索 ODD 相关条款"):
            yield ev
        rag_hits = em.last_observation.get("hits", [])

        # 基于真实数据做 ODD 判定：NHTSA 记录采用其原始上报字段，CAN 记录采用规范阈值
        ood_reasons: List[str] = []
        if is_nhtsa:
            within_odd = str(can.get("within_odd") or "").strip()
            if within_odd.lower().startswith("no") or "exiting" in within_odd.lower():
                ood_reasons.append(f"NHTSA 原始上报字段 Within ODD? = 「{within_odd}」，即事故发生在设计运行域之外")
        else:
            speed = float(row.get("ego_speed_kmh", 0) or 0)
            ped_dist = float(can.get("ped_visible_dist_m", 999) or 999)
            rain = float(can.get("rain_mm_h", 0) or 0)
            lux = float(can.get("ambient_lux", 999) or 999)
            visibility = float(can.get("visibility_m", 9999) or 9999)
            road_mu = float(can.get("road_mu", 1.0) or 1.0)
            if rain > 8.0:
                ood_reasons.append(f"雨量 {rain} mm/h > 8 mm/h，依据《城市NOA功能ODD规范》2.3 条判定为暴雨，应退出 City NOA")
            if visibility < 100:
                ood_reasons.append(f"能见度 {visibility} m < 100 m，依据 2.2 条超出 ODD")
            if lux < 10:
                ood_reasons.append(f"夜间照度 {lux} lux < 10 lux，依据 2.1 条无路灯夜间不在 ODD 范围内")
            if ped_dist < 20 and speed > 50:
                ood_reasons.append("行人可见距离 < 20 m 且自车车速 > 50 km/h，依据 4.2 条判定为 ODD 外")
            if road_mu < 0.5:
                ood_reasons.append(f"路面附着系数 μ={road_mu} < 0.5，依据 2.4 条超出 ODD")
        is_ood_out = len(ood_reasons) > 0

        # 计算工单优先级（结合接管等级）
        level = row.get("takeover_level", "P1")
        priority = level if level in ("P0", "P1", "P2", "P3") else "P1"
        module = "Planning"
        tags = [t.strip() for t in str(row.get("scenario_tag", "")).replace("+", ",").split(",") if t.strip()] or ["Corner Case"]
        scenario = str(row.get("trigger_reason") or "Corner Case")

        em.step = 3
        issue_type, _type_label = _extract_issue_type(text)
        if wants_issue and (not is_ood_out or issue_type != "sim_regression"):
            if is_nhtsa:
                thought3 = (
                    f"综合判定：{target_trip} 的 NHTSA 原始字段 Within ODD? = 「{can.get('within_odd', '-')}」，未判定为 ODD 外工况；"
                    f"但伤亡为「{can.get('injury', '-')}」，接管等级 {priority}，需为 {module} 模块创建「{_type_label}」类工单。"
                )
                issue_title = f"[{priority}] {scenario} {_type_label} · {row.get('city', '')} · {target_trip}"
                issue_desc = (
                    f"{target_trip}（{row.get('occurred_at', '')}，{row.get('city', '')}，"
                    f"{row.get('weather', '')}/{row.get('lighting', '')}，{row.get('road_type', '')}）"
                    f"与 {can.get('crash_with', '未知障碍物')} 发生碰撞，伤亡：{can.get('injury', '-')}，"
                    f"碰撞前运动状态：{can.get('sv_pre_crash_movement', '-')}，原始车速 {can.get('speed_mph', '-')} mph，"
                    f"Within ODD?={can.get('within_odd', '-')}。{issue_type_goal(issue_type, module)}"
                )
            else:
                thought3 = (
                    f"综合判定：{target_trip} 未触发 ODD 硬性退出条款，但接管等级 {priority}、"
                    f"min TTC={row.get('min_ttc_s')}s，需为 {module} 模块创建「{_type_label}」类工单。"
                )
                issue_title = f"[{priority}] {scenario} {_type_label} · {target_trip}"
                issue_desc = (
                    f"{target_trip} 触发原因「{scenario}」，min TTC={row.get('min_ttc_s')}s。"
                    f"{issue_type_goal(issue_type, module)}"
                )
            yield em.emit("thought", {"step": 3, "content": thought3})
            await _sleep(220)
            issue_args = {
                "trip_id": target_trip,
                "issue_type": issue_type,
                "scenario_tags": tags,
                "module": module,
                "priority": priority,
                "title": issue_title,
                "description": issue_desc,
            }
            async for ev in _call_tool(em, db, "create_sim_issue", issue_args, f"创建{_type_label}工单（{module} / {priority}）"):
                yield ev
            issue = em.last_observation
        else:
            issue = None

        # 组装最终回答
        md = _build_odd_markdown(row, rag_hits, ood_reasons, is_ood_out, issue)
        em.step += 1
        async for ev in _stream_tokens(md):
            yield ev
        yield em.emit("done", _done_payload(em, md))
        return

    # ---------- 剧本 3b：仅要求创建工单（未指定 Trip）→ 自动选取风险最高的真实记录 ----------
    if wants_issue and not trip_id:
        issue_type, type_label = _extract_issue_type(text)
        em.step = 1
        yield em.emit("thought", {"step": 1, "content": f"用户要求创建「{type_label}」类工单但未指定 Trip ID。不向用户索要参数：调用 create_sim_issue 时省略 trip_id，由工具按风险等级（P0 优先）+ 最近时间自动选取真实接管记录，并自动推导模块、优先级、场景标签与指派对象。" + ("仿真回归类会自动下发仿真回放。" if issue_type == "sim_regression" else "非仿真回归类只建单，不触发仿真。")})
        await _sleep(200)
        async for ev in _call_tool(em, db, "create_sim_issue", {"issue_type": issue_type}, f"自动选取高风险接管记录并创建{type_label}工单"):
            yield ev
        issue = em.last_observation if isinstance(em.last_observation, dict) else {}
        if "error" in issue:
            md = f"创建工单失败：{issue['error']}"
        else:
            checks = (issue.get("sim_result") or {}).get("checks", [])
            lines = [
                f"## {type_label}工单已创建（#{issue.get('id')}）\n",
                f"- 处置类型：**{issue.get('issue_type_label', type_label)}**",
                f"- 关联 Trip：`{issue.get('trip_id')}`（未指定 Trip ID，已自动选取库内风险等级最高、最近的一条真实记录）",
                f"- 工单标题：{issue.get('title')}",
                f"- 指派对象：**{issue.get('assignee', '-')}**；指派模块：**{issue.get('module')}**；优先级：**{issue.get('priority')}**；工单状态：{issue.get('status')}",
                f"- 场景标签：{' / '.join(issue.get('scenario_tags') or []) or '-'}",
                f"- 描述：{issue.get('description') or '-'}",
            ]
            if issue.get("issue_type") == "sim_regression":
                lines.append(f"- 仿真执行：{issue.get('sim_provider') or 'local'}（任务 {issue.get('sim_task_id') or '-'}），状态 **{issue.get('sim_status') or 'idle'}**")
                if checks:
                    lines.append(f"- 回放结论：风险分 **{(issue.get('sim_result') or {}).get('risk_score')}/100**，校验 {sum(1 for c in checks if c.get('status') == 'pass')} 通过 / {sum(1 for c in checks if c.get('status') != 'pass')} 未通过")
                    for c in checks:
                        lines.append(f"  - {'✅' if c.get('status') == 'pass' else '❌'} {c.get('name')}：{c.get('detail')}")
            else:
                lines.append("- 仿真执行：非仿真回归类工单不触发仿真回放，由对应团队按工单描述推进处置")
            lines.append("\n工单已同步至右侧「仿真工单」面板，可查看详情并继续跟踪状态流转。")
            md = "\n".join(lines)
        em.step += 1
        async for ev in _stream_tokens(md):
            yield ev
        yield em.emit("done", _done_payload(em, md))
        return

    # ---------- 剧本 2：Trip 详情 + 运动学曲线 ----------
    if trip_id:
        target_trip = trip_id
        em.step = 1
        yield em.emit("thought", {"step": 1, "content": f"用户要查询 {target_trip} 的接管详情并绘制接管前后 10 秒车速与 TTC 曲线。先查询接管日志表。"})
        await _sleep(200)
        async for ev in _call_tool(em, db, "roadtest_telemetry_sql", {"query_type": "takeover_detail", "trip_id": target_trip}, f"查询 {target_trip} 接管详情"):
            yield ev
        rows = em.last_observation.get("rows", [])
        row = rows[0] if rows else {}

        em.step = 2
        yield em.emit("thought", {"step": 2, "content": "接管详情已获取，接下来提取该 Trip 接管前后 10 秒的 CAN 运动学数据（车速、相对距离、TTC）并渲染双轴折线图。"})
        await _sleep(200)
        async for ev in _call_tool(em, db, "render_kinematics_chart", {"trip_id": target_trip}, f"绘制 {target_trip} 运动学曲线"):
            yield ev
        has_chart = "error" not in em.last_observation

        md = _build_trip_detail_markdown(row, has_chart)
        em.step += 1
        async for ev in _stream_tokens(md):
            yield ev
        yield em.emit("done", _done_payload(em, md))
        return

    # ---------- 剧本 1：Top 场景统计 ----------
    if wants_top or not wants_rag_only:
        em.step = 1
        yield em.emit("thought", {"step": 1, "content": "用户要统计近期接管率最高的 Top 3 场景并分析主要集中的天气类型。先对路测接管日志表做聚合查询。"})
        await _sleep(200)
        async for ev in _call_tool(em, db, "roadtest_telemetry_sql", {"query_type": "scenario_topn", "limit": 3}, "聚合 Top3 接管场景"):
            yield ev
        top_obs = em.last_observation

        em.step = 2
        yield em.emit("thought", {"step": 2, "content": "Top3 场景已得到。再查询各接管等级的 TTC 统计与等级分布，用于评估风险结构。"})
        await _sleep(200)
        async for ev in _call_tool(em, db, "roadtest_telemetry_sql", {"query_type": "ttc_stats"}, "统计各等级 TTC 指标"):
            yield ev
        ttc_obs = em.last_observation

        md = _build_top_markdown(top_obs, ttc_obs)
        em.step += 1
        async for ev in _stream_tokens(md):
            yield ev
        yield em.emit("done", _done_payload(em, md))
        return

    # ---------- 剧本 4：纯规范问答 ----------
    em.step = 1
    yield em.emit("thought", {"step": 1, "content": "用户询问智驾规范相关问题，直接检索规范文档库。"})
    await _sleep(180)
    async for ev in _call_tool(em, db, "adas_spec_rag", {"query": text, "top_k": 3}, "检索智驾规范文档"):
        yield ev
    hits = em.last_observation.get("hits", [])
    md = _build_rag_markdown(text, hits)
    em.step += 1
    async for ev in _stream_tokens(md):
        yield ev
    yield em.emit("done", _done_payload(em, md))


def _done_payload(em: _Emitter, final_md: str) -> Dict[str, Any]:
    prompt_tokens = 420 + em.tool_calls * 260
    completion_tokens = max(80, len(final_md) // 2)
    return {
        "steps": em.step,
        "tool_calls": em.tool_calls,
        "tokens": {
            "prompt": prompt_tokens,
            "completion": completion_tokens,
            "total": prompt_tokens + completion_tokens,
        },
        "finish_reason": "stop",
    }


def _build_top_markdown(top_obs: Dict[str, Any], ttc_obs: Dict[str, Any]) -> str:
    rows = top_obs.get("rows", [])
    total = top_obs.get("total_takeovers", 0)
    lines = ["## 接管率 Top 3 场景统计\n"]
    lines.append(f"基于路测接管日志共 **{total}** 条记录，按触发原因聚合结果如下：\n")
    lines.append("| 排名 | 触发原因 | 接管次数 | 占比 | 平均最小 TTC (s) | 恶劣天气次数 | 夜间次数 | P0/P1 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        cnt = r.get("takeover_count", 0)
        pct = f"{cnt / total * 100:.1f}%" if total else "-"
        lines.append(
            f"| {i} | {r.get('trigger_reason', '')} | {cnt} | {pct} | {r.get('avg_min_ttc_s', '')} | "
            f"{r.get('bad_weather_count', 0)} | {r.get('night_count', 0)} | {r.get('p0_count', 0)}/{r.get('p1_count', 0)} |"
        )
    lines.append("")
    if rows:
        top = rows[0]
        weathers = str(top.get("weathers", "")).replace(",", "、")
        lines.append("### 天气分布分析\n")
        lines.append(f"- **Top 1 场景「{top.get('trigger_reason')}」** 共发生 {top.get('takeover_count')} 次接管，涉及天气：{weathers}；其中恶劣天气（雨/暴雨/雪/雾）{top.get('bad_weather_count', 0)} 次、夜间 {top.get('night_count', 0)} 次。")
        bad_total = sum(r.get("bad_weather_count", 0) for r in rows)
        night_total = sum(r.get("night_count", 0) for r in rows)
        top_cnt = sum(r.get("takeover_count", 0) for r in rows) or 0
        bad_ratio = f"{bad_total / top_cnt * 100:.1f}%" if top_cnt else "-"
        night_ratio = f"{night_total / top_cnt * 100:.1f}%" if top_cnt else "-"
        lines.append(f"- Top 3 场景合计 {top_cnt} 次，其中恶劣天气（雨/暴雨/雪/雾）占 **{bad_total}** 次（{bad_ratio}）、夜间占 **{night_total}** 次（{night_ratio}），以当前样本看风险并非由恶劣天气或夜间主导，主要与高发碰撞对象相关。")
    lines.append("")
    lines.append("### 接管等级 TTC 结构\n")
    lines.append("| 接管等级 | 数量 | 平均 TTC (s) | 最小 TTC (s) | 最大 TTC (s) | TTC<1.0s 次数 |")
    lines.append("|---|---|---|---|---|---|")
    for r in ttc_obs.get("rows", []):
        lines.append(
            f"| {r.get('takeover_level')} | {r.get('count')} | {r.get('avg_ttc_s')} | {r.get('min_ttc_s')} | "
            f"{r.get('max_ttc_s')} | {r.get('critical_ttc_count', 0)} |"
        )
    lines.append("")
    lines.append("### 结论与建议\n")
    if rows:
        top = rows[0]
        top_reason = str(top.get("trigger_reason", "")).strip()
        lines.append(f"1. **优先治理高发场景「{top_reason}」**：该场景共 {top.get('takeover_count')} 次、占全部样本 {top.get('takeover_count', 0) / total * 100:.1f}%，建议针对该场景建立专项仿真回归集。")
        lines.append(f"2. 第二、第三名分别为「{rows[1].get('trigger_reason', '-') if len(rows) > 1 else '-'}」与「{rows[2].get('trigger_reason', '-') if len(rows) > 2 else '-'}」，建议按模块（Perception / Planning）拆分责任并创建对应仿真回归工单。")
    # 备注数据来源缺口：全表 TTC 均为 0 时不臆造低 TTC 结论
    ttc_rows = ttc_obs.get("rows", [])
    max_ttc = max((float(r.get("max_ttc_s") or 0) for r in ttc_rows), default=0)
    if max_ttc <= 0:
        lines.append("3. 说明：当前数据源（NHTSA SGO 公开事故上报）不提供 CAN 时序与 TTC，TTC 字段按 0 占位，故「TTC 结构」仅反映等级分布，不能据此推断低 TTC 风险，需接入路测平台 CAN 数据后补充分析。")
    else:
        lines.append("3. 夜间 / 恶劣天气下的低 TTC 事件应单独建立专项回归集，纳入数据闭环持续跟踪。")
    return "\n".join(lines)


def _build_trip_detail_markdown(row: Dict[str, Any], has_chart: bool = True) -> str:
    if not row:
        return "未查询到该 Trip 的接管记录，请确认 Trip ID 是否正确（示例：NHTSA-ADS-30270-16196-v1）。"
    can = row.get("can_summary", {}) or {}
    is_nhtsa = can.get("source") == "NHTSA SGO"
    lines = [f"## {row.get('trip_id')} 事件详情\n"]
    lines.append("| 字段 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 时间 | {row.get('occurred_at', '')} |")
    lines.append(f"| 城市 / 道路 | {row.get('city', '')} · {row.get('road_type', '')} |")
    lines.append(f"| 天气 / 光照 | {row.get('weather', '')} · {row.get('lighting', '')} |")
    lines.append(f"| 等级 | **{row.get('takeover_level', '')}** |")
    lines.append(f"| 触发原因 | {row.get('trigger_reason', '')} |")
    lines.append(f"| 场景标签 | {row.get('scenario_tag', '')} |")
    lines.append(f"| 自车车速 | {row.get('ego_speed_kmh', '')} km/h |")
    lines.append(f"| 最小 TTC | **{row.get('min_ttc_s', '')} s** |")
    lines.append(f"| 持续时间 | {row.get('duration_s', '')} s |")
    lines.append("")
    lines.append(f"**事件描述**：{row.get('description', '')}\n")
    if is_nhtsa:
        lines.append("### NHTSA 原始记录字段\n")
        lines.append(f"- 来源：{can.get('source')} · Report ID {can.get('report_id')} v{can.get('report_version')} · 提交方 {can.get('reporting_entity', '-')}")
        lines.append(f"- 车辆：{can.get('make', '-')} {can.get('model', '-')}；碰撞对象：{can.get('crash_with', '-')}；伤亡：{can.get('injury', '-')}")
        lines.append(f"- 是否在 ODD 内：{can.get('within_odd', '-')}；碰撞前运动：{can.get('sv_pre_crash_movement', '-')}；原始车速：{can.get('speed_mph', '-')} mph")
        if can.get("roadway_flags"):
            lines.append(f"- 道路条件标记：{', '.join(can.get('roadway_flags').keys())}")
        lines.append("- 该公开数据源不提供 CAN 时序、TTC 与持续时间，相关字段按 0 占位，未做编造。\n")
    elif can:
        lines.append("### CAN 信号摘要\n")
        lines.append(f"- 雨量：{can.get('rain_mm_h', '-')} mm/h；能见度：{can.get('visibility_m', '-')} m；环境照度：{can.get('ambient_lux', '-')} lux")
        lines.append(f"- 路面附着系数 μ：{can.get('road_mu', '-')}；雨刮档位：{can.get('wiper_level', '-')}")
        if can.get("ped_visible_dist_m") is not None:
            lines.append(f"- 行人可见距离：{can.get('ped_visible_dist_m')} m；最大制动压力：{can.get('brake_pressure_max_bar', '-')} bar")
        lines.append("")
    if has_chart:
        lines.append("### 接管前后 10 秒运动学曲线\n")
        lines.append("已在上方图表中展示：横轴为相对接管时刻的时间（-10s ~ +10s），左轴为自车车速（km/h），右轴为目标物相对距离（m）与 TTC（s），t=0 处为人工接管时刻。")
        lines.append("")
        lines.append("**曲线解读**：接管前自车持续接近目标物、TTC 单调下降至最低点；t=0 接管后驾驶员施加制动，车速快速下降、TTC 回升，目标物随横穿驶离距离增大。")
    else:
        lines.append("### 运动学曲线\n")
        lines.append("该记录暂无 CAN 时序数据，无法绘制车速 / TTC 曲线。")
    return "\n".join(lines)


def _build_odd_markdown(
    row: Dict[str, Any],
    rag_hits: List[Dict[str, Any]],
    ood_reasons: List[str],
    is_ood_out: bool,
    issue: Optional[Dict[str, Any]],
) -> str:
    if not row:
        return "未查询到该 Trip 的接管记录，请确认 Trip ID 是否正确。"
    can = row.get("can_summary", {}) or {}
    is_nhtsa = can.get("source") == "NHTSA SGO"
    lines = [f"## {row.get('trip_id')} ODD 合规性判定\n"]
    lines.append("### 1. 接管事件画像\n")
    lines.append(f"- 时间：{row.get('occurred_at', '')}；城市：{row.get('city', '')}；道路：{row.get('road_type', '')}")
    if is_nhtsa:
        lines.append(f"- 环境：{row.get('weather', '')} / {row.get('lighting', '')}；车辆：{can.get('make', '-')} {can.get('model', '-')}；碰撞对象：{can.get('crash_with', '-')}；伤亡：{can.get('injury', '-')}")
        lines.append(f"- 风险：接管等级 **{row.get('takeover_level', '')}**，触发原因「{row.get('trigger_reason', '')}」，碰撞前运动状态「{can.get('sv_pre_crash_movement', '-')}」，原始车速 {can.get('speed_mph', '-')} mph（{row.get('ego_speed_kmh', '')} km/h）")
    else:
        lines.append(f"- 环境：{row.get('weather', '')} / {row.get('lighting', '')}；雨量 {can.get('rain_mm_h', '-')} mm/h；能见度 {can.get('visibility_m', '-')} m；照度 {can.get('ambient_lux', '-')} lux")
        lines.append(f"- 风险：接管等级 **{row.get('takeover_level', '')}**，触发原因「{row.get('trigger_reason', '')}」，min TTC **{row.get('min_ttc_s', '')} s**，接管时车速 {row.get('ego_speed_kmh', '')} km/h")
    lines.append("")
    lines.append("### 2. 规范依据（RAG 命中条款）\n")
    if not rag_hits:
        lines.append("> 规范文档库暂无文档，未检索到可引用的条款。可通过「知识库」上传 ODD 规范 / 接管定级标准后重新提问。\n")
    for h in rag_hits:
        clause = h.get("clause", "")
        content = str(h.get("content", "")).strip().replace("\n", " ")
        lines.append(f"> **《{h.get('title', '')}》{clause} 条**（相关度 {h.get('score', '')}）\n> {content}\n")
    lines.append("### 3. ODD 判定结论\n")
    if is_ood_out and ood_reasons:
        lines.append("**结论：超出 ODD 设计运行域。** 依据如下：\n")
        for reason in ood_reasons:
            lines.append(f"- {reason}")
        lines.append(f"\n建议按接管等级 {row.get('takeover_level', '')} 创建仿真回归工单，对该场景做专项回放验证。")
    elif is_nhtsa:
        lines.append("**结论：未超出 ODD 设计运行域。** 判定依据如下：\n")
        lines.append(f"- NHTSA 原始上报字段 Within ODD? = 「{can.get('within_odd', '-')}」，即事故发生在上报方声明的 ODD 范围内。")
        lines.append(f"- 环境：{row.get('weather', '')} / {row.get('lighting', '')}，道路：{row.get('road_type', '')}（{can.get('city', '-')}, {can.get('state', '-')}）。")
        lines.append(f"- 事故后果：伤亡「{can.get('injury', '-')}」，碰撞对象「{can.get('crash_with', '-')}」，接管等级 **{row.get('takeover_level', '')}**。")
        lines.append("- 由于 NHTSA 公开数据不含 CAN 时序 / TTC / 雨量 / 照度等字段，无法用规范阈值做二次判定，此处仅依据上报字段与伤亡程度上报结论，未编造未提供的指标。")
        lines.append("")
    else:
        lines.append("**结论：未触发 ODD 硬性退出条款（处于 ODD 边界内，但属于高风险功能失效）。** 判定依据如下：\n")
        lines.append(f"- 天气与降雨：{row.get('weather', '')}，雨量 {can.get('rain_mm_h', '-')} mm/h（≤ 8 mm/h 暴雨阈值），能见度 {can.get('visibility_m', '-')} m（≥ 100 m），未触发 2.2/2.3 条退出条件。")
        lines.append(f"- 光照：{row.get('lighting', '')}，环境照度 {can.get('ambient_lux', '-')} lux（≥ 10 lux），不构成 2.1 条无路灯夜间 ODD 外工况。")
        lines.append(f"- 路面附着：μ = {can.get('road_mu', '-')}（≥ 0.5），满足 2.4 条要求。")
        lines.append(f"- VRU 交互：行人可见距离 {can.get('ped_visible_dist_m', '-')} m、车速 {row.get('ego_speed_kmh', '')} km/h，依据 4.2/4.5 条系统应执行减速让行并在 TTC < 1.2 s 时触发紧急接管；本次 min TTC 为 {row.get('min_ttc_s', '')} s，说明 **Planning 模块响应偏晚**，而非 ODD 外工况。")
        lines.append(f"- 接管定级：接管等级 **{row.get('takeover_level', '')}**，需创建仿真回归工单。")
        lines.append("")
    if issue:
        lines.append(f"### 4. 已创建{issue.get('issue_type_label', '仿真回归')}工单\n")
        lines.append(f"- 工单号：**SIM-{issue.get('id')}**")
        lines.append(f"- 处置类型：**{issue.get('issue_type_label', '仿真回归')}**；指派对象：**{issue.get('assignee', '-')}**")
        lines.append(f"- 关联 Trip：{issue.get('trip_id')}")
        lines.append(f"- 场景标签：{' + '.join(issue.get('scenario_tags', []))}")
        lines.append(f"- 指派模块：**{issue.get('module')}**；优先级：**{issue.get('priority')}**；工单状态：{issue.get('status')}")
        lines.append(f"- 标题：{issue.get('title')}")
        sim_status = issue.get("sim_status", "idle")
        sim_result = issue.get("sim_result") or {}
        if sim_status != "idle":
            verdict_map = {"passed": "通过", "failed": "未通过", "error": "异常", "running": "仿真中", "queued": "已入队"}
            lines.append(f"- 仿真执行：{issue.get('sim_provider', 'local')}（任务 {issue.get('sim_task_id', '-')}），状态 **{verdict_map.get(sim_status, sim_status)}**")
            if sim_result.get("risk_score") is not None:
                checks = sim_result.get("checks", [])
                lines.append(f"- 回放结论：风险分 **{sim_result.get('risk_score')}/100**，校验 {sum(1 for c in checks if c.get('status') == 'pass')} 通过 / {sum(1 for c in checks if c.get('status') != 'pass')} 未通过")
                for c in checks:
                    mark = "✅" if c.get("status") == "pass" else "❌"
                    lines.append(f"  - {mark} {c.get('name')}：{c.get('detail')}")
            if sim_result.get("disclaimer"):
                lines.append(f"- 说明：{sim_result.get('disclaimer')}")
        lines.append("\n工单已同步至右侧「仿真工单」面板，可查看回放校验结果并继续跟踪状态流转（open → in_progress → resolved → closed）。")
    return "\n".join(lines)


def _build_smalltalk_markdown(kind: str, user_text: str) -> str:
    if kind == "greeting":
        lines = ["## 你好，我是 AD Data-Loop Copilot\n"]
        lines.append("我是面向智能驾驶路测数据闭环的 Corner Case 挖掘与仿真回归助手，可以帮你完成「接管日志查询 → 规范判定 → 创建仿真工单」的完整闭环。\n")
    elif kind == "help":
        lines = ["## 我的能力说明\n"]
        lines.append("我是 **AD Data-Loop Copilot**，连接本地路测接管日志（SQLite）、智驾规范文档库（RAG）与仿真工单系统，当前运行在 **Demo Mock 引擎**（无需 API Key，所有数据均为真实查库结果）。\n")
    elif kind == "thanks":
        lines = ["## 不客气\n"]
        lines.append("很高兴能帮到你。如需继续分析，可以直接输入下面的任意问题，或从左侧新建会话。\n")
    else:
        lines = ["## 暂未识别到明确的分析意图\n"]
        lines.append(f"你输入的是「{user_text}」，我没有匹配到对应的分析剧本。我擅长路测接管数据闭环分析，可以试试下面这些问法：\n")
    lines.append("### 我可以帮你做什么\n")
    lines.append("| 能力 | 示例问法 | 调用的工具 |")
    lines.append("|---|---|---|")
    lines.append("| Top 接管场景统计 | 统计近期接管率最高的 Top 3 场景，并分析主要集中在哪类天气下？ | `roadtest_telemetry_sql` |")
    lines.append("| 单次接管详情 + 运动学曲线 | 查出 P0 级接管案例 NHTSA-ADS-30270-16196-v1 的详情，并画出接管前后 10 秒的车速与 TTC 变化曲线。 | `roadtest_telemetry_sql` + `render_kinematics_chart` |")
    lines.append("| ODD 合规判定 + 创建工单 | 对照 ODD 规范判断 NHTSA-ADS-30270-16196-v1 是否超出设计运行域，若未超出，请为规划模块创建一条仿真回归工单。 | `adas_spec_rag` + `create_sim_issue` |")
    lines.append("| 规范条款问答 | 接管定级标准里 P0/P1 是如何划分的？ | `adas_spec_rag` |")
    lines.append("")
    lines.append("### 使用提示\n")
    lines.append("- 提到具体案例时请带上 Trip ID（示例：`NHTSA-ADS-30270-16196-v1`），我会直接查询该次事件的详情。")
    lines.append("- 当前为 **Demo Mock 模式**：意图按预设剧本路由；如需自由对话与任意问题分析，请在右上角「设置」中填入 API Key 切换到真实模型模式。")
    return "\n".join(lines)


def _build_rag_markdown(query: str, hits: List[Dict[str, Any]]) -> str:
    lines = [f"## 规范检索结果：{query}\n"]
    if not hits:
        lines.append("未在规范文档库中检索到高相关条款，建议调整关键词后重试。")
        return "\n".join(lines)
    for h in hits:
        lines.append(f"### 《{h.get('title', '')}》{h.get('clause', '')} 条（相关度 {h.get('score', '')}）\n")
        lines.append(f"{str(h.get('content', '')).strip()}\n")
    return "\n".join(lines)
