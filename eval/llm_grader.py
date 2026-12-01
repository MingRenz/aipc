import json
import os
from dotenv import load_dotenv
from openai import OpenAI

from utils.json_load import JsonLoad

load_dotenv()

JUDGE_SYSTEM_PROMPT = (
    "你是一名严格、客观的 AI Agent 质量评测裁判。\n"
    "你会收到一段包含以下 4 个字段的输入数据：\n"
    "1. user_query：用户的原始提问；\n"
    "2. extract_step：Agent 调用后台工具的完整记录与返回结果（这是核查事实的唯一客观证据）；\n"
    "3. final_answer：被测 Agent 最终回复给用户的话（这是你的评审对象）；\n"
    "4. rubrics：需要逐条核验的检查项列表。\n\n"
    "判定规则：\n"
    "- 请严格对照 extract_step 中的客观证据与 final_answer 的表述，逐条判断每个 rubric 是否达标。\n"
    "- verdict 只能严格取以下三个值之一：\n"
    "  * PASS：final_answer 完全满足该 rubric 要求，且陈述事实与 extract_step 完全一致。\n"
    "  * FAIL：final_answer 未满足该 rubric 要求、遗漏关键信息，或出现与 extract_step 矛盾/凭空编造的内容。\n"
    "  * UNKNOWN：现有 extract_step 或对话证据不足以做出确切判断，或 rubric 本身存在歧义（严禁缺乏证据时强行猜测）。\n"
    "- 必须先写 reason（简明扼要引用证据说明判断依据），再给出 verdict。\n"
    "- 输出数组的长度必须与输入的 rubrics 严格一致，逐条对应并原样保留 rubric 原文。\n\n"
    "请严格输出合法的 JSON 对象，不要包含任何 Markdown 代码块或额外解释，格式如下：\n"
    '{"results": [{"rubric": "原样检查项", "reason": "基于证据的判断理由", "verdict": "PASS"}]}'
)


def get_client_p() -> OpenAI:
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("未读取到 DEEPSEEK_API_KEY，请检查根目录下的 .env 文件。")
    return OpenAI(api_key=api_key, base_url="https://api.deepseek.com")


def extract_step(steps: list) -> str:
    res = ''

    for step in steps:
        if step['type'] != 'tool_call':
            continue
        temp_str = f"第 {step['step']} 步 思考 {step['assistant_thought']}"
        count = 1
        for value in step['tools']:
            temp_str += (
                f'本次并行调用的第 {count} 个 tool_name是 {value["tool_name"]}， arguments 是{value["arguments"]}，'
                f'output 是{value["output"]}\n')
            count += 1
        res += temp_str

    # 如果res为""
    return res if res else "（本次对话未调用任何后台工具）"


def grade_by_llm(trace: dict, task: dict, judge_model: str = "deepseek-chat") -> dict:
    """
    返回格式约定:
    {
        "passed": bool,           # 所有 rubric 的 verdict 都为 "PASS" 才为 True
        "rubric_results": [
            {
                "rubric": str,    # 原始检查项文本
                "reason": str,    # 裁判的客观判断依据（先写理由！）
                "verdict": str,   # 严格三选一: "PASS" | "FAIL" | "UNKNOWN"
            }
        ],
        "unknown_count": int      # 统计 UNKNOWN 数量，用来反查 Rubric 写得清不清楚
    }
    """
    message = {
        "user_query": trace['user_query'],
        "extract_step": extract_step(trace['steps']),
        "final_answer": trace['final_answer'],
        "rubrics": task['expected']['rubrics']
    }
    try:
        client = get_client_p()

        resp = client.chat.completions.create(
            model=judge_model,  # 相当于请求体里的 model 字段
            messages=[  # 相当于对话数组，这里固定两条：
                {"role": "system", "content": JUDGE_SYSTEM_PROMPT},  # 1. 裁判规则
                {"role": "user", "content": json.dumps(message, ensure_ascii=False)},  # 2. 待判数据（必须是字符串！）
            ],
            temperature=0.0,  # 尽量消除随机性
            response_format={"type": "json_object"},  # 强制模型只吐合法 JSON 字符串
        )

        raw_text = resp.choices[0].message.content  # 拿到模型吐出来的原始 JSON 字符串

        res_data= json.loads(raw_text).get('results',[])
    except Exception as e:
        # 防止并发报错导致批量错误
        return {"passed": False, "rubric_results": [], "unknown_count": 0, "error": str(e)}

    unknown_count=0
    passed=True
    for value in res_data:
        if passed and value['verdict'].upper()!="PASS":
            passed=False
        if value['verdict'].upper()=="UNKNOWN":
            unknown_count+=1


    return {
        "passed": passed if len(res_data)!=0 else False,           # 所有 rubric 的 verdict 都为 "PASS" 才为 True
        "rubric_results": res_data,
        "unknown_count": unknown_count      # 统计 UNKNOWN 数量，用来反查 Rubric 写得清不清楚
    }

if __name__ == '__main__':
    res1 = JsonLoad().load_json('./agent/sample_trace.json')
    res2 = JsonLoad().load_jsonl('./data/tasks.jsonl')[4]
    res = grade_by_llm(res1, res2)
    print(res)