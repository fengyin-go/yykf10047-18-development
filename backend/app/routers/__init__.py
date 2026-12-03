"""业务路由汇总：通用资源路由 + 试剂批次对照单专属路由。"""
from __future__ import annotations

from app.routers import reagent_check, resource

# 对照单专属路由须先注册，固定前缀不会与通用 /api/{module} 冲突。
ROUTERS = [reagent_check, resource]
