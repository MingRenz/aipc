from utils import JsonLoad
from agent.agent import run_agent
from agent.tools import MockShopEnv, TOOLS_SCHEMA
from .code_grader import grade_by_code
from .llm_grader import grade_by_llm
from datetime import datetime
import json


def run_evaluation(
        tasks_path: str = "data/tasks.jsonl",
        model: str = "deepseek-chat",
        prompt_version: str = "v1",
        trials: int = 1,  # 每道题重复跑几遍（测稳定性时设为 3）
        temperature: float = 0.0,
        limit: int | None = None,  # 调试期设为 2 或 3，只跑前几题省时间
):

    task_datas = JsonLoad().load_jsonl(tasks_path)
    if limit is not None:
        task_datas = task_datas[:limit]

    # 示例结果: "20261130_165702"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    output_path = f"outputs/eval_{model}_{prompt_version}_{ts}.jsonl"
    records=[]
    with open(output_path, 'a+', encoding='utf-8') as file:
        for i in range(1, trials + 1):
            for task in task_datas:
                query = task['user_query']
                env = task['initial_orders']

                # 进行agent调用
                agent_answer = run_agent(
                    user_query=query,
                    env=MockShopEnv(env),
                    model=model,
                    temperature=temperature,
                    prompt_version=prompt_version,
                )

                # 进行code和llm评测
                code_res = grade_by_code(agent_answer, task)
                llm_res = grade_by_llm(agent_answer, task)
                overall_passed = code_res["passed"] and llm_res["passed"]

                # 写入文件
                record_time = datetime.now().isoformat(timespec="seconds")
                res_dict = {
                    "task_id": task['task_id'],
                    "tier": task['tier'],
                    "category": task['category'],
                    "trial": i,
                    'record_time': record_time,
                    "overall_passed": overall_passed,
                    "code_result": code_res,
                    "llm_result": llm_res,
                    "trace": agent_answer,
                }
                res_writer = json.dumps(res_dict,ensure_ascii=False) + "\n"
                file.write(res_writer)
                file.flush()       # 缓冲区刷新

                print(f"[Trial {i}/{trials}] {task['task_id']} | "
                      f"{overall_passed} (code={code_res['passed']}, "
                      f"llm={llm_res['passed']})")
                records.append(res_dict)

    return (records,output_path)

if __name__ == '__main__':
    run_evaluation(trials=3)

