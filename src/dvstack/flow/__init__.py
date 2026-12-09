class FlowError(Exception):
    """用户可纠正的流程错误；CLI 打印 error: 后以退出码 1 结束。"""
