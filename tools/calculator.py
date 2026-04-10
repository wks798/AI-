"""
tools/calculator.py — 数学计算工具

使用 Python 内置 eval（受限命名空间）执行数学表达式，
避免直接 eval 带来的安全风险。
"""
from __future__ import annotations

import math
import operator
from langchain_core.tools import Tool


def build_calculator_tool() -> Tool:
    return Tool(
        name="calculator",
        func=_safe_eval,
        description=(
            "执行数学计算。支持四则运算、幂运算、开方、三角函数等。"
            "输入: 合法的数学表达式，例如 '2 ** 10'、'sqrt(144)'、'sin(3.14)'。"
            "注意: 只能处理数学表达式，不能执行代码。"
        ),
    )


# 允许使用的安全命名空间
_SAFE_GLOBALS = {
    "__builtins__": {},
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "pow": pow,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "pi": math.pi,
    "e": math.e,
    "inf": math.inf,
    "ceil": math.ceil,
    "floor": math.floor,
}


def _safe_eval(expression: str) -> str:
    try:
        # 替换中文符号
        expr = (
            expression.strip()
            .replace("×", "*")
            .replace("÷", "/")
            .replace("，", ",")
            .replace("（", "(")
            .replace("）", ")")
            .replace("^", "**")
        )
        result = eval(expr, _SAFE_GLOBALS, {})  # noqa: S307
        return f"{expression} = {result}"
    except ZeroDivisionError:
        return "错误: 除数不能为零"
    except Exception as e:
        return f"计算失败: {e}。请检查表达式格式（仅支持数学运算）。"
