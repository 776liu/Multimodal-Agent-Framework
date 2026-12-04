"""多 Agent 基类（升级计划 阶段一 / 4.1）

职责边界：
- Orchestrator 只做派发与聚合，不含业务逻辑；
- 每个专业 Agent（Writer/Image/Video/Reviewer）继承 BaseAgent，
  只需实现 `_run()` 处理具体业务；
- 基类统一负责：模型路由、重试降级、结果包装、调用链记录。

新增能力对比现状：
现状 Agent 里手写的「while not success / failed_models / call_chain.append」循环，
在本基类中收敛为一次 execute() 调用，专业 Agent 不必重复这套样板。
"""
from abc import ABC, abstractmethod
from typing import List, Optional

from src.core.contracts import (
    Artifact,
    AgentMessage,
    AgentResponse,
    TaskContext,
    STATUS_SUCCESS,
    STATUS_FAILED,
    STATUS_NEED_REVISION,
)
from src.core.router import Router
from src.core.llm_client import LLMClient
from src.core.json_parse import strip_reasoning
from src.core.models import CallChainEntry

import time


class BaseAgent(ABC):
    """所有专业 Agent 的抽象基类"""

    # 子类声明：默认按哪个能力标签路由模型
    default_capability: str = "text-generation"

    def __init__(
        self,
        name: str,
        router: Router,
        llm_client: LLMClient,
        capability: Optional[str] = None,
    ):
        self.name = name
        self.router = router
        self.llm_client = llm_client
        self.capability = capability or self.default_capability
        # 调用链收集器，由 Orchestrator 在任务结束后取走落库
        self.call_chain: List[CallChainEntry] = []
        # 是否真实发起过模型调用（子类短路时置 False）
        self.model_invoked = False
        self._call_started_at = None   # 本次模型调用起始时间戳

    # ------------------------------------------------------------------
    # 子类实现入口
    # ------------------------------------------------------------------
    @abstractmethod
    def _run(self, message: AgentMessage, context: TaskContext,
             model_info: dict) -> AgentResponse:
        """执行具体业务。model_info 为 Router 已选定的模型信息。

        子类应把结果包装成 AgentResponse（可用 success/failed 便捷方法），
        并通过 response.artifacts 返回产物，由基类统一收集。
        """

    # ------------------------------------------------------------------
    # 基类统一执行流程：路由 → 调用 → 降级重试 → 结果包装
    # ------------------------------------------------------------------
    def execute(self, message: AgentMessage, context: TaskContext) -> AgentResponse:
        """统一执行入口，由 Orchestrator 调用。失败自动降级换模型重试。"""
        capability = self.resolve_capability(message)

        failed_models: List[str] = []
        last_response: Optional[AgentResponse] = None
        self._call_started_at = None
        # 本次执行是否真的发起了模型调用。
        # 子类若在本地规则层短路（如 Reviewer 规则核验媒体产物），
        # 应置为 False，避免调用链出现"并未发生的模型调用"记录。
        self.model_invoked = False

        while True:
            model_info = self.router.get_model(capability, failed_models)

            if "error" in model_info:
                if last_response is not None:
                    # 已尝试过：返回最后一次失败
                    return last_response
                return AgentResponse.failed(
                    self.name,
                    error_code=-2,
                    issues=[f"能力[{capability}]在模型注册表中无可用模型"],
                )

            try:
                response = self._run(message, context, model_info)
            except Exception as exc:  # 子类异常兜底，转为标准失败响应
                response = AgentResponse.failed(self.name, error_code=-1, issues=[str(exc)])

            if response.ok:
                if self.model_invoked:
                    self._record_chain(model_info, capability, "SUCCESS", step=message.step)
                return response

            # NEED_REVISION 是终态而非模型故障：内容质量不达标，
            # 换模型重试无意义（问题在产物不在模型），
            # 交由 Orchestrator 依据 issues 决定是否重做整个步骤。
            # 注意：同样受 model_invoked 守卫 —— 规则快筛返回的打回
            # 未发生模型调用，不得写入虚假链路记录（与 SUCCESS/FAILED 一致）。
            if response.status == STATUS_NEED_REVISION:
                if self.model_invoked:
                    self._record_chain(model_info, capability, "NEED_REVISION", step=message.step)
                return response

            last_response = response
            if self.model_invoked:
                self._record_chain(model_info, capability, "FAILED", response.error_code,
                                   step=message.step, detail=response.detail)
            failed_models.append(model_info["registered_name"])

            # 平台级不可恢复（模型下线/余额不足/Key 失效）：换模型是同一个死人，
            # 直接终态返回，既不浪费一轮调用，也避免把"模型下线"报成"生成失败"。
            if response.fatal:
                return response

            # 失败且仍可重试 → 换模型；否则终止
            if not context.can_retry(message.step):
                return response

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def resolve_capability(self, message: AgentMessage) -> str:
        """决定本步的路由标签。

        默认直接用自身能力；若消息带有图片输入且本 Agent 支持视觉，
        需子类覆写（如 Writer Agent 的 image-to-text 路由）。
        """
        return self.capability

    def _mark_call_start(self) -> None:
        """标记一次模型调用开始（Agent 在 llm_client.call 前调用）"""
        self._call_started_at = time.time()

    def upstream_text(self, message: AgentMessage, max_chars: int = 600) -> str:
        """取上游最近的文本产物，作为视觉生成的"画面依据"。

        2026-12-04 事故：链式任务「先写 150 字描写 → 再按描写出图」出的图
        是一张稻田风景照。原因是编排器只把 TaskRouter 生成的那句**元指令**
        （"根据前一步生成的写实场景描写，生成一张同场景图片"）当 prompt 传给
        Image Agent，而描写文本虽然作为 artifact 传进来了却没人用 ——
        扩散模型只能照着元指令瞎编。

        所以视觉类 Agent 一律把上游文本拼进 prompt：路由模型愿意写具体画面
        最好，写成"根据上一步…"也不至于丢信息。
        """
        for artifact in reversed(message.artifacts or []):
            if artifact.type == "text" and artifact.content and artifact.content.strip():
                # 入 prompt 前再剥一次思维链：LLMClient 已剥，但历史产物/自造
                # artifact 未必干净，脏文本一旦进扩散模型就变成"画面跑偏"。
                return strip_reasoning(artifact.content).strip()[:max_chars]
        return ""

    @staticmethod
    def compose_visual_prompt(instruction: str, scene: str,
                              scene_hint: str = "画面内容请严格依据以下场景描写") -> str:
        """把"元指令"与"具体画面依据"拼成一条完整的生成 prompt"""
        instruction = (instruction or "").strip().rstrip("。.")
        if not scene:
            return instruction
        if not instruction:
            return scene
        # 上游文本已经出现在指令里（路由模型直接写了画面）就不重复堆叠
        if scene[:24] and scene[:24] in instruction:
            return instruction
        return f"{instruction}。{scene_hint}：{scene}"

    def _record_chain(self, model_info: dict, capability: str, status: str,
                      error_code: Optional[int] = None, step: int = 0,
                      detail: str = "") -> None:
        """记录一条调用链（供 Orchestrator 汇总落库）

        附带角色名与本次调用耗时（工单 T-01）：
        前者是"多 Agent 而非多模型调度"的直接证据。
        """
        now = time.time()
        elapsed_ms = 0
        started = getattr(self, "_call_started_at", None)
        if started is not None:
            elapsed_ms = int((now - started) * 1000)

        self.call_chain.append(CallChainEntry(
            model_name=model_info.get("model_name", "unknown"),
            capability=capability,
            status=status,
            error_code=error_code,
            attempted_at=str(now),
            agent=self.name,
            elapsed_ms=elapsed_ms,
            step=step,
            detail=detail,
        ))

    def artifacts_from_response(self, response: AgentResponse) -> List[Artifact]:
        if response.ok and response.artifacts:
            return response.artifacts
        return []

    def drain_call_chain(self) -> List[CallChainEntry]:
        """取走并清空调用链（Orchestrator 在任务结束时调用）"""
        chain, self.call_chain = self.call_chain, []
        return chain
