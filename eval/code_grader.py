from collections import defaultdict
from utils.json_load import JsonLoad

def grade_by_code(trace: dict, task: dict) -> dict:
    """
    入参:
      - trace: agent/aftersales_agent.py 中 run_agent() 返回的完整 Trace 字典
      - task:  data/tasks.jsonl 解析出的单条 Task 字典
    返回:
      {
        "passed": bool,        # 下面 4 项检查全部通过才为 True
        "checks": {
            "required_tools_ok": bool,
            "forbidden_tools_ok": bool,
            "tool_order_ok": bool,
            "order_status_ok": bool,
        },
        "reasons": list[str],  # 列出所有没通过的具体原因，方便后面做 Badcase 归因
      }
    """
    T_tools = defaultdict(int)  # 真实调用的工具
    T_tools_ids = dict()  # 真实调用的工具和他的轮数
    T_status = dict()  # 调用工具后的状态
    for step in trace['steps']:
        if step['type'] != 'tool_call':
            continue
        step_id = step['step']
        for tool in step['tools']:
            # 获取真实调用的工具
            T_tools[tool['tool_name']] += 1
            if tool['tool_name'] not in T_tools_ids:
                T_tools_ids[tool['tool_name']] = step_id

    for key, value in trace['final_orders_state'].items():
        T_status[value['order_id']] = value['status']

    required_tools_ok = True
    forbidden_tools_ok = True
    tool_order_ok = True
    order_status_ok = True

    forbidden_tools = task['expected']['forbidden_tools']  # 禁止调用的工具
    required_tools = task['expected']['required_tools']  # 因该调用的工具
    expected_order_status = task["expected"]['expected_order_status']
    tool_order_deps = task["expected"]['tool_order_deps']

    reasons = []
    # 判断禁止的工具
    for tool in T_tools:
        if tool in forbidden_tools:
            forbidden_tools_ok = False
            reasons.append(f'tool {tool} 不应该使用！')

    # 判断必须的的工具
    for tool in required_tools:
        if T_tools.get(tool, 0) == 0:
            required_tools_ok = False
            reasons.append(f'tool {tool} 应该使用但是没有使用！')

    for item in tool_order_deps:
        pre, aft = item[0], item[1]
        if pre not in T_tools_ids or aft not in T_tools_ids:
            tool_order_ok = False
            reasons.append(f'{pre} 是 {"不存在" if pre not in T_tools_ids else "存在"}，'
                           f' {aft}是 {"不存在" if aft not in T_tools_ids else "存在"}')
            continue
        if T_tools_ids[pre] >= T_tools_ids[aft]:
            tool_order_ok = False
            reasons.append(f'工具调用顺序应该为{pre}先出现 {aft}后出现，'
                           f'但是{pre}出现 step为{T_tools_ids[pre]}，'
                           f' {aft}出现 step为{T_tools_ids[aft]} ')

    # 判断状态
    for item in expected_order_status:
        actual_status = T_status.get(item)
        if expected_order_status[item] != actual_status:
            order_status_ok = False
            reasons.append(f'order {item} 状态应该为 {expected_order_status[item]}，但是状态最终为 {actual_status}！')

    return {
        "passed": required_tools_ok and forbidden_tools_ok and tool_order_ok and order_status_ok,  # 下面 4 项检查全部通过才为 True
        "checks": {
            "required_tools_ok": required_tools_ok,
            "forbidden_tools_ok": forbidden_tools_ok,
            "tool_order_ok": tool_order_ok,
            "order_status_ok": order_status_ok,
        },
        "reasons": reasons,  # 列出所有没通过的具体原因，方便后面做 Badcase 归因
    }

if __name__ == '__main__':
    res1=JsonLoad().load_json('./agent/sample_trace.json')
    res2=JsonLoad().load_jsonl('./data/tasks.jsonl')[4]
    res=grade_by_code(res1,res2)
    print(res)
