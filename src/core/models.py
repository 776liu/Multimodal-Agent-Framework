from dataclasses import dataclass, field
from typing import List,Dict, Optional, Any
from typing import List

@dataclass
class ModelInfo:
    """模型注册信息，对应 Router 的输出"""
    registered_name: str
    model_name: str
    endpoint: str
    api_key: str
    capability: str        

@dataclass
class Subtask:
    """单个子任务，对应 TaskRouter 输出里的 subtasks 数组元素"""
    step: int
    capability: str
    prompt: str
    image_url: str = ""
    reference_step: Optional[int] = None

@dataclass
class ExecutionPlan:
    """执行计划，对应 TaskRouter 输出"""
    intent: str
    task_id: str
    subtasks: List[Subtask] = field(default_factory=list)

@dataclass
class TaskResult:
    """子任务的执行结果"""
    type: str
    url: Optional[str] = None
    content: Optional[str] = None

@dataclass
class LLMResponse:
    """大模型的输出

    fatal / detail 用于区分"这次调用偶然失败"与"平台侧不可恢复"：
    换模型重试对后者毫无意义（同一把 Key、同一个平台），必须快速终态。
    """
    status: str
    data: Optional[TaskResult] = None
    error_code: Optional[int] = None
    model_name: str = ""
    fatal: bool = False     # True = 平台级不可恢复（模型下线/余额不足/鉴权失败）
    detail: str = ""        # 平台原始错误说明（含业务错误码），供日志与前端提示

@dataclass
class CallChainEntry:
    """调用链日志的单条记录

    agent / elapsed_ms 是多 Agent 可观测性字段（工单 T-01）：
    单 Agent 多模型调度器只会产生前五个字段，无法证明"多 Agent"的存在。
    两个字段均有默认值，保证老日志反序列化向后兼容。
    """
    model_name: str
    capability: str
    status: str
    error_code: Optional[int] = None
    attempted_at: str = ""
    agent: str = ""            # 发起该调用的 Agent 角色名，如 writer_agent
    elapsed_ms: int = 0        # 本次模型调用耗时（毫秒）
    step: int = 0              # 所属步骤号（0 = 任务级，如 orchestrator 的规划）
    detail: str = ""           # 失败原因原文（含平台业务错误码），便于定位"403 到底是哪种 403"

@dataclass
class BuilderInput:
    """构建器输入"""
    task_id: str
    session_id: str
    final_status: str
    results: List[TaskResult] = field(default_factory=list)
    call_chain: List[CallChainEntry] = field(default_factory=list)

@dataclass
class BuilderOutput:
    frontend_response: Dict[str, Any]
    log_record: Dict[str, Any]

@dataclass
class Messages:
    """对话中的单条消息"""
    role: str
    content: str

@dataclass
class Conversatoin:
    """一次完整的多轮对话"""
    session_id: str
    messages: List[Messages] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

@dataclass
class AuditReport:
    """人工审计"""
    task_id: str
    audit_type: str
    quality_score: float
    issues: List[str]
    human_feedback: Optional[dict]
    created_at: str
