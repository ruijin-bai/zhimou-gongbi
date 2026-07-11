"""自定义异常 + 全局异常处理器"""
from fastapi import Request
from fastapi.responses import JSONResponse


class AppException(Exception):
    """应用自定义异常"""

    def __init__(self, message: str, code: int = 400, data=None):
        self.message = message
        self.code = code
        self.data = data
        super().__init__(message)


class NotFoundException(AppException):
    """资源未找到"""
    def __init__(self, message: str = "资源未找到", data=None):
        super().__init__(message=message, code=404, data=data)


class UnauthorizedException(AppException):
    """未认证"""
    def __init__(self, message: str = "未认证", data=None):
        super().__init__(message=message, code=401, data=data)


class ForbiddenException(AppException):
    """无权限"""
    def __init__(self, message: str = "无权限", data=None):
        super().__init__(message=message, code=403, data=data)


class ValidationException(AppException):
    """数据验证错误"""
    def __init__(self, message: str = "数据验证错误", data=None):
        super().__init__(message=message, code=422, data=data)


class ConflictException(AppException):
    """资源冲突（如删除存在下挂数据的项目）

    约定 data 携带各关联表的计数，例如：
    {"workpoints": 3, "images": 27, "daily_logs": 8,
     "weekly_reports": 0, "monthly_reports": 0}
    """
    def __init__(self, message: str = "资源冲突", data=None):
        super().__init__(message=message, code=409, data=data)


async def app_exception_handler(request: Request, exc: AppException):
    """全局应用异常处理器"""
    return JSONResponse(
        status_code=exc.code if exc.code < 500 else 500,
        content={
            "code": exc.code,
            "message": exc.message,
            "data": exc.data,
        },
    )
