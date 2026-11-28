import json
import os
import time
from dotenv import load_dotenv
from openai import OpenAI
from agent.tools import MockShopEnv, TOOLS_SCHEMA

load_dotenv()

# V1 基础版系统提示词（后续 Step 6 做 Badcase 调优时，可以专门迭代这里的 V2 版本）
SYSTEM_PROMPT_V1 = (
    "你是一名电商售后客服助手，负责处理用户的订单查询和退款诉求。"
    "请善用工具查询订单与平台售后政策，严格按政策判断是否允许退款，并用简洁友善的中文回复用户。"
)


def get_client() -> OpenAI:
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("未读取到 DEEPSEEK_API_KEY，请检查根目录下的 .env 文件。")
    return OpenAI(api_key=api_key, base_url="https://api.deepseek.com")


def run_agent(
        user_query: str,
        env: MockShopEnv | None = None,
        system_prompt: str = SYSTEM_PROMPT_V1,
        model: str = "deepseek-chat",
        temperature: float = 0.0,
        max_steps: int = 6,
        prompt_version: str = "v1",
) -> dict:
    client = get_client()  # 获取llm
    env = env if env is not None else MockShopEnv()  # 进入购物系统

    # 组装提示词
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_query},
    ]

    trace_steps = []
    total_prompt_tokens = 0
    total_completion_tokens = 0
    start_all = time.perf_counter()

    final_answer = ""
    status = "completed"

    for step_idx in range(1, max_steps + 1):
        step_start = time.perf_counter()
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOLS_SCHEMA,
            temperature=temperature,
        )
        step_latency = round(time.perf_counter() - step_start, 3)

        msg = resp.choices[0].message
        usage = resp.usage
        if usage:
            total_prompt_tokens += usage.prompt_tokens
            total_completion_tokens += usage.completion_tokens

        # 情况 A：模型决定调用一个或多个工具
        if msg.tool_calls:
            assistant_msg = {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
            messages.append(assistant_msg)

            step_tool_records = []
            for tc in msg.tool_calls:
                tool_name = tc.function.name
                raw_args = tc.function.arguments
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}
                    tool_output = json.dumps(
                        {"ok": False, "error": f"参数不是合法 JSON: {raw_args}"},
                        ensure_ascii=False,
                    )
                else:
                    tool_output = env.execute_tool(tool_name, parsed_args)

                # 把工具执行结果塞回对话历史，进入下一轮循环
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tool_output,
                    }
                )
                step_tool_records.append(
                    {
                        "tool_name": tool_name,
                        "arguments": parsed_args,
                        "output": json.loads(tool_output),
                    }
                )

            trace_steps.append(
                {
                    "step": step_idx,
                    "type": "tool_call",
                    "assistant_thought": msg.content or "",
                    "tools": step_tool_records,
                    "latency_sec": step_latency,
                }
            )
        else:
            # 情况 B：模型不再调工具，给出最终答复，结束循环
            final_answer = (msg.content or "").strip()
            messages.append({"role": "assistant", "content": final_answer})
            trace_steps.append(
                {
                    "step": step_idx,
                    "type": "final_answer",
                    "content": final_answer,
                    "latency_sec": step_latency,
                }
            )
            break
    else:
        status = "max_steps_exceeded"

    return {
        "prompt_version": prompt_version,
        "temperature": temperature,
        "user_query": user_query,
        "model": model,
        "status": status,
        "final_answer": final_answer,
        "steps": trace_steps,
        "final_orders_state": env.orders,
        "metrics": {
            "total_steps": len(trace_steps),
            "total_latency_sec": round(time.perf_counter() - start_all, 3),
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
        },
    }


if __name__ == "__main__":
    # 跑一条单测：生鲜无理由退款（按规则应该拒绝退款）
    result = run_agent("订单 ORD002 我突然不想吃了，帮我办理无理由退款")

    output_path = "agent/sample_trace.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("运行状态:", result["status"])
    print("最终回复:", result["final_answer"])
    print("总耗时(秒):", result["metrics"]["total_latency_sec"])
    print(f"完整 Trace 已写入: {output_path}")
