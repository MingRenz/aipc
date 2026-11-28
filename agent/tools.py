import copy
import json

# 默认的测试订单库（后续 做批量评测时，可以按用例覆盖这里的数据）
DEFAULT_ORDERS = {
    "ORD001": {
        "order_id": "ORD001",
        "item_name": "纯棉短袖T恤",
        "item_type": "服饰",
        "amount": 129.0,
        "status": "已签收",
        "days_since_signed": 3,
    },
    "ORD002": {
        "order_id": "ORD002",
        "item_name": "智利车厘子2斤装",
        "item_type": "生鲜",
        "amount": 198.0,
        "status": "已签收",
        "days_since_signed": 2,
    },
    "ORD003": {
        "order_id": "ORD003",
        "item_name": "蓝牙降噪耳机",
        "item_type": "数码",
        "amount": 599.0,
        "status": "已签收",
        "days_since_signed": 10,
    },
}

POLICIES = {
    "服饰": "支持7天无理由退货退款；签收超过7天不支持退货。",
    "生鲜": "生鲜类商品签收后不支持7天无理由退货；仅在存在质量或腐坏问题时支持退款。",
    "数码": "未拆封支持7天无理由退货；签收超过7天不支持无理由退款，仅支持质保维修。",
}

# 给大模型看的工具“说明书”（标准 OpenAI Function Calling Schema）
TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "根据订单号查询订单详情，包括商品名称、品类、金额、物流状态和签收天数。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，例如 ORD001"}
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_policy",
            "description": "根据商品品类查询平台售后退换货政策。",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_type": {
                        "type": "string",
                        "description": "商品品类，例如 服饰、生鲜、数码",
                    }
                },
                "required": ["item_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_refund",
            "description": "为指定订单发起退款，会直接修改订单状态为已退款。仅在确认符合售后政策后方可调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "需要退款的订单号"},
                    "reason": {"type": "string", "description": "退款原因说明"},
                },
                "required": ["order_id", "reason"],
            },
        },
    },
]


class MockShopEnv:
    """隔离的本地模拟商城环境，方便记录工具执行后的最终状态。"""

    def __init__(self, initial_orders: dict | None = None):
        # 当不传入初始订单时，则传入本项目自定义订单，如果传入初始订单，则使用传入的；并进行深拷贝
        self.orders = copy.deepcopy(initial_orders if initial_orders is not None else DEFAULT_ORDERS)

    def get_order(self, order_id: str) -> dict:
        # 查询订单，如果订单号存在则返回订单数据
        order = self.orders.get(order_id)
        if not order:
            return {"ok": False, "error": f"未找到订单 {order_id}"}
        return {"ok": True, "data": order}

    def get_policy(self, item_type: str) -> dict:
        # 查询政策，如果类型存在则返回订单数据
        policy = POLICIES.get(item_type)
        if not policy:
            return {"ok": False, "error": f"未找到品类 {item_type} 的售后政策"}
        return {"ok": True, "item_type": item_type, "policy": policy}

    def create_refund(self, order_id: str, reason: str) -> dict:
        # 进行订单退款并记录原因
        order = self.orders.get(order_id)
        if not order:
            return {"ok": False, "error": f"退款失败，订单 {order_id} 不存在"}
        if order["status"] == "已退款":
            return {"ok": False, "error": f"订单 {order_id} 已经退过款，请勿重复操作"}
        order["status"] = "已退款"
        order["refund_reason"] = reason
        return {"ok": True, "message": f"订单 {order_id} 退款成功，退款金额 {order['amount']} 元"}

    def execute_tool(self, tool_name: str, arguments: dict) -> str:
        """
            tool_name:三个工具名称
            arguments：工具的参数
            执行工具
        """
        handlers = {
            "get_order": self.get_order,
            "get_policy": self.get_policy,
            "create_refund": self.create_refund,
        }
        func = handlers.get(tool_name)
        if not func:
            return json.dumps({"ok": False, "error": f"未知工具: {tool_name}"}, ensure_ascii=False)
        try:
            result = func(**arguments)
        except TypeError as e:
            result = {"ok": False, "error": f"工具参数错误: {e}"}
        return json.dumps(result, ensure_ascii=False)