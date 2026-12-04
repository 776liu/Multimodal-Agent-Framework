import json
from src.core.router import Router
from src.core.llm_client import LLMClient
from src.core.models import ExecutionPlan, Subtask
from src.core.json_parse import load_json_from_text
import uuid

SYSTEM_PROMPT = """你是一个任务拆解专家。你的职责是分析用户输入，判断任务意图，并将复杂任务拆解为有序的子任务列表。

## 意图类型
- single_text: 单一文本任务（翻译、问答、摘要等纯文本输入→纯文本输出）
- single_multimodal: 单一多模态生成任务（生成图片、视频等）
- multi_step_multimodal: 多步骤多模态任务（需要先后执行多个不同能力的子任务）

## capability 标签白名单（每个子任务的 capability 只能从以下标签中选择，禁止发明其他标签）
- text-generation: 纯文本生成（写作、翻译、摘要、文案、问答、脚本创作等）。理解图片后的写作也归入此类。
- image-generation: 生成图片（文生图）
- image-to-text: 理解/描述一张已存在的图片（看图说话、图生文）
- video-generation: 生成视频（文生视频、图生视频。注意：视频生成耗时较长约5分钟）

## 引用前序产物的规则
- 后续步骤需要用到前面步骤的输出时，必须填写 reference_step 指向对应步骤号
- reference_step 为 0 表示引用对话历史中的图片（上一轮任务生成的图）
- 需要基于图片写作时，直接用带图输入的 text-generation（系统会自动路由到视觉模型），不要为"理解图片"单独造步骤
- 用户要"视频/短片/动画/分镜视频"时，用 video-generation；不需要先单独拆出生成图片的步骤，系统会自动按参考图选择文生视频或图生视频

## 多轮对话铁律（最高优先级）
输入可能包含 <history> 历史记录与 <current_request> 当前指令两部分：

1. **只拆解 <current_request> 中的指令**。<history> 仅用于理解指代关系
   （如"这张图"指哪张、"再来一个"指接着什么风格），**绝不作为待执行任务**；
2. **历史中已经成功完成的任务，禁止重复执行**。例如历史里已完成"翻译 Hello World"，
   当前要求"生成视频"，则只应拆出视频步骤，不得把翻译再排一遍；
3. 只有当当前指令明确要求"重做/再来一次/换一个版本"时，才可以重新生成对应内容；
4. 若无 <history>（或 <history> 为空），则 <current_request> 即全部待办内容。

## 输出格式
你必须严格输出以下JSON格式，不要输出任何其他内容：
{
    "intent": "single_text",
    "subtasks": [
        {"step": 1, "capability": "...", 
        "prompt": "...", 
        "image_url": "...", # 可选，需要图片输入时填写
        "reference_step": 2 # 可选，引用前面步骤的输出时填写
        }
    ]
}

## 示例
用户输入: "把Hello World翻译成中文"
输出: {"intent": "single_text", "subtasks": [{"step": 1, "capability": "text-generation", "prompt": "把Hello World翻译成中文"}]}

用户输入: "生成一张关于未来城市的图片"
输出: {"intent": "single_multimodal", "subtasks": [{"step": 1, "capability": "image-generation", "prompt": "未来城市的图片"}]}

用户输入: "生成一张未来城市的图片，并写一段描述"
输出: 
    {
    "intent": "multi_step_multimodal",
    "subtasks": [
    {step": 1, "capability": "image-generation", "prompt": "未来城市的图片"},
    {"step": 2, "capability": "text-generation", "prompt": "描述这张图片", "reference_step": 1}
    ]}

用户输入: "为这张图片生成脚本文案"（上下文包含前序图片）
输出:
    {
    "intent": "multi_step_multimodal",
    "subtasks": [
    {"step": 1, "capability": "text-generation", "prompt": "为这张图片生成脚本文案", "reference_step": 0}
    ]}
    （注: reference_step 为 0 表示引用对话历史中的图片，无需单独的理解步骤）

用户输入: "生成一段5秒的视频：城市夜晚的霓虹街道，镜头缓慢推进"
输出: {"intent": "single_multimodal", "subtasks": [{"step": 1, "capability": "video-generation", "prompt": "城市夜晚的霓虹街道，镜头缓慢推进"}]}

用户输入: "把这个画面做成一段动态短片，并配一段旁白"
输出:
    {
    "intent": "multi_step_multimodal",
    "subtasks": [
    {"step": 1, "capability": "video-generation", "prompt": "让这张图片动起来，画面自然延展", "reference_step": 0},
    {"step": 2, "capability": "text-generation", "prompt": "为这段视频写一段旁白", "reference_step": 1}
    ]}

## 多轮示例（历史已有完成的任务时，不要重复执行）
输入:
    <history>
    用户: 把 Hello World 翻译成中文
    助手: 上一步生成了文本："你好，世界"
    </history>
    <current_request>生成一段5秒的视频：城市夜晚的霓虹街道</current_request>
输出: {"intent": "single_multimodal", "subtasks": [{"step": 1, "capability": "video-generation", "prompt": "城市夜晚的霓虹街道"}]}
    （注: 历史中的翻译已完成，不得重复排入计划）

输入:
    <history>
    用户: 生成一张赛博朋克城市图
    助手: 上一步生成了一张图片，URL是：https://example.com/a.png
    </history>
    <current_request>给这个画面配一段文案</current_request>
输出: {"intent": "single_multimodal", "subtasks": [{"step": 1, "capability": "text-generation", "prompt": "为这张图片配一段文案", "reference_step": 0}]}
    （注: 指代"这个画面"需借历史理解，但只拆当前指令）

现在，请分析以下用户输入："""


class TaskRouter:
    """任务拆解"""

    def __init__(self, router: Router , llm_client: LLMClient):
        self.router = router
        self.llm_client = llm_client
        # 最近一次拆解实际使用的模型与结果状态（T-16）：
        # 供 Orchestrator 记录"意图拆解"这条调用，否则拆解耗时在观测视图里是隐形的。
        self.last_model_name: str = ""
        self.last_status: str = ""

    def route_task(self, user_input: str) -> ExecutionPlan:
        """
        拆解意图
        """

        model_info = self.router.get_model("text-generation")
        self.last_model_name = model_info.get("model_name", "") if "error" not in model_info else ""

        full_prompt = SYSTEM_PROMPT + user_input

        response = self.llm_client.call(
            model_name = model_info["model_name"],
            endpoint = model_info["endpoint"],
            api_key = model_info["api_key"],
            prompt = full_prompt,
            output_type = "text"
        )

        self.last_status = response.status
        if response.status == "SUCCESS" :
            data = load_json_from_text(response.data.content)
            if data is None:
                # 解析失败的现场要留证据：此前一律吞成"空计划"，
                # 排查时完全看不出是思维链/围栏/截断哪一类问题。
                head = (response.data.content or "").strip()[:200].replace("\n", " ")
                print(f"[DEBUG] 拆解结果无法解析为JSON，前200字: {head}")
                return ExecutionPlan(
                    intent = "error",
                    task_id = "task_" + uuid.uuid4().hex,
                    subtasks = []
                )
            try:
                subtasks = [Subtask(**s) for s in data["subtasks"]]
                return ExecutionPlan(
                    intent = data["intent"],
                    task_id = "task_" + uuid.uuid4().hex,
                    subtasks = subtasks
                )
            except (KeyError, TypeError) as e:
                print(f"[DEBUG] 拆解结果字段不符合契约: {e}")
                return ExecutionPlan(
                    intent = "error",
                    task_id = "task_" + uuid.uuid4().hex,
                    subtasks = []
                )