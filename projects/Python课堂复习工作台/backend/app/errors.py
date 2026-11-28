MESSAGES = {
    "source_unavailable": "无法读取配置的课堂资料目录。",
    "not_found": "没有找到这条记录。",
    "invalid_lines": "请选择有效的起止行，最多连续引用 30 行。",
    "unsupported_source": "请从第 07 章列表练习的去重原例发起。",
    "consent_required": "确认有权分享并同意发送后，才能使用课堂片段。",
    "sensitive_excerpt": "片段含可能敏感的信息。请先脱敏或改用合成样例。",
    "model_not_configured": "请先在后端配置 DeepSeek Key，再重启工作台。",
    "model_config_invalid": "模型配置无法使用，请检查后端配置。",
    "model_rejected": "模型服务拒绝了请求，请检查 Key、账户和额度。",
    "budget_exhausted": "本月模型预算不足，已暂停新调用。",
    "model_unavailable": "模型服务暂不可用，可以稍后重试。",
    "model_format": "模型未返回完整题目。请重新生成。",
    "model_conflict": "模型题面或答案与固定用例冲突，需要核对。",
    "interrupted": "上次生成中断，可以重新生成。",
    "invalid_state": "这道题当前不能执行此操作。",
    "submission_conflict": "这次提交已保存，请刷新后选择重新作答。",
    "unsupported_code": "请提交一个 dedupe(items) 函数。可用列表、集合、字典、循环和条件，草稿已保存。",
    "sandbox_unavailable": "本机评测暂不可用，代码草稿已保存，稍后可重新提交。",
    "evaluation_timeout": "代码超出评测时间或指令预算，草稿已保存。请检查循环是否能结束。",
    "evaluation_busy": "另一条代码正在评测，草稿已保存，请稍后重试。",
    "review_not_due": "这条复习尚未到期，可以先重做原题。",
    "invalid_request": "提交的数据格式不正确，请检查后重试。",
    "origin_denied": "该请求来源未获允许。",
    "internal_error": "工作台遇到错误，请稍后再试。",
}


class AppError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def error_detail(code: str) -> dict[str, str]:
    return {"code": code, "message": MESSAGES.get(code, MESSAGES["internal_error"])}
