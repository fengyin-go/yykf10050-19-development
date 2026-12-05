"""复核人员领域服务：确认资格决定谁能办理领取、谁能签字。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ReviewerService(BaseModuleService):
    MODULE = "reviewer"
    ENTITY = "复核人员"
    ENTITY_KIND = "复核人员"
    LIST_FIELDS = ["姓名", "确认资格", "所属团队", "附注"]
    REQUIRED_FIELDS = ["姓名", "确认资格"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"资格确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
