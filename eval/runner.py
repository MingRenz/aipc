from utils.json_load import JsonLoad
from agent.agent import run_agent
from agent.tools import MockShopEnv, TOOLS_SCHEMA
from .code_grader import grade_by_code
from .llm_grader import grade_by_llm
from datetime import datetime
import json
from collections import defaultdict


# 多次进行评估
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
    records = []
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
                res_writer = json.dumps(res_dict, ensure_ascii=False) + "\n"
                file.write(res_writer)
                file.flush()  # 缓冲区刷新

                print(f"[Trial {i}/{trials}] {task['task_id']} | "
                      f"{overall_passed} (code={code_res['passed']}, "
                      f"llm={llm_res['passed']})")
                records.append(res_dict)

    return (records, output_path)


# 2. 计算层：把 records 聚合成指标字典
def summarize_results(records: list[dict]) -> dict:
    # 返回包含分轨通过率、golden/challenge 通过率、Pass@k、Pass^k、
    # 平均耗时/Token、unknown_count 总数、以及失败清单 failures 的字典
    # 端到端总通过率
    golden = {'pass': 0, "total": 0}
    challenge = {"pass": 0, "total": 0, }
    total = second = token = unknown_count = 0

    code_pass = llm_pass = 0

    failures = defaultdict(list)
    dict_task = defaultdict(list)  # 每个任务的多次通过率

    for task in records:
        if task['tier'] == 'golden':
            if task['overall_passed']:
                golden['pass'] += 1
            else:
                failures[task['task_id']].append(task)
            golden['total'] += 1
        else:
            if task['overall_passed']:
                challenge['pass'] += 1
            else:
                failures[task['task_id']].append(task)
            challenge['total'] += 1

        if task['code_result']['passed']:
            code_pass += 1
        if task['llm_result']['passed']:
            llm_pass += 1

        unknown_count += task['llm_result']['unknown_count']
        token += (task['trace']['metrics']['prompt_tokens'] +
                  task['trace']['metrics']['completion_tokens'])
        second += task['trace']['metrics']['total_latency_sec']
        dict_task[task['task_id']].append(task['overall_passed'])
        total += 1

    pass_only_k = 0
    pass_all_k = 0
    task_sum = len(set(dict_task.keys()))
    for value in dict_task.values():
        if True in value and False in value:
            pass_only_k += 1
        if False not in value:
            pass_only_k += 1
            pass_all_k += 1

    # 端到端通过率，黄金数据集通过率，挑战数据集通过率，code 评判通过率，llm评判通过率
    # 多次任务至少一次通过的通过率，多次任务全部通过的通过率
    # 不确定的数量，每秒的token，平均的token，平均的秒数，总token，总用时
    # 失败的任务

    return {
        "end_to_end_pass": (golden['pass'] + challenge['pass'])
                           / total,
        "golden_pass": golden['pass'] / golden['total'] if golden['total'] != 0 else 0,
        "challenge_pass": challenge['pass'] / challenge['total'] if challenge['total'] != 0 else 0,
        "code_pass_rate":code_pass/total,
        "llm_pass_rate": llm_pass / total,

        "Pass@k": pass_only_k / task_sum,
        "Pass^k": pass_all_k / task_sum,

        "unknown_count": unknown_count,
        "token/second": token / second,
        "avg_tokens": token / total,
        "avg_latency_sec": second / total,
        "token_sum": token,
        "second_sum": second,

        "failures_task": failures,
    }


# 3. 展示层：只管把 summary 字典整齐地打印到终端
def print_summary(summary: dict) -> None:
    for i in summary:
        print(i,':',summary[i])


if __name__ == '__main__':
    # run_evaluation(trials=3)
    path='outputs/eval_deepseek-chat_v1_20261130_172952.jsonl'
    res=JsonLoad().load_jsonl(path)
    print_summary(summarize_results(res))
